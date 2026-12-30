import unittest

from obd2diag import bmw, e46
from obd2diag.adapters.base import AdapterError
from obd2diag.adapters.elm327 import ELM327
from obd2diag.dtc import decode
from obd2diag.kline import KLine
from obd2diag.scanner import PENDING, Scanner
from obd2diag.simulator import SimulatedELM327, SimulatedKLine


class Scripted(SimulatedELM327):
    """Replies with fixed lines for chosen commands."""

    def __init__(self, replies):
        super().__init__()
        self.replies = replies

    def _handle(self, command):
        return self.replies.get(command) or super()._handle(command)


def connect(transport=None):
    adapter = ELM327(transport or SimulatedELM327(), timeout=0.2)
    adapter.connect()
    return Scanner(adapter)


class CanTests(unittest.TestCase):
    def setUp(self):
        self.scanner = connect()

    def test_codes(self):
        self.assertEqual([c for _, c, _ in self.scanner.read_codes()], ["P0301", "P0420", "P0171"])
        self.assertEqual([c for _, c, _ in self.scanner.read_codes(PENDING)], ["P0128"])

    def test_clear(self):
        self.scanner.clear_codes()
        self.assertEqual(self.scanner.read_codes(), [])
        self.assertFalse(self.scanner.readiness()["mil"])

    def test_multi_frame_vin(self):
        self.assertEqual(self.scanner.vin(), "SIMULATEDVIN00001")

    def test_live_data(self):
        self.assertIn(0x0C, self.scanner.supported_pids())
        self.assertIn(0x42, self.scanner.supported_pids())
        self.assertEqual(self.scanner.read_pid(0x05), 90)
        self.assertAlmostEqual(self.scanner.read_pid(0x42), 14.1)
        self.assertIsNone(self.scanner.read_pid(0x5C))

    def test_readiness(self):
        monitors = self.scanner.readiness()["monitors"]
        self.assertTrue(monitors["Misfire"])
        self.assertFalse(monitors["O2 sensor"])

    def test_refused_clear(self):
        scanner = connect(Scripted({"04": ["7E8 03 7F 04 22"]}))
        with self.assertRaises(AdapterError):
            scanner.clear_codes()

    def test_bus_error(self):
        scanner = connect(Scripted({"03": ["CAN ERROR"]}))
        with self.assertRaises(AdapterError):
            scanner.read_codes()

    def test_ignition_off(self):
        with self.assertRaises(AdapterError):
            connect(Scripted({"0100": ["SEARCHING...", "UNABLE TO CONNECT"]}))


class BmwTests(unittest.TestCase):
    def setUp(self):
        self.scanner = connect()
        self.adapter = self.scanner.adapter
        self.adapter.start_module_access()

    def test_uds_faults(self):
        self.assertEqual(
            bmw.read_faults(self.adapter, 0x12),
            [("480A12", "stored"), ("480B12", "present now, stored")],
        )
        self.assertEqual(bmw.read_faults(self.adapter, 0x72), [])

    def test_kwp_module(self):
        self.assertEqual(bmw.read_faults(self.adapter, 0x60), [("9312", "status 0x24")])

    def test_absent_module(self):
        self.assertIsNone(bmw.read_faults(self.adapter, 0x01))

    def test_obd_works_afterwards(self):
        bmw.read_faults(self.adapter, 0x29)
        self.adapter.end_module_access()
        self.assertEqual(self.scanner.vin(), "SIMULATEDVIN00001")

    def test_needs_fast_can(self):
        scanner = connect(Scripted({"ATDPN": ["A3"], "0100": ["48 6B 10 41 00 BE 1F A8 13 00"]}))
        with self.assertRaises(AdapterError):
            scanner.adapter.start_module_access()


class LegacyTests(unittest.TestCase):
    """ISO 9141-2 style replies: 3 header bytes, data, checksum."""

    def setUp(self):
        self.scanner = connect(Scripted({
            "ATDPN": ["A3"],
            "0100": ["48 6B 10 41 00 BE 1F A8 13 00"],
            "03": ["48 6B 10 43 03 01 04 20 00 00 00"],
            "0902": [
                "48 6B 10 49 02 02 47 31 4A 43 00",
                "48 6B 10 49 02 01 00 00 00 31 00",
                "48 6B 10 49 02 03 35 34 34 34 00",
                "48 6B 10 49 02 04 52 37 32 35 00",
                "48 6B 10 49 02 05 32 33 36 37 00",
            ],
        }))

    def test_codes(self):
        self.assertEqual([c for _, c, _ in self.scanner.read_codes()], ["P0301", "P0420"])

    def test_vin(self):
        self.assertEqual(self.scanner.vin(), "1G1JC5444R7252367")


class E46Tests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.link = KLine(
            SimulatedKLine(), timeout=0.01, gap=0,
            log=lambda direction, text: self.sent.append(text) if direction == ">" else None,
        )

    def test_ds2_faults(self):
        self.assertEqual(
            e46.read_faults(self.link, 0x12),
            [("CA", "record CA 01 02"), ("CB", "record CB 03 04")],
        )
        self.assertEqual(e46.read_faults(self.link, 0x80), [])
        self.assertEqual(self.sent[0], "12 04 04 12")  # address, length, command, XOR

    def test_kwp_dsc(self):
        self.assertEqual(e46.read_faults(self.link, 0x29), [("5E20", "status 0x24")])
        self.assertEqual(self.sent[-1], "B8 29 F1 04 18 02 FF FF 7E")

    def test_absent_module(self):
        self.assertIsNone(e46.read_faults(self.link, 0x44))

    def test_no_echo(self):
        class Dead(SimulatedKLine):
            def write(self, frame):
                pass

        link = KLine(Dead(), timeout=0.01, gap=0)
        with self.assertRaisesRegex(AdapterError, "No echo"):
            e46.read_faults(link, 0x12)

    def test_bad_checksum(self):
        class Noisy(SimulatedKLine):
            def _answer(self, frame):
                self._reply += frame + b"\x00"

        with self.assertRaisesRegex(AdapterError, "Broken"):
            e46.read_faults(KLine(Noisy(), timeout=0.01, gap=0), 0xA4)


class DtcTests(unittest.TestCase):
    def test_letters(self):
        self.assertEqual(decode(0x41, 0x23), "C0123")
        self.assertEqual(decode(0xC1, 0x00), "U0100")
        self.assertEqual(decode(0x9A, 0xBC), "B1ABC")


if __name__ == "__main__":
    unittest.main()
