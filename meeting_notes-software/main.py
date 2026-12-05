import argparse
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto
import logging
from pathlib import Path
from queue import Empty, SimpleQueue
import signal
import subprocess
import sys
import threading
import time

from dotenv import load_dotenv

from audio_utils import AudioRecorder, convert_left_channel
from battery_utils import BatteryManager
from config import BUTTON_PIN, PROJECT_DIR, Settings
from screen_utils import ScreenManager
from luma.core.error import DeviceNotFoundError

LOGGER = logging.getLogger("meeting-recorder")


def create_record_button():
    from gpiozero import Button
    # R15 supplies the pull-up. SW1 is active LOW; no opposing internal pull-down.
    return Button(BUTTON_PIN, pull_up=None, active_state=False, bounce_time=0.1)


def create_optional_battery(settings, lock):
    try:
        return BatteryManager(settings.battery_address, settings.i2c_bus, lock=lock)
    except OSError as exc:
        LOGGER.warning("Battery monitoring unavailable; continuing without it: %s", exc)
        return None


def create_optional_screen(settings, lock):
    try:
        return ScreenManager(settings.oled_address, settings.i2c_bus, settings.oled_driver, lock)
    except (OSError, DeviceNotFoundError) as exc:
        LOGGER.warning("OLED unavailable; continuing without display: %s", exc)
        return None


class State(Enum):
    IDLE = auto()
    RECORDING = auto()
    PROCESSING = auto()
    ERROR = auto()


class Event(Enum):
    BUTTON = auto()
    PROCESSING_DONE = auto()
    PROCESSING_FAILED = auto()


@dataclass
class DeviceState:
    battery_percentage: float | None = None


@dataclass
class AppState:
    state: State = State.IDLE
    timer_seconds: int = 0
    audio_file: str | None = None
    error: str = ""


class ScreenTask(threading.Thread):
    def __init__(self, screen, app_state, device_state, stop):
        super().__init__(daemon=True, name="oled")
        self.screen, self.app, self.device, self.stop = screen, app_state, device_state, stop

    def run(self):
        if self.screen is None:
            return
        frame = 0
        while not self.stop.is_set():
            try:
                battery = self.device.battery_percentage
                match self.app.state:
                    case State.IDLE:
                        self.screen.display_idle(battery, frame)
                    case State.RECORDING:
                        self.screen.display_timer(self.app.timer_seconds, battery)
                    case State.PROCESSING:
                        self.screen.display_processing(battery)
                    case State.ERROR:
                        self.screen.display_error("See journal", battery)
            except Exception:
                LOGGER.exception("OLED update failed")
                if self.stop.wait(2):
                    return
            frame += 1
            self.stop.wait(0.2)


class BatteryTask(threading.Thread):
    def __init__(self, manager, device_state, stop):
        super().__init__(daemon=True, name="battery")
        self.manager, self.device, self.stop = manager, device_state, stop

    def run(self):
        if self.manager is None:
            return
        unavailable = False
        while not self.stop.is_set():
            try:
                self.manager.get_version()
                data = self.manager.get_data()
                self.device.battery_percentage = data.percentage
                unavailable = False
                LOGGER.info("Battery %.3f V, %.1f%%", data.voltage, data.percentage * 100)
            except OSError as exc:
                self.device.battery_percentage = None
                if not unavailable:
                    LOGGER.warning("MAX17048 unavailable; USB-only operation continues: %s", exc)
                unavailable = True
            self.stop.wait(10)


