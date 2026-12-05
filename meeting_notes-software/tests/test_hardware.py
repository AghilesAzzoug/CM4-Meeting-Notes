from dataclasses import replace
import os
from pathlib import Path
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import wave

from audio_utils import AudioRecorder, convert_left_channel
from battery_utils import BatteryManager
from config import BUTTON_PIN, Settings
from configure_cm4 import boot_config, render_service
from main import Event, RecorderFSM, State, create_record_button, create_optional_battery, create_optional_screen, check_hardware


def stereo_fixture(path):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 4, 48000, 0, "NONE", "not compressed"))
        # Opposite signals: an incorrect stereo average would produce silence.
        wav.writeframes(struct.pack("<ii", 1 << 30, -(1 << 30)) * 4800)


class FakeBus:
    def __init__(self):
        self.registers = {2: [0xD2, 0x00], 4: [0x2A, 0x80], 8: [0x00, 0x12]}
        self.reads = []

    def read_i2c_block_data(self, address, register, length):
        self.reads.append((address, register, length))
        return self.registers[register]


class BatteryTests(unittest.TestCase):
    def test_voltage_and_fractional_soc_msb_order(self):
        bus = FakeBus()
        manager = BatteryManager(bus=bus)
        self.assertEqual(manager.get_version(), 0x12)
        data = manager.get_data()
        self.assertAlmostEqual(data.voltage, 4.2)
        self.assertAlmostEqual(data.percentage, 0.425)
        self.assertTrue(all(x[0] == 0x36 and x[2] == 2 for x in bus.reads))

    def test_soc_is_independent_of_voltage(self):
        bus = FakeBus()
        bus.registers[4] = [0, 0]
        self.assertEqual(BatteryManager(bus=bus).estimate_remaining(), 0)

    def test_soc_clamps_modelgauge_overrange(self):
        bus = FakeBus()
        bus.registers[4] = [0xFF, 0xFF]
        self.assertEqual(BatteryManager(bus=bus).estimate_remaining(), 1)

    def test_invalid_version_is_reported(self):
        bus = FakeBus()
        bus.registers[8] = [0xFF, 0xFF]
        with self.assertRaises(OSError):
            BatteryManager(bus=bus).get_version()

    def test_incomplete_or_failed_i2c_is_not_fake_battery(self):
        bus = FakeBus()
        bus.registers[4] = [0]
        with self.assertRaises(OSError):
            BatteryManager(bus=bus).estimate_remaining()
        bus.read_i2c_block_data = Mock(side_effect=OSError("NACK"))
        with self.assertRaises(OSError):
            BatteryManager(bus=bus).get_data()


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw = Path(self.tmp.name) / "example_stereo.wav"
        stereo_fixture(self.raw)

    def test_real_ffmpeg_selects_left_slot_and_resamples(self):
        output = convert_left_channel(self.raw)
        with wave.open(str(output), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 16000))
            samples = struct.unpack("<" + "h" * wav.getnframes(), wav.readframes(wav.getnframes()))
            self.assertEqual(len(samples), 1600)
            self.assertAlmostEqual(sum(samples[100:-100]) / len(samples[100:-100]), 16384, delta=2)
        self.assertTrue(self.raw.exists())

    def test_existing_audio_is_never_overwritten(self):
        output = convert_left_channel(self.raw)
        previous = output.read_bytes()
        with self.assertRaises(FileExistsError):
            convert_left_channel(self.raw)
        self.assertEqual(output.read_bytes(), previous)

    def test_gain_amplifies_quiet_left_slot(self):
        with wave.open(str(self.raw), "wb") as wav:
            wav.setparams((2, 4, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(struct.pack("<ii", 1 << 25, -(1 << 30)) * 4800)
        output = convert_left_channel(self.raw, gain_db=12)
        with wave.open(str(output), "rb") as wav:
            values = struct.unpack("<" + "h" * wav.getnframes(), wav.readframes(wav.getnframes()))
        self.assertAlmostEqual(sum(values[200:-200]) / len(values[200:-200]),
                               512 * 10 ** (12 / 20), delta=3)

    def test_gain_limiter_prevents_pcm_clipping(self):
        output = convert_left_channel(self.raw, gain_db=20)
        with wave.open(str(output), "rb") as wav:
            self.assertEqual(wav.getnframes(), 1600)
            values = struct.unpack("<" + "h" * wav.getnframes(), wav.readframes(wav.getnframes()))
        self.assertLessEqual(max(abs(v) for v in values), 31132)
        self.assertGreater(max(values), 30000)

    def test_invalid_gain_is_rejected_before_processing(self):
        for gain in [float("nan"), float("inf"), -1, 41]:
            with self.subTest(gain=gain), self.assertRaises(ValueError):
                convert_left_channel(self.raw, gain_db=gain)

    def test_existing_temporary_audio_is_preserved(self):
        temp = self.raw.with_name("example.tmp.wav")
        temp.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            convert_left_channel(self.raw)
        self.assertEqual(temp.read_bytes(), b"existing")

    def test_conversion_failure_keeps_raw_and_no_final_file(self):
        with patch("audio_utils.subprocess.run", side_effect=subprocess.CalledProcessError(1, "ffmpeg")):
            with self.assertRaises(subprocess.CalledProcessError):
                convert_left_channel(self.raw)
        self.assertTrue(self.raw.exists())
        self.assertFalse(self.raw.with_name("example.wav").exists())

    def test_empty_capture_is_rejected(self):
        with wave.open(str(self.raw), "wb") as wav:
            wav.setparams((2, 4, 48000, 0, "NONE", "not compressed"))
        with self.assertRaises(ValueError):
            convert_left_channel(self.raw)

    def test_capture_uses_native_codec_format_and_explicit_device(self):
        recorder = AudioRecorder(self.tmp.name, "hw:CARD=custom,DEV=0")
        self.addCleanup(recorder.close)
        with patch("audio_utils.subprocess.Popen") as popen:
            recorder.start()
        args = popen.call_args.args[0]
        for flag, value in [("-D", "hw:CARD=custom,DEV=0"), ("-f", "S32_LE"), ("-r", "48000"), ("-c", "2")]:
            self.assertEqual(args[args.index(flag) + 1], value)

    def test_sigint_closes_wave_even_when_arecord_returns_one(self):
        recorder = AudioRecorder(self.tmp.name, "test")
        process = Mock()
        process.poll.return_value = None
        process.wait.return_value = 1
        recorder.process, recorder.path = process, self.raw
        self.assertEqual(recorder.stop(), self.raw)
        process.send_signal.assert_called_once_with(signal.SIGINT)
        self.assertIsNone(recorder.process)

    def test_hung_arecord_is_reaped_and_raw_retained(self):
        recorder = AudioRecorder(self.tmp.name, "test")
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired("arecord", 8), -9]
        recorder.process, recorder.path = process, self.raw
        with self.assertRaises(RuntimeError):
            recorder.stop()
        process.kill.assert_called_once()
        self.assertTrue(self.raw.exists())
        self.assertIsNone(recorder.process)

    def test_original_alsa_error_is_retained_and_cleanup_is_quiet(self):
        recorder = AudioRecorder(self.tmp.name, "hw:CARD=missing,DEV=0")
        command = [sys.executable, "-c",
                   "import sys; sys.stderr.write('ALSA: Cannot get card index for missing\\n'); sys.exit(1)"]
        with patch.object(recorder, "command", return_value=command):
            recorder.start()
        recorder.process.wait(timeout=3)
        with self.assertRaisesRegex(RuntimeError, "Cannot get card index for missing"):
            recorder.check_running()
        with patch("audio_utils.LOGGER.exception") as log:
            recorder.close()
            recorder.close()
        log.assert_not_called()
        self.assertIsNone(recorder.process)
        self.assertIsNone(recorder._stderr)
        self.assertIn("Cannot get card index", recorder.error_log.read_text())

    def test_failed_launch_closes_the_diagnostic_file(self):
        recorder = AudioRecorder(self.tmp.name, "test")
        with patch("audio_utils.subprocess.Popen", side_effect=FileNotFoundError("arecord")):
            with self.assertRaises(FileNotFoundError):
                recorder.start()
        self.assertIsNone(recorder.process)
        self.assertIsNone(recorder._stderr)

    def test_user_stop_after_early_failure_includes_alsa_diagnostic(self):
        recorder = AudioRecorder(self.tmp.name, "missing")
        process = Mock()
        process.poll.return_value = process.returncode = 1
        recorder.process = process
        recorder.error_log = Path(self.tmp.name) / "failure.log"
        recorder.error_log.write_text("audio open error: Device or resource busy")
        with self.assertRaisesRegex(RuntimeError, "Device or resource busy"):
            recorder.stop()
        self.assertIsNone(recorder.process)


class ConfigTests(unittest.TestCase):
    def test_boot_config_is_idempotent_and_keeps_unrelated_settings(self):
        old = "# config\ndtparam=spi=on\n[cm4]\ndtparam=ant2\n[all]\ndtoverlay=googlevoicehat-soundcard\n"
        new = boot_config(old)
        self.assertEqual(boot_config(new), new)
        self.assertIn("dtparam=ant2", new)
        self.assertEqual(new.count("dtoverlay=googlevoicehat-soundcard"), 1)
        self.assertGreater(new.rfind("dtparam=spi=off"), new.find("dtparam=spi=on"))
        self.assertIn("dtparam=i2c_arm=on", new)

    def test_revision_marked_boot_configuration_is_migrated(self):
        for name in ("adrian-jpp", "meeting_notes-software"):
            with self.subTest(name=name):
                old = f"# BEGIN {name} CM4 A2\n[all]\ndtparam=spi=off\n# END {name} CM4 A2\n"
                updated = boot_config(old)
                self.assertIn("# BEGIN meeting_notes-software CM4\n", updated)
                self.assertEqual(updated.count("dtparam=spi=off"), 1)
                self.assertEqual(boot_config(updated), updated)

    def test_previous_installer_block_is_replaced(self):
        old = (
            "# BEGIN previous-software CM4\n[all]\ndtparam=i2c_arm=on\n"
            "dtparam=spi=off\ndtoverlay=googlevoicehat-soundcard\n# END previous-software CM4\n"
        )
        updated = boot_config(old)
        self.assertIn("# BEGIN meeting_notes-software CM4\n", updated)
        self.assertEqual(updated.count("dtparam=i2c_arm=on"), 1)
        self.assertEqual(updated.count("dtoverlay=googlevoicehat-soundcard"), 1)

    def test_conflicting_audio_overlay_is_reported(self):
        with self.assertRaises(ValueError):
            boot_config("dtoverlay=hifiberry-dac\n")

    def test_service_has_real_paths_and_unprivileged_user(self):
        template = (Path(__file__).resolve().parents[1] / "meeting_note.service").read_text()
        rendered = render_service(template, "/tmp/project with spaces", "pi")
        self.assertIn('ExecStart="/tmp/project with spaces/.venv/bin/python"', rendered)
        self.assertIn("User=pi", rendered)
        self.assertIn("WorkingDirectory=/tmp/project with spaces\n", rendered)
        self.assertIn("EnvironmentFile=-/tmp/project with spaces/.env\n", rendered)
        self.assertIn("KillMode=mixed", rendered)
        self.assertNotIn("@PROJECT_DIR@", rendered)

    def test_environment_can_override_audio_and_oled(self):
        with patch.dict(os.environ, {"AUDIO_DEVICE": "hw:2", "OLED_DRIVER": "sh1106"}):
            settings = Settings.from_env()
        self.assertEqual((settings.audio_device, settings.oled_driver), ("hw:2", "sh1106"))

    def test_gain_is_configurable(self):
        with patch.dict(os.environ, {"AUDIO_GAIN_DB": "18"}):
            self.assertEqual(Settings.from_env().audio_gain_db, 18)
        with patch.dict(os.environ, {"AUDIO_GAIN_DB": "nan"}):
            with self.assertRaises(ValueError):
                Settings.from_env()

    def test_button_is_bcm11_active_low_with_external_pullup(self):
        from gpiozero import Device
        from gpiozero.pins.mock import MockFactory
        with patch.object(Device, "pin_factory", MockFactory()):
            button = create_record_button()
            try:
                self.assertEqual(BUTTON_PIN, 11)
                button.pin.drive_high()
                self.assertFalse(button.is_pressed)
                button.pin.drive_low()
                self.assertTrue(button.is_pressed)
                self.assertEqual(button.pull_up, None)
            finally:
                button.close()


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw = Path(self.tmp.name) / "meeting_stereo.wav"
        stereo_fixture(self.raw)
        self.recorder = Mock()
        self.recorder.start.return_value = self.raw
        self.recorder.stop.return_value = self.raw
        self.fsm = RecorderFSM(Mock(), Mock(), replace(Settings(), recordings_dir=Path(self.tmp.name),
                                                        recipients=("recipient@example.invalid",)),
                               recorder=self.recorder, button=Mock())
        self.addCleanup(self.fsm.close)

    def press(self):
        self.fsm._button.when_pressed()
        self.fsm._handle_events()

    def test_press_start_stop_and_processing_completion(self):
        self.press()
        self.assertEqual(self.fsm._app_state.state, State.RECORDING)
        with patch("main.threading.Thread"):
            self.press()
        self.assertEqual(self.fsm._app_state.state, State.PROCESSING)
        self.recorder.stop.assert_called_once()
        self.fsm._events.put((Event.PROCESSING_DONE, None))
        self.fsm._handle_events()
        self.assertEqual(self.fsm._app_state.state, State.IDLE)

    def test_dead_microphone_enters_error_and_button_can_dismiss(self):
        self.press()
        self.recorder.check_running.side_effect = RuntimeError("device unavailable")
        with self.assertLogs("meeting-recorder", level="ERROR"):
            self.fsm._tick()
        self.assertEqual(self.fsm._app_state.state, State.ERROR)
        self.press()
        self.assertEqual(self.fsm._app_state.state, State.IDLE)

    def test_transcription_receives_mono_and_saves_local_results(self):
        with patch("mistral_wrapper.transcribe", return_value="Transcript") as transcribe, \
             patch("mistral_wrapper.generate_report", return_value="# Report"), \
             patch("gmail_sender.send_email") as mail:
            self.fsm._process_audio(self.raw)
        audio = Path(transcribe.call_args.kwargs["audio_path"])
        self.assertEqual(audio.with_suffix(".transcript.txt").read_text(), "Transcript")
        self.assertEqual(audio.with_suffix(".report.md").read_text(), "# Report")
        with wave.open(str(audio), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth()), (1, 2))
        self.assertFalse(self.raw.exists())
        mail.assert_called_once()
        self.assertEqual(mail.call_args.kwargs["recipients"], ["recipient@example.invalid"])

    def test_network_failure_is_visible_and_audio_survives(self):
        self.fsm._app_state.state = State.PROCESSING
        with patch("mistral_wrapper.transcribe", side_effect=RuntimeError("offline")), \
             patch("gmail_sender.send_email") as mail, \
             self.assertLogs("meeting-recorder", level="ERROR"):
            self.fsm._process_audio(self.raw)
            self.fsm._handle_events()
        self.assertEqual(self.fsm._app_state.state, State.ERROR)
        self.assertTrue(Path(self.tmp.name, "meeting.wav").exists())
        mail.assert_not_called()


