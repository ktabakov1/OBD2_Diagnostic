"""Mode 01 live data definitions (SAE J1979)."""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Pid:
    code: int
    name: str
    unit: str
    size: int
    decode: Callable


def _u16(d):
    return d[0] * 256 + d[1]


def _percent(d):
    return d[0] * 100 / 255


def _temp(d):
    return d[0] - 40


def _trim(d):
    return (d[0] - 128) * 100 / 128


PIDS = {
    p.code: p
    for p in (
        Pid(0x04, "Engine load", "%", 1, _percent),
        Pid(0x05, "Coolant temperature", "°C", 1, _temp),
        Pid(0x06, "Short term fuel trim B1", "%", 1, _trim),
        Pid(0x07, "Long term fuel trim B1", "%", 1, _trim),
        Pid(0x08, "Short term fuel trim B2", "%", 1, _trim),
        Pid(0x09, "Long term fuel trim B2", "%", 1, _trim),
        Pid(0x0A, "Fuel pressure", "kPa", 1, lambda d: d[0] * 3),
        Pid(0x0B, "Intake manifold pressure", "kPa", 1, lambda d: d[0]),
        Pid(0x0C, "Engine speed", "rpm", 2, lambda d: _u16(d) / 4),
        Pid(0x0D, "Vehicle speed", "km/h", 1, lambda d: d[0]),
        Pid(0x0E, "Timing advance", "°", 1, lambda d: d[0] / 2 - 64),
        Pid(0x0F, "Intake air temperature", "°C", 1, _temp),
        Pid(0x10, "Mass air flow", "g/s", 2, lambda d: _u16(d) / 100),
        Pid(0x11, "Throttle position", "%", 1, _percent),
        Pid(0x1F, "Run time since start", "s", 2, _u16),
        Pid(0x21, "Distance with MIL on", "km", 2, _u16),
        Pid(0x23, "Fuel rail pressure", "kPa", 2, lambda d: _u16(d) * 10),
        Pid(0x2C, "Commanded EGR", "%", 1, _percent),
        Pid(0x2F, "Fuel level", "%", 1, _percent),
        Pid(0x31, "Distance since codes cleared", "km", 2, _u16),
        Pid(0x33, "Barometric pressure", "kPa", 1, lambda d: d[0]),
        Pid(0x42, "Control module voltage", "V", 2, lambda d: _u16(d) / 1000),
        Pid(0x46, "Ambient air temperature", "°C", 1, _temp),
        Pid(0x49, "Accelerator pedal position", "%", 1, _percent),
        Pid(0x5C, "Engine oil temperature", "°C", 1, _temp),
        Pid(0x5E, "Fuel rate", "L/h", 2, lambda d: _u16(d) / 20),
    )
}
