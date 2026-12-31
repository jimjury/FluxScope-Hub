"""MicroPython / Raspberry Pi Pico (RP2040), independent of the ESP32 Hub.

1 Hz low-voltage acquisition prototype. See README.md before wiring.
No charging, load control, SOC estimate, or replacement for battery protection.
"""
import json
import math

SOURCE_ID = 'battery-pico-01'
SAMPLE_MS = 1000
MAX_VOLTAGE_V = 4.35
MAX_CURRENT_A = 0.5


class INA219:
    """R100 (0.1 ohm) board only; 100 microampere current LSB."""
    def __init__(self, i2c, address=0x40):
        self.i2c, self.address = i2c, address
        # 32 V register range is not a physical 32 V input rating (chip: 26 V).
        # PGA /8, 12-bit bus/shunt, continuous shunt+bus conversion.
        self._write(0, 0x399F)
        self._write(5, 4096)  # 0.04096 / (0.0001 A * 0.1 ohm)

    def _write(self, register, value):
        self.i2c.writeto_mem(self.address, register, value.to_bytes(2, 'big'))

    def _read(self, register):
        raw = self.i2c.readfrom_mem(self.address, register, 2)
        if len(raw) != 2:
            raise ValueError('INA219 short register read')
        return raw[0] * 256 + raw[1]

    @staticmethod
    def _signed(value):
        return value - 65536 if value & 0x8000 else value

    def read(self):
        if self._read(5) != 4096 or self._read(0) != 0x399F:
            raise ValueError('INA219 reset or configuration changed')
        bus = self._read(2)
        if bus & 1:
            raise ValueError('INA219 overflow')
        shunt_v = self._signed(self._read(1)) * 0.00001
        current_a = self._signed(self._read(4)) * 0.0001
        # Bus voltage is measured at VIN-; reconstruct pack output at VIN+.
        return (bus >> 3) * 0.004 + shunt_v, current_a


def encode_frame(seq, elapsed_s, voltage_v, current_a, temperature_c, session):
    values = {'Voltage_V': voltage_v, 'Current_A': current_a, 'T': temperature_c}
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values.values()):
        raise ValueError('Non-finite sensor reading')
    if not 0 <= voltage_v <= MAX_VOLTAGE_V or abs(current_a) > MAX_CURRENT_A:
        raise ValueError('Reading exceeds this low-voltage prototype configuration')
    if not -55 <= temperature_c <= 125:
        raise ValueError('DS18B20 reading out of range')
    if not isinstance(seq, int) or seq < 0 or seq > 18446744073709551615:
        raise ValueError('Sequence out of range')
    if not isinstance(elapsed_s, (int, float)) or not math.isfinite(elapsed_s) or elapsed_s < 0:
        raise ValueError('Invalid sample time')
    packet = {'seq': str(seq), 'source_id': SOURCE_ID, 'session_id': session,
              'profile_revision': 1, 'sample_time': elapsed_s,
              'clock_domain': 'pico-uptime-' + session, 'values': values}
    raw = (json.dumps(packet) + '\n').encode('utf-8')
    if len(raw) > 511:
        raise ValueError('Frame exceeds Hub UART budget')
    return raw


def main():
    import time
    import os
    import binascii
    from machine import Pin, I2C, UART
    import onewire
    import ds18x20

    # USB is for MicroPython REPL/diagnostics only; never send REPL over UART0.
    uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1), bits=8, parity=None, stop=1)
    sensor = INA219(I2C(0, sda=Pin(4), scl=Pin(5), freq=100000))
    thermometer = ds18x20.DS18X20(onewire.OneWire(Pin(2)))
    roms = thermometer.scan()
    if len(roms) != 1:
        raise ValueError('Connect exactly one DS18B20; multiple probes need explicit ROM mapping')
    session = binascii.hexlify(os.urandom(8)).decode()
    seq, elapsed_ms, last = 0, 0, time.ticks_ms()
    while True:
        start = time.ticks_ms()
        try:
            thermometer.convert_temp()
            time.sleep_ms(750)  # Required conversion wait at 12-bit resolution.
            temperature = thermometer.read_temp(roms[0])  # Driver checks CRC.
            voltage, current = sensor.read()
            now = time.ticks_ms()
            elapsed_ms += time.ticks_diff(now, last)
            last = now
            frame = encode_frame(seq, elapsed_ms / 1000, voltage, current, temperature, session)
            sent = uart.write(frame)
            if sent != len(frame):
                raise OSError('UART partial write; end this segment before reconnecting')
        except Exception as error:
            # No fake zeros or stale readings; fail this segment explicitly.
            print('Battery acquisition stopped:', error)
            raise
        seq += 1
        time.sleep_ms(max(0, SAMPLE_MS - time.ticks_diff(time.ticks_ms(), start)))


if __name__ == '__main__':
    main()
