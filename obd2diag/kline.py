"""K-line access to BMW modules through a K+DCAN (or other K-line) USB cable.

Two message formats, both 9600 baud, 8 data bits, even parity, XOR checksum:

DS2       address, total length, data..., checksum
KWP2000*  B8, target, source, data length, data..., checksum

Everything written to the K-line is echoed back, so the echo is removed first.
"""

import time

from .adapters.base import AdapterError, NoData

TESTER = 0xF1


def checksum(data):
    value = 0
    for byte in data:
        value ^= byte
    return value


class KLine:
    def __init__(self, transport, timeout=0.5, gap=0.05, log=None):
        """transport needs write(bytes), read(n) and close(), like pyserial."""
        self.transport = transport
        self.timeout = timeout  # wait for a module to start answering
        self.gap = gap  # pause before each request
        self.log = log or (lambda direction, text: None)

    def close(self):
        self.transport.close()

    def _read(self, count, timeout):
        data = bytearray()
        deadline = time.monotonic() + timeout
        while len(data) < count:
            chunk = self.transport.read(count - len(data))
            if chunk:
                data += chunk
                deadline = time.monotonic() + timeout
            elif time.monotonic() > deadline:
                break
        return bytes(data)

    def _send(self, frame):
        frame += bytes([checksum(frame)])
        time.sleep(self.gap)
        reset = getattr(self.transport, "reset_input_buffer", None)
        if reset:
            reset()
        self.log(">", frame.hex(" ").upper())
        try:
            self.transport.write(frame)
            echo = self._read(len(frame), 1.0)
        except OSError as exc:
            raise AdapterError(f"Connection to the cable lost: {exc}") from exc
        if echo != frame:
            raise AdapterError(
                "No echo from the cable. Check it is plugged into the car, the ignition "
                "is on and the switch (if any) is set to K-line."
            )

    def _receive(self, header_size, total_size):
        """Read one reply; total_size works out its length from the header."""
        try:
            header = self._read(header_size, self.timeout)
            if not header:
                raise NoData("No answer")
            if len(header) < header_size or total_size(header) <= header_size:
                raise AdapterError("Broken reply from module")
            frame = header + self._read(total_size(header) - header_size, self.timeout)
        except OSError as exc:
            raise AdapterError(f"Connection to the cable lost: {exc}") from exc
        self.log("<", frame.hex(" ").upper())
        if len(frame) != total_size(header) or checksum(frame):
            raise AdapterError("Broken reply from module")
        return frame

    def ds2(self, address, data):
        """Send a DS2 request and return (status, data)."""
        self._send(bytes([address, len(data) + 3, *data]))
        frame = self._receive(2, lambda h: h[1])
        if frame[0] != address or len(frame) < 4:
            raise AdapterError("Reply from an unexpected module")
        return frame[2], frame[3:-1]

    def kwp(self, address, data):
        """Send a KWP2000* request and return the reply payload."""
        self._send(bytes([0xB8, address, TESTER, len(data), *data]))
        for _ in range(20):
            frame = self._receive(4, lambda h: h[3] + 5)
            if frame[0] != 0xB8 or frame[1] != TESTER or frame[2] != address:
                raise AdapterError("Reply from an unexpected module")
            payload = frame[4:-1]
            if not (payload[:1] == b"\x7f" and payload[2:3] == b"\x78"):
                return payload
        raise AdapterError("The module did not finish its reply")


def open_kline(port):
    """Open a cable's COM port with the K-line settings."""
    try:
        import serial
    except ImportError as exc:
        raise AdapterError("pyserial is missing: pip install pyserial") from exc
    try:
        link = serial.Serial(baudrate=9600, parity=serial.PARITY_EVEN, timeout=0.02, write_timeout=2)
        link.port = port
        link.dtr = False  # set before opening so the lines never pulse
        link.rts = False
        link.open()
    except (serial.SerialException, ValueError) as exc:
        raise AdapterError(f"Cannot open {port}: {exc}") from exc
    return link
