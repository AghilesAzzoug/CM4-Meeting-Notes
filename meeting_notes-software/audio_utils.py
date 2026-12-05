"""ICS-43434: 48kHz stereo S32_LE capture, left slot -> 16kHz mono WAV."""
from datetime import datetime
import logging
import math
from pathlib import Path
import shutil
import signal
import subprocess
import wave

LOGGER = logging.getLogger("meeting-recorder.audio")


def validate_wav(path, *, channels=None, sample_width=None, sample_rate=None):
    with wave.open(str(path), "rb") as wav:
        actual = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
        if any(e is not None and a != e for a, e in zip(
            actual, (channels, sample_width, sample_rate)
        )):
            raise ValueError(f"Unexpected WAV format {actual}: {path}")
        if wav.getnframes() == 0 or not wav.readframes(1):
            raise ValueError(f"Empty recording: {path}")


def convert_left_channel(source, *, gain_db=0.0):
    # MK1 LR is grounded: select channel zero, never average both I2S slots.
    source = Path(source)
    if not math.isfinite(gain_db) or not 0 <= gain_db <= 40:
        raise ValueError("Audio gain must be between 0 and 40 dB")
    validate_wav(source, channels=2, sample_width=4, sample_rate=48000)
    target = source.with_name(source.stem.removesuffix("_stereo") + ".wav")
    if target == source or target.exists():
        raise FileExistsError(f"Refusing to overwrite recording: {target}")
    temp = target.with_suffix(".tmp.wav")
    if temp.exists():
        raise FileExistsError(f"Refusing to overwrite temporary recording: {temp}")
    # Resample before limiting so the final sample-rate conversion cannot
    # introduce new peaks after the limiter.
    filters = "pan=mono|c0=c0,aresample=16000"
    if gain_db > 0:
        filters += f",volume={gain_db:g}dB,alimiter=limit=0.95:level=false:latency=true"
    try:
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(source),
            "-af", filters, "-ar", "16000", "-c:a", "pcm_s16le", str(temp),
        ], check=True)
        validate_wav(temp, channels=1, sample_width=2, sample_rate=16000)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target


class AudioRecorder:
    def __init__(self, directory, device):
        self.directory = Path(directory)
        self.device = device
        self.process = None
        self.path = None
        self.error_log = None
        self._stderr = None

    @staticmethod
    def check_tools():
        for tool in ["arecord", "ffmpeg"]:
            if shutil.which(tool) is None:
                raise RuntimeError(f"{tool} missing; run setup.sh on the CM4")

    def command(self, path):
        return ["arecord", "-D", self.device, "-f", "S32_LE", "-r", "48000",
                "-c", "2", "-t", "wav", "--fatal-errors", str(path)]

    def start(self):
        if self.process is not None:
            raise RuntimeError("A recording is already active")
        self.directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.path = self.directory / f"recording_{stamp}_stereo.wav"
        self.error_log = self.path.with_suffix(".arecord.log")
        self._stderr = self.error_log.open("x", encoding="utf-8")
        try:
            self.process = subprocess.Popen(self.command(self.path), stdin=subprocess.DEVNULL,
                                            stderr=self._stderr)
        except BaseException:
            self._close_log()
            raise
        return self.path

    def _close_log(self):
        if self._stderr is not None:
            self._stderr.close()
            self._stderr = None

    def _failure_message(self, code):
        detail = ""
        if self.error_log is not None:
            try:
                with self.error_log.open("rb") as log:
                    log.seek(0, 2)
                    log.seek(max(0, log.tell() - 4096))
                    detail = log.read().decode("utf-8", errors="replace").strip()
            except OSError:
                pass
        message = f"arecord exited unexpectedly ({code}); device={self.device}"
        if detail:
            message += f"\nALSA: {detail}"
        if self.error_log is not None:
            message += f"\nCapture log: {self.error_log}"
        return message

    def check_running(self):
        if self.process is None:
            raise RuntimeError("No active microphone capture")
        code = self.process.poll()
        if code is not None:
            raise RuntimeError(self._failure_message(code))

    def stop(self):
        process = self.process
        if process is None:
            raise RuntimeError("No active recording")
        try:
            if process.poll() is not None:
                raise RuntimeError(self._failure_message(process.returncode))
            process.send_signal(signal.SIGINT)
            try:
                code = process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise RuntimeError(f"Capture did not stop cleanly; retained: {self.path}")
            # alsa-utils can return 1 on requested SIGINT; require valid WAV too.
            if code not in (0, 1, -signal.SIGINT):
                raise RuntimeError(self._failure_message(code))
            validate_wav(self.path, channels=2, sample_width=4, sample_rate=48000)
            return self.path
        finally:
            self.process = None
            self._close_log()

    def close(self):
        if self.process is None:
            self._close_log()
            return
        if self.process.poll() is not None:
            # check_running/stop already reported the original ALSA error.
            # Do not attempt another stop and obscure it with a cleanup trace.
            self.process.wait()
            self.process = None
            self._close_log()
            return
        try:
            self.stop()
        except (OSError, ValueError, RuntimeError, wave.Error):
            LOGGER.exception("Could not finalize capture during shutdown")