class RecorderFSM:
    def __init__(self, battery_manager, screen_manager, settings=None, *, recorder=None, button=None):
        self.settings = settings or Settings.from_env()
        self._events = SimpleQueue()
        self._app_state, self._device_state = AppState(), DeviceState()
        self._stop = threading.Event()
        self._record_start_time = 0.0
        self._recorder = recorder or AudioRecorder(self.settings.recordings_dir, self.settings.audio_device)
        self._button = button if button is not None else create_record_button()
        self._button.when_pressed = lambda: self._events.put((Event.BUTTON, None))
        self._battery_task = BatteryTask(battery_manager, self._device_state, self._stop)
        self._screen_task = ScreenTask(screen_manager, self._app_state, self._device_state, self._stop)

    def request_stop(self, *_):
        self._stop.set()

    def start(self):
        self._screen_task.start()
        self._battery_task.start()
        try:
            while not self._stop.is_set():
                self._handle_events()
                self._tick()
                self._stop.wait(0.02)
        finally:
            self.close()

    def _fail(self, message):
        LOGGER.error("%s", message)
        self._app_state.error = str(message)
        self._app_state.state = State.ERROR

    def _handle_events(self):
        while True:
            try:
                event, message = self._events.get_nowait()
            except Empty:
                return
            match self._app_state.state:
                case State.IDLE:
                    if event == Event.BUTTON:
                        try:
                            raw = self._recorder.start()
                            self._app_state.audio_file = str(raw)
                            self._app_state.timer_seconds = 0
                            self._record_start_time = time.monotonic()
                            self._app_state.state = State.RECORDING
                            LOGGER.info("Recording %s", raw)
                        except Exception as exc:
                            LOGGER.exception("Could not start microphone capture")
                            self._fail(exc)
                case State.RECORDING:
                    if event == Event.BUTTON:
                        self._app_state.state = State.PROCESSING
                        try:
                            raw = self._recorder.stop()
                        except Exception as exc:
                            LOGGER.exception("Could not stop microphone capture")
                            self._fail(exc)
                        else:
                            threading.Thread(target=self._process_audio, args=(Path(raw),),
                                             daemon=True, name="transcription").start()
                case State.PROCESSING:
                    if event == Event.PROCESSING_DONE:
                        self._app_state.state = State.IDLE
                    elif event == Event.PROCESSING_FAILED:
                        self._fail(message)
                case State.ERROR:
                    if event == Event.BUTTON:
                        self._app_state.error = ""
                        self._app_state.state = State.IDLE

    def _tick(self):
        if self._app_state.state == State.RECORDING:
            try:
                self._recorder.check_running()
            except RuntimeError as exc:
                self._recorder.close()
                self._fail(exc)
                return
            self._app_state.timer_seconds = int(time.monotonic() - self._record_start_time)

    def _process_audio(self, raw):
        try:
            # Import cloud clients only for processing, never for hardware checks.
            from mistral_wrapper import transcribe, generate_report
            from gmail_sender import send_email
            audio = convert_left_channel(raw, gain_db=self.settings.audio_gain_db)
            self._app_state.audio_file = str(audio)
            raw.unlink()  # Validated mono copy exists; avoid retaining huge stereo files.
            if self._stop.is_set():
                return
            transcript = transcribe(audio_path=str(audio))
            audio.with_suffix(".transcript.txt").write_text(transcript, encoding="utf-8")
            if self._stop.is_set():
                return
            report = generate_report(transcript=transcript)
            audio.with_suffix(".report.md").write_text(report, encoding="utf-8")
            if self._stop.is_set():
                return
            send_email(subject=f"Meeting minutes - {datetime.now():%Y-%m-%d_%H-%M-%S}",
                       markdown_body=report, recipients=list(self.settings.recipients))
        except Exception as exc:
            LOGGER.exception("Audio processing failed; existing local files are retained")
            self._events.put((Event.PROCESSING_FAILED, str(exc)))
        else:
            self._events.put((Event.PROCESSING_DONE, None))

    def close(self):
        self._stop.set()
        self._button.close()
        self._recorder.close()
        for task in [self._screen_task, self._battery_task]:
            if task.is_alive():
                task.join(timeout=3)


def check_hardware(settings):
    """Explicit diagnostics; no API request or email is sent."""
    AudioRecorder.check_tools()
    lock = threading.RLock()
    manager = create_optional_battery(settings, lock)
    screen = button = None
    try:
        percentage = None
        if manager is not None:
            try:
                print(f"MAX17048: version 0x{manager.get_version():04x}, {manager.get_data()}")
                percentage = manager.estimate_remaining()
            except OSError as exc:
                print(f"MAX17048 unavailable (optional; USB-only operation supported): {exc}")
        screen = create_optional_screen(settings, lock)
        if screen is not None:
            screen.display_idle(percentage, 0)
            print(f"OLED: {settings.oled_driver} on I2C-{settings.i2c_bus} @0x{settings.oled_address:02x}")
        else:
            print("OLED absent (optional; operation without display supported)")
        button = create_record_button()
        print(f"SW1: BCM GPIO{BUTTON_PIN}, active low, pressed={button.is_pressed}")
        subprocess.run(["arecord", "-l"], check=True)
        # Opening the selected card validates the exact 48kHz/S32/stereo format.
        subprocess.run(["arecord", "-D", settings.audio_device, "-r", "48000", "-f",
                        "S32_LE", "-c", "2", "-d", "1", "-t", "raw", "/dev/null"], check=True)
        print("Capture format accepted. Use --record-test 5 to check the actual signal.")
    finally:
        if button is not None:
            button.close()
        if screen is not None:
            screen.close()
        if manager is not None:
            manager.close()


def main():
    load_dotenv(PROJECT_DIR / ".env")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout)])
    parser = argparse.ArgumentParser(description="CM4 meeting_notes meeting recorder")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-hardware", action="store_true")
    mode.add_argument("--record-test", type=float, metavar="SECONDS", help="Record locally without cloud calls")
    args = parser.parse_args()
    settings = Settings.from_env()
    if not args.check_hardware and args.record_test is None and not settings.recipients:
        parser.error("Set REPORT_RECIPIENTS in .env to enable email delivery")
    if args.check_hardware:
        check_hardware(settings)
        return
    AudioRecorder.check_tools()
    if args.record_test is not None:
        if not 0 < args.record_test <= 60:
            parser.error("--record-test must be between 0 and 60 seconds")
        recorder = AudioRecorder(settings.recordings_dir, settings.audio_device)
        try:
            recorder.start()
            time.sleep(args.record_test)
            print(convert_left_channel(recorder.stop(), gain_db=settings.audio_gain_db))
        finally:
            recorder.close()
        return
    lock = threading.RLock()
    battery = create_optional_battery(settings, lock)
    screen = None
    try:
        screen = create_optional_screen(settings, lock)
        fsm = RecorderFSM(battery, screen, settings)
        signal.signal(signal.SIGTERM, fsm.request_stop)
        signal.signal(signal.SIGINT, fsm.request_stop)
        fsm.start()
    finally:
        if screen is not None:
            screen.close()
        if battery is not None:
            battery.close()


if __name__ == "__main__":
    main()
