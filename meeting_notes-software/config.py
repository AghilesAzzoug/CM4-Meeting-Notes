"""CM4 meeting_notes defaults; all GPIO numbers use BCM numbering."""
from dataclasses import dataclass
import os
import math
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
BUTTON_PIN = 11  # SW1 grounds GPIO11; R15 is its external 10k pull-up.


@dataclass(frozen=True)
class Settings:
    i2c_bus: int = 1
    battery_address: int = 0x36
    oled_address: int = 0x3C
    oled_driver: str = "ssd1306"
    audio_device: str = "hw:CARD=sndrpigooglevoi,DEV=0"
    audio_gain_db: float = 12.0
    recordings_dir: Path = PROJECT_DIR / "recordings"
    recipients: tuple[str, ...] = ()

    @classmethod
    def from_env(cls):
        gain = float(os.environ.get("AUDIO_GAIN_DB", "12"))
        if not math.isfinite(gain) or not 0 <= gain <= 40:
            raise ValueError("AUDIO_GAIN_DB must be between 0 and 40 dB")
        path = Path(os.environ.get("RECORDINGS_DIR", "recordings")).expanduser()
        if not path.is_absolute():
            path = PROJECT_DIR / path
        recipients = tuple(
            address.strip()
            for address in os.environ.get("REPORT_RECIPIENTS", "").split(",")
            if address.strip()
        )
        return cls(
            i2c_bus=int(os.environ.get("I2C_BUS", "1"), 0),
            battery_address=int(os.environ.get("BATTERY_I2C_ADDRESS", "0x36"), 0),
            oled_address=int(os.environ.get("OLED_I2C_ADDRESS", "0x3c"), 0),
            oled_driver=os.environ.get("OLED_DRIVER", "ssd1306").lower(),
            audio_device=os.environ.get("AUDIO_DEVICE", cls.audio_device),
            audio_gain_db=gain,
            recordings_dir=path, recipients=recipients,
        )