class TranscriptionTests(unittest.TestCase):
    def test_text_fallback_when_provider_returns_no_segments(self):
        from mistral_wrapper import transcribe
        with tempfile.NamedTemporaryFile(suffix=".wav") as audio, patch("mistral_wrapper.Mistral") as client, \
             patch.dict(os.environ, {"MISTRAL_API_KEY": "test-only"}):
            response = client.return_value.__enter__.return_value.audio.transcriptions.complete.return_value
            response.segments, response.text = None, "Recognized speech"
            self.assertEqual(transcribe.__wrapped__(audio.name), "Recognized speech")

    def test_empty_transcription_is_reported(self):
        from mistral_wrapper import transcribe
        with tempfile.NamedTemporaryFile(suffix=".wav") as audio, patch("mistral_wrapper.Mistral") as client, \
             patch.dict(os.environ, {"MISTRAL_API_KEY": "test-only"}):
            response = client.return_value.__enter__.return_value.audio.transcriptions.complete.return_value
            response.segments, response.text = [], ""
            with self.assertRaises(ValueError):
                transcribe.__wrapped__(audio.name)


class OptionalPeripheralTests(unittest.TestCase):
    def test_disconnected_display_does_not_fail_service_shutdown(self):
        from screen_utils import ScreenManager
        from luma.core.error import DeviceNotFoundError
        screen = ScreenManager.__new__(ScreenManager)
        screen._lock, screen._closed = threading.RLock(), False
        screen._device, screen._i2c = Mock(), Mock()
        screen._device.cleanup.side_effect = DeviceNotFoundError("disconnected")
        with self.assertLogs("meeting-recorder.screen", level="WARNING"):
            screen.close()
        screen.close()
        screen._i2c.cleanup.assert_called_once()

    def test_failed_display_initialization_releases_i2c(self):
        from screen_utils import ScreenManager
        from luma.core.error import DeviceNotFoundError
        with patch("screen_utils.i2c") as serial, \
             patch("screen_utils.ssd1306", side_effect=DeviceNotFoundError("NACK")):
            with self.assertRaises(DeviceNotFoundError):
                ScreenManager()
        serial.return_value.cleanup.assert_called_once()

    def test_missing_i2c_bus_does_not_block_startup(self):
        with patch("main.BatteryManager", side_effect=FileNotFoundError("no I2C bus")), \
             self.assertLogs("meeting-recorder", level="WARNING"):
            self.assertIsNone(create_optional_battery(Settings(), threading.RLock()))

    def test_missing_oled_does_not_block_startup(self):
        from luma.core.error import DeviceNotFoundError
        with patch("main.ScreenManager", side_effect=DeviceNotFoundError("NACK")), \
             self.assertLogs("meeting-recorder", level="WARNING"):
            self.assertIsNone(create_optional_screen(Settings(), threading.RLock()))

    def test_recording_loop_runs_without_battery_and_display(self):
        recorder = Mock()
        recorder.start.return_value = Path("unused_stereo.wav")
        recorder.stop.return_value = Path("unused_stereo.wav")
        button = Mock()
        fsm = RecorderFSM(None, None, Settings(), recorder=recorder, button=button)
        fsm._process_audio = lambda _: fsm._events.put((Event.PROCESSING_DONE, None))
        worker = threading.Thread(target=fsm.start)
        worker.start()
        def wait_for(predicate):
            deadline = time.monotonic() + 2
            while not predicate() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(predicate())
        try:
            button.when_pressed()
            wait_for(lambda: fsm._app_state.state == State.RECORDING)
            button.when_pressed()
            wait_for(lambda: recorder.stop.called and fsm._app_state.state == State.IDLE)
            self.assertIsNone(fsm._device_state.battery_percentage)
        finally:
            fsm.request_stop()
            worker.join(timeout=3)
        self.assertFalse(worker.is_alive())

    def test_diagnostics_still_checks_audio_without_optional_devices(self):
        with patch("main.create_optional_battery", return_value=None), \
             patch("main.create_optional_screen", return_value=None), \
             patch("main.create_record_button", return_value=Mock()), \
             patch("main.AudioRecorder.check_tools"), \
             patch("main.subprocess.run") as run, patch("builtins.print"):
            check_hardware(Settings())
        self.assertEqual(run.call_count, 2)
        self.assertIn("/dev/null", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
