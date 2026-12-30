"""Driver for ELM327 compatible adapters (including clones)."""

import time

from .base import Adapter, AdapterError, NoData

PROMPT = b">"

ERRORS = (
    "UNABLE TO CONNECT",
    "CAN ERROR",
    "BUS ERROR",
    "BUS BUSY",
    "BUS INIT: ...ERROR",
    "BUS INIT: ERROR",
    "FB ERROR",
    "DATA ERROR",
    "BUFFER FULL",
    "LV RESET",
    "STOPPED",
    "ERROR",
)


class ELM327(Adapter):
    def __init__(self, transport, timeout=5.0, log=None):
        """transport needs write(bytes), read(n) and close(), like pyserial."""
        self.transport = transport
        self.timeout = timeout
        self.log = log or (lambda direction, text: None)
        self.version = ""
        self.protocol = ""
        self.protocol_name = ""
        self._module = None

    # -- low level ---------------------------------------------------------

    def command(self, text, timeout=None):
        """Send one command and return the reply lines up to the prompt."""
        reset = getattr(self.transport, "reset_input_buffer", None)
        if reset:
            reset()
        self.log(">", text)
        try:
            self.transport.write(text.encode("ascii") + b"\r")
            raw = self._read_reply(timeout or self.timeout)
        except OSError as exc:
            raise AdapterError(f"Connection to adapter lost: {exc}") from exc
        lines = [
            line.strip()
            for line in raw.decode("ascii", "replace").replace("\n", "\r").split("\r")
        ]
        lines = [line for line in lines if line and line != text]
        for line in lines:
            self.log("<", line)
        return lines

    def _read_reply(self, timeout):
        buffer = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            chunk = self.transport.read(1)
            if chunk == PROMPT:
                return bytes(buffer)
            if chunk and chunk != b"\x00":
                buffer += chunk
        raise AdapterError("Adapter did not answer in time")

    def _expect_ok(self, text):
        reply = self.command(text)
        if "OK" not in reply:
            raise AdapterError(f"Adapter rejected {text}: {' '.join(reply) or 'no reply'}")

    # -- Adapter interface -------------------------------------------------

    def connect(self):
        reply = self.command("ATZ", timeout=10)
        self.version = next((l for l in reply if "ELM" in l.upper()), "")
        if not self.version:
            raise AdapterError("This does not look like an ELM327 adapter")
        self._expect_ok("ATE0")
        self.command("ATL0")
        self.command("ATS1")
        self._expect_ok("ATH1")  # headers tell ECUs apart
        self._expect_ok("ATSP0")  # automatic protocol detection
        # The first request triggers the protocol search, which can be slow.
        try:
            self._send(b"\x01\x00", timeout=15)
        except NoData as exc:
            raise AdapterError("No answer from the car. Is the ignition on?") from exc
        number = "".join(self.command("ATDPN")).lstrip("A")
        self.protocol = number[:1]
        self.is_can = self.protocol in ("6", "7", "8", "9")
        self.protocol_name = " ".join(self.command("ATDP"))
        # Parse the first reply again now that the protocol is known.
        self.request(b"\x01\x00")

    def close(self):
        self.transport.close()

    def info(self):
        try:
            voltage = " ".join(self.command("ATRV"))
        except AdapterError:
            voltage = "unknown"
        return {
            "Adapter": self.version,
            "Protocol": self.protocol_name,
            "Battery voltage": voltage,
        }

    def _send(self, data, timeout=None):
        lines = self.command(data.hex().upper(), timeout=timeout)
        frames = []
        for line in lines:
            upper = line.upper()
            if upper.startswith("SEARCHING") or upper.startswith("BUS INIT: OK"):
                continue
            if upper == "NO DATA":
                raise NoData("No data")
            if upper == "?":
                raise AdapterError("Adapter did not understand the request")
            if any(error in upper for error in ERRORS):
                raise AdapterError(upper)
            frames.append(upper)
        if not frames:
            raise NoData("No data")
        return frames

    def request(self, data):
        frames = self._send(data)
        parse = self._parse_can if self.is_can else self._parse_legacy
        result = parse(frames)
        if not result:
            raise NoData("No data")
        return result

    # -- module access (BMW D-CAN, extended addressing) ----------------------

    def start_module_access(self):
        if self.protocol != "6":
            raise AdapterError(
                "Module access needs a car on 500 kbaud CAN (BMW D-CAN, about 2007 on)"
            )
        for setup in ("ATSH6F1", "ATFCSH6F1", "ATAL", "ATAT0", "ATSTFF"):
            self._expect_ok(setup)
        self._module = None

    def module_request(self, address, data):
        if address != self._module:
            self._module = None
            target = f"{address:02X}"
            for setup in (
                f"ATCEA{target}",  # extended address byte
                f"ATCRA{0x600 + address:03X}",  # listen to this module only
                f"ATFCSD{target}3000 00".replace(" ", ""),
                "ATFCSM1",
            ):
                self._expect_ok(setup)
            self._module = address
        frames = []
        for line in self._send(data, timeout=10):
            tokens = line.split()
            if len(tokens) > 2 and tokens[1] == "F1":  # addressed to the tester
                frames.append(" ".join([tokens[0], *tokens[2:]]))
        messages = [m for replies in self._parse_can(frames).values() for m in replies]
        if not messages:
            raise NoData("No data")
        return messages

    def end_module_access(self):
        self._module = None
        self.command("ATD")  # restore every default, then our settings
        for setup in ("ATE0", "ATL0", "ATS1", "ATH1", f"ATSP{self.protocol}"):
            self.command(setup)

    # -- frame parsing -----------------------------------------------------

    def _parse_can(self, frames):
        result, pending = {}, {}
        extended = self.protocol in ("7", "9")
        for line in frames:
            tokens = line.split()
            try:
                if extended:
                    ecu = "".join(tokens[:4])
                    body = bytes.fromhex("".join(tokens[4:]))
                else:
                    ecu = tokens[0]
                    body = bytes.fromhex("".join(tokens[1:]))
            except (ValueError, IndexError):
                continue
            if not body:
                continue
            kind = body[0] >> 4
            if kind == 0:  # single frame
                result.setdefault(ecu, []).append(body[1 : 1 + (body[0] & 0x0F)])
            elif kind == 1 and len(body) > 1:  # first frame
                length = ((body[0] & 0x0F) << 8) | body[1]
                pending[ecu] = [length, bytearray(body[2:]), 1]
            elif kind == 2 and ecu in pending:  # consecutive frame
                length, buffer, expected = pending[ecu]
                if body[0] & 0x0F != expected:
                    raise AdapterError("Lost part of a multi-frame reply")
                buffer += body[1:]
                pending[ecu][2] = (expected + 1) & 0x0F
                if len(buffer) >= length:
                    result.setdefault(ecu, []).append(bytes(buffer[:length]))
                    del pending[ecu]
        if pending:
            raise AdapterError("Incomplete multi-frame reply")
        return result

    def _parse_legacy(self, frames):
        """J1850, ISO 9141-2 and KWP2000: 3 header bytes, data, checksum."""
        result = {}
        for line in frames:
            try:
                raw = bytes.fromhex(line.replace(" ", ""))
            except ValueError:
                continue
            if len(raw) > 4:
                result.setdefault(f"{raw[2]:02X}", []).append(raw[3:-1])
        return result


def open_serial(port, baudrate=38400):
    """Open a serial (USB or Bluetooth COM) port for the driver."""
    try:
        import serial
    except ImportError as exc:
        raise AdapterError("pyserial is missing: pip install pyserial") from exc
    try:
        return serial.Serial(port, baudrate, timeout=0.1, write_timeout=2)
    except (serial.SerialException, ValueError) as exc:
        raise AdapterError(f"Cannot open {port}: {exc}") from exc


def list_ports():
    try:
        from serial.tools import list_ports as ports
    except ImportError:
        return []
    return [(p.device, p.description) for p in sorted(ports.comports())]
