"""Read-only MAX17048 gauge. It does not measure current, shunt or power."""
from dataclasses import dataclass
from threading import RLock
import time


@dataclass(frozen=True)
class BatteryData:
    voltage: float
    percentage: float  # Fraction 0..1, as expected by ScreenManager.


class BatteryManager:
    def __init__(self, i2c_addr=0x36, i2c_bus=1, *, bus=None, lock=None):
        self._i2c_addr = i2c_addr
        self._lock = lock if lock is not None else RLock()
        self._owns_bus = bus is None
        if bus is None:
            from smbus2 import SMBus
            bus = SMBus(i2c_bus)
        self._bus = bus

    def _read_word(self, register):
        # MAX17048 words are MSB first, unlike SMBus read_word_data ordering.
        data = self._bus.read_i2c_block_data(self._i2c_addr, register, 2)
        if len(data) != 2:
            raise OSError("Incomplete MAX17048 register read")
        return (data[0] << 8) | data[1]

    def get_version(self):
        with self._lock:
            version = self._read_word(0x08)
            if version & 0xFFF0 != 0x0010:
                raise OSError(f"Unexpected MAX17048 version: 0x{version:04x}")
            return version

    def get_data(self):
        with self._lock:
            voltage = self._read_word(0x02) * 78.125e-6
            percentage = self._read_word(0x04) / 25600.0
        return BatteryData(voltage, max(0.0, min(1.0, percentage)))

    def get_voltage(self):
        with self._lock:
            return self._read_word(0x02) * 78.125e-6

    def estimate_remaining(self):
        # ModelGauge SOC, not a ratio of cell voltage to charge voltage.
        with self._lock:
            return max(0.0, min(1.0, self._read_word(0x04) / 25600.0))

    def close(self):
        if self._owns_bus:
            self._bus.close()


if __name__ == "__main__":
    manager = BatteryManager()
    try:
        print(f"MAX17048 version: 0x{manager.get_version():04x}")
        while True:
            data = manager.get_data()
            print(f"Battery: {data.voltage:.3f} V, {data.percentage:.1%}")
            time.sleep(1)
    finally:
        manager.close()
