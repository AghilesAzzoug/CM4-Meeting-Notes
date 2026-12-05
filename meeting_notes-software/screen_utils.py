from time import sleep
from luma.core.interface.serial import i2c
from luma.core.render import canvas
from luma.oled.device import sh1106, ssd1306
from PIL import ImageFont
from threading import RLock
import logging
from luma.core.error import DeviceNotFoundError

_DEFAULT_ADDR = 0x3C
LOGGER = logging.getLogger("meeting-recorder.screen")

big_font = ImageFont.load_default(size=20)
small_font = ImageFont.load_default(size=15)


class ScreenManager:
    def __init__(self, i2c_addr: int = _DEFAULT_ADDR, i2c_bus=1, driver="ssd1306", lock=None) -> None:
        self._i2c_addr = i2c_addr

        self._lock = lock if lock is not None else RLock()
        self._closed = False
        drivers = {"ssd1306": ssd1306, "sh1106": sh1106}
        if driver not in drivers:
            raise ValueError("OLED_DRIVER must be ssd1306 or sh1106")
        self._i2c = i2c(port=i2c_bus, address=self._i2c_addr)
        try:
            self._device = drivers[driver](self._i2c, width=128, height=64)
        except BaseException:
            self._i2c.cleanup()
            raise

    def draw_battery(self, draw, battery_percentage: float) -> None:
        if battery_percentage is None:
            draw.text((102, 1), "?", fill="white")
            return
        battery_percentage = battery_percentage * 100
        x = 100
        y = 2

        battery_percentage = max(0, min(100, battery_percentage))
        draw.rectangle((x, y, x + 20, y + 10), outline="white")
        draw.rectangle((x + 21, y + 4, x + 23, y + 8), fill="white")
        inner_x = x + 2
        inner_y = y + 2
        inner_w = 16
        inner_h = 6
        fill_w = int((battery_percentage / 100) * inner_w)
        if fill_w > 0:
            draw.rectangle(
                (inner_x, inner_y, inner_x + fill_w, inner_y + inner_h), fill="white"
            )
        if battery_percentage < 10:
            draw.text((x + 6, y - 1), "!", fill="white")

    def draw_cat(self, draw, x: int, y: int, frame: int) -> None:
        phase = frame % 2
        draw.rectangle((x, y, x + 10, y + 6), outline="white")
        draw.rectangle((x + 8, y - 4, x + 14, y + 2), outline="white")
        draw.point((x + 9, y - 5), fill="white")
        draw.point((x + 13, y - 5), fill="white")
        tail = (
            (x - 2, y + 2, x - 6, y - 1) if phase == 0 else (x - 2, y + 3, x - 6, y + 5)
        )
        draw.line(tail, fill="white")

        if phase == 0:
            draw.line((x + 2, y + 6, x + 2, y + 9), fill="white")
            draw.line((x + 7, y + 6, x + 7, y + 8), fill="white")
        else:
            draw.line((x + 2, y + 6, x + 2, y + 8), fill="white")
            draw.line((x + 7, y + 6, x + 7, y + 9), fill="white")

    def display_idle(self, battery_percentage: float = 0.8, frame: int = 0) -> None:
        cat_x = (frame * 2) % 140 - 10
        cat_y = 38
        with self._lock, canvas(self._device) as draw:
            draw.rectangle((0, 0, 125, 63), outline="white", fill="black")
            self.draw_battery(draw, battery_percentage)
            draw.text((45, 2), "READY", fill="white")
            self.draw_cat(draw, cat_x, cat_y, frame)

    def display_timer(self, n_secs: int, battery_percentage: float = 1) -> None:
        hours = n_secs // 3600
        minutes = (n_secs % 3600) // 60
        seconds = n_secs % 60
        time_str = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        with self._lock, canvas(self._device) as draw:
            draw.rectangle((0, 0, 125, 63), outline="white", fill="black")
            self.draw_battery(draw, battery_percentage)
            draw.text((20, 5), "Recording...", font=small_font, fill="white")
            draw.text((33, 25), time_str, font=small_font, fill="white")

    def display_processing(self, battery_percentage: float = 1) -> None:
        with self._lock, canvas(self._device) as draw:
            draw.rectangle((0, 0, 125, 63), outline="white", fill="black")
            self.draw_battery(draw, battery_percentage)
            draw.text((10, 22), "Taking  notes...", font=small_font, fill="white")

    def display_error(self, message="See journal", battery_percentage=None):
        with self._lock, canvas(self._device) as draw:
            self.draw_battery(draw, battery_percentage)
            draw.text((4, 18), "ERROR", font=small_font, fill="white")
            draw.text((4, 39), message[:20], fill="white")
            draw.text((4, 52), "Press to dismiss", fill="white")

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._device.cleanup()
            except (OSError, DeviceNotFoundError) as exc:
                LOGGER.warning("OLED unavailable during shutdown; continuing: %s", exc)
            finally:
                # A failed DISPLAYOFF command must not leave the I2C bus open.
                self._i2c.cleanup()


if __name__ == "__main__":
    n_sec = 0
    battery_percentage = 0.7
    sm = ScreenManager()
    while n_sec < 40:
        sm.display_idle(battery_percentage=battery_percentage, frame=n_sec)
        sleep(0.2)
        n_sec += 1

    n_sec = 36023
    while n_sec < 36030:
        sm.display_timer(n_secs=n_sec, battery_percentage=battery_percentage)
        sleep(1)
        n_sec += 1

    n_sec = 0
    while n_sec < 3:
        sm.display_processing(battery_percentage=battery_percentage)
        sleep(1)
        n_sec += 1
