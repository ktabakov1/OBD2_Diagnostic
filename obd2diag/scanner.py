"""OBD2 services built on any Adapter."""

from .adapters.base import AdapterError, NoData
from .dtc import DESCRIPTIONS, decode
from .pids import PIDS

STORED, PENDING, PERMANENT = 0x03, 0x07, 0x0A

_CONTINUOUS = ("Misfire", "Fuel system", "Components")
_SPARK = (
    "Catalyst", "Heated catalyst", "Evaporative system", "Secondary air",
    "A/C refrigerant", "O2 sensor", "O2 sensor heater", "EGR",
)
_DIESEL = (
    "NMHC catalyst", "NOx/SCR aftertreatment", None, "Boost pressure",
    None, "Exhaust gas sensor", "Particulate filter", "EGR/VVT",
)


class Scanner:
    def __init__(self, adapter):
        self.adapter = adapter

    def _replies(self, request):
        """Yield (ecu, payload) for positive replies to this request."""
        try:
            responses = self.adapter.request(bytes(request))
        except NoData:
            return
        expected = bytes([request[0] + 0x40, *request[1:2]])
        for ecu, messages in responses.items():
            for message in messages:
                if message.startswith(expected):
                    yield ecu, message

    def supported_pids(self):
        supported = set()
        for base in range(0x00, 0xC0, 0x20):
            bits = 0
            for _, message in self._replies([0x01, base]):
                bits |= int.from_bytes(message[2:6].ljust(4, b"\0"), "big")
            supported.update(base + i for i in range(1, 33) if bits >> (32 - i) & 1)
            if base + 0x20 not in supported:
                break
        return supported

    def read_pid(self, code):
        """Return the value of a live data PID, or None if unavailable."""
        pid = PIDS[code]
        for _, message in self._replies([0x01, code]):
            data = message[2:]
            if len(data) >= pid.size:
                return pid.decode(data)
        return None

    def read_codes(self, mode=STORED):
        """Return [(ecu, code, description)] for stored, pending or permanent."""
        codes = []
        try:
            responses = self.adapter.request(bytes([mode]))
        except NoData:
            return codes
        for ecu, messages in responses.items():
            for message in messages:
                if not message or message[0] != mode + 0x40:
                    continue
                if self.adapter.is_can:  # 43 <count> <pairs>
                    data = message[2 : 2 + 2 * message[1]] if len(message) > 1 else b""
                else:  # 43 <three pairs, zero padded>
                    data = message[1:]
                for i in range(0, len(data) - 1, 2):
                    if data[i] or data[i + 1]:
                        code = decode(data[i], data[i + 1])
                        codes.append((ecu, code, DESCRIPTIONS.get(code, "")))
        return codes

    def clear_codes(self):
        """Erase codes, freeze frame and readiness results (mode 04)."""
        try:
            responses = self.adapter.request(b"\x04")
        except NoData as exc:
            raise AdapterError("The car did not confirm the clear request") from exc
        replies = [m for messages in responses.values() for m in messages]
        final = [m for m in replies if not (m[:1] == b"\x7f" and m[2:3] == b"\x78")]
        if not final or any(m[:1] != b"\x44" for m in final):
            raise AdapterError(
                "The car refused to clear codes. Try with ignition on and engine off."
            )

    def readiness(self):
        """Return MIL state, code count and monitor status from the engine ECU."""
        replies = [m for _, m in self._replies([0x01, 0x01]) if len(m) >= 6]
        if not replies:
            return None
        a, b, c, d = replies[0][2:6]
        monitors = {}
        for bit, name in enumerate(_CONTINUOUS):
            if b >> bit & 1:
                monitors[name] = not b >> (bit + 4) & 1
        for bit, name in enumerate(_DIESEL if b & 0x08 else _SPARK):
            if name and c >> bit & 1:
                monitors[name] = not d >> bit & 1
        return {
            "mil": any(m[2] & 0x80 for m in replies),
            "count": sum(m[2] & 0x7F for m in replies),
            "monitors": monitors,
        }

    def vin(self):
        by_ecu = {}
        for ecu, message in self._replies([0x09, 0x02]):
            by_ecu.setdefault(ecu, []).append(message)
        for messages in by_ecu.values():
            if self.adapter.is_can:  # 49 02 01 <17 characters>
                data = messages[0][3:]
            else:  # several 49 02 <sequence> <4 bytes>
                data = b"".join(m[3:] for m in sorted(messages, key=lambda m: m[2:3]))
            text = data.replace(b"\0", b"").decode("ascii", "replace").strip()
            if text:
                return text
        return None
