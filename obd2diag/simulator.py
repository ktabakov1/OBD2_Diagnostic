"""A fake ELM327 plus car, so the app can be tried without hardware.

It speaks the adapter's serial protocol, which means the real driver is used.
It imitates a CAN (ISO 15765-4, 11 bit, 500 kbaud) petrol car.
"""

import math
import time

VIN = b"SIMULATEDVIN00001"
ECU = "7E8"


class SimulatedELM327:
    def __init__(self):
        self.stored = [(0x03, 0x01), (0x04, 0x20), (0x01, 0x71)]
        self.pending = [(0x01, 0x28)]
        self._reply = bytearray()
        self._input = bytearray()
        self._start = time.monotonic()
        self._module = None  # set while a single module is addressed

    # pyserial-like interface
    def write(self, data):
        self._input += data
        while b"\r" in self._input:
            line, _, rest = bytes(self._input).partition(b"\r")
            self._input = bytearray(rest)
            command = line.decode("ascii").replace(" ", "").upper()
            self._reply += ("\r".join(self._handle(command)) + "\r\r>").encode("ascii")

    def read(self, size=1):
        chunk = bytes(self._reply[:size])
        del self._reply[:size]
        return chunk

    def reset_input_buffer(self):
        self._reply.clear()

    def close(self):
        self._reply.clear()

    def _handle(self, command):
        if command.startswith("ATCEA"):
            self._module = int(command[5:], 16) if command[5:] else None
        elif command == "ATD":
            self._module = None
        if command.startswith("AT"):
            return [
                {
                    "ATZ": "ELM327 v1.5 (simulator)",
                    "ATRV": "14.1V",
                    "ATDP": "AUTO, ISO 15765-4 (CAN 11/500)",
                    "ATDPN": "A6",
                }.get(command, "OK")
            ]
        try:
            request = bytes.fromhex(command)
        except ValueError:
            return ["?"]
        if self._module is not None:
            return self._module_reply(self._module, request)
        payload = self._respond(request)
        return self._frames(payload) if payload else ["NO DATA"]

    def _live_data(self):
        t = time.monotonic() - self._start
        wave = math.sin(t / 3)
        rpm = int((1500 + 700 * wave) * 4)
        maf = int((8 + 4 * wave) * 100)
        return {
            0x01: bytes([(0x80 if self.stored else 0) | len(self.stored), 0x07, 0xE5, 0x20]),
            0x04: bytes([int(90 + 30 * wave)]),
            0x05: bytes([90 + 40]),
            0x06: bytes([128 + int(4 * wave)]),
            0x07: bytes([131]),
            0x0C: rpm.to_bytes(2, "big"),
            0x0D: bytes([int(50 + 20 * wave)]),
            0x0F: bytes([22 + 40]),
            0x10: maf.to_bytes(2, "big"),
            0x11: bytes([int(60 + 25 * wave)]),
            0x1F: int(t).to_bytes(2, "big"),
            0x2F: bytes([160]),
            0x42: (14100).to_bytes(2, "big"),
        }

    def _respond(self, request):
        mode = request[0]
        if mode == 0x01 and len(request) == 2:
            values = self._live_data()
            pid = request[1]
            if pid % 0x20 == 0:
                bits = 0
                for code in values:
                    if pid < code <= pid + 0x20:
                        bits |= 1 << (32 - (code - pid))
                if max(values) > pid + 0x20:
                    bits |= 1
                return bytes([0x41, pid]) + bits.to_bytes(4, "big") if bits else None
            return bytes([0x41, pid]) + values[pid] if pid in values else None
        if mode in (0x03, 0x07, 0x0A):
            codes = {0x03: self.stored, 0x07: self.pending, 0x0A: []}[mode]
            return bytes([mode + 0x40, len(codes)] + [b for c in codes for b in c])
        if mode == 0x04:
            self.stored, self.pending = [], []
            return b"\x44"
        if request == b"\x09\x02":
            return b"\x49\x02\x01" + VIN
        return None

    def _module_reply(self, address, request):
        uds = {  # DTC (3 bytes) + status
            0x12: bytes.fromhex("480A12 08 480B12 09"),
            0x29: bytes.fromhex("480CBA 09"),
            0x72: b"",
        }
        if address in uds:
            if request[:1] != b"\x19":
                payload = b"\x7f" + request[:1] + b"\x11"
            else:
                payload = b"\x59\x02\xff" + uds[address]
        elif address == 0x60:  # an older module that only speaks KWP2000
            if request[:1] == b"\x18":
                payload = bytes.fromhex("58 01 9312 24")
            else:
                payload = b"\x7f" + request[:1] + b"\x11"
        else:
            return ["NO DATA"]

        def line(data):
            return f"{0x600 + address:03X} F1 " + " ".join(f"{b:02X}" for b in data)

        if len(payload) <= 6:
            return [line(bytes([len(payload)]) + payload)]
        lines = [line(bytes([0x10 | len(payload) >> 8, len(payload) & 0xFF]) + payload[:5])]
        for number, start in enumerate(range(5, len(payload), 6), 1):
            lines.append(line(bytes([0x20 | number & 0x0F]) + payload[start : start + 6]))
        return lines

    def _frames(self, payload):
        def line(data):
            return f"{ECU} " + " ".join(f"{b:02X}" for b in data)

        if len(payload) <= 7:
            return [line(bytes([len(payload)]) + payload)]
        lines = [line(bytes([0x10 | len(payload) >> 8, len(payload) & 0xFF]) + payload[:6])]
        for number, start in enumerate(range(6, len(payload), 7), 1):
            lines.append(line(bytes([0x20 | number & 0x0F]) + payload[start : start + 7]))
        return lines


class SimulatedKLine:
    """A K-line cable plus a few E46 modules, including the cable's echo."""

    def __init__(self):
        self._reply = bytearray()

    def write(self, frame):
        self._reply += frame  # echo
        if frame[0] == 0xB8:  # KWP2000*
            if frame[1] == 0x29:
                self._answer(bytes([0xB8, 0xF1, 0x29, 5]) + bytes.fromhex("58 01 5E20 24"))
            return
        address, command = frame[0], frame[2]
        faults = {
            0x12: bytes.fromhex("02 CA 01 02 CB 03 04"),
            0x80: bytes([0]),
            0xA4: bytes.fromhex("01 0C 22 01"),
        }
        if address in faults and command == 0x04:
            data = faults[address]
            self._answer(bytes([address, len(data) + 4, 0xA0]) + data)

    def _answer(self, frame):
        value = 0
        for byte in frame:
            value ^= byte
        self._reply += frame + bytes([value])

    def read(self, size=1):
        chunk = bytes(self._reply[:size])
        del self._reply[:size]
        return chunk

    def reset_input_buffer(self):
        self._reply.clear()

    def close(self):
        self._reply.clear()
