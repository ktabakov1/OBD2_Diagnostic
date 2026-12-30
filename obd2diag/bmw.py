"""Read fault memory from BMW modules over D-CAN (E and F series). Read only.

The tester sends on CAN ID 0x6F1 with the module address as the first data
byte; a module answers on 0x600 + its address.
"""

from .adapters.base import AdapterError, NoData

# Names are a guide and differ between chassis. A full scan finds modules
# whatever their names.
MODULES = {
    0x00: "Junction box electronics",
    0x01: "Airbags (ACSM/MRS)",
    0x10: "Central gateway",
    0x12: "Engine (DME/DDE)",
    0x17: "Fuel pump control",
    0x18: "Transmission (EGS)",
    0x19: "Transfer case",
    0x21: "Cruise control radar",
    0x29: "ABS / stability (DSC)",
    0x30: "Electric power steering",
    0x40: "Car access system (CAS)",
    0x56: "Roof functions (FZD)",
    0x60: "Instrument cluster",
    0x63: "Head unit",
    0x64: "Parking sensors (PDC)",
    0x72: "Footwell / body (FRM)",
    0x78: "Climate control",
}

ALL_ADDRESSES = [a for a in range(0x80)]

UDS_READ = b"\x19\x02\x0c"  # DTCs by status: pending or confirmed
KWP_READ = b"\x18\x02\xff\xff"  # all DTCs, E series modules


def _final(messages):
    """The last reply that is not 'response pending'."""
    replies = [m for m in messages if not (m[:1] == b"\x7f" and m[2:3] == b"\x78")]
    if not replies:
        raise AdapterError("The module did not finish its reply")
    return replies[-1]


def read_faults(adapter, address):
    """Return [(code, status)] for one module, or None if nothing answers.

    Asks the E series way (KWP2000) first, then the F series way (UDS).
    """
    try:
        reply = _final(adapter.module_request(address, KWP_READ))
    except NoData:
        return None
    if reply[:1] == b"\x58" and len(reply) >= 2:
        data = reply[2 : 2 + 3 * reply[1]]
        return [
            (data[i : i + 2].hex().upper(), f"status 0x{data[i + 2]:02X}")
            for i in range(0, len(data) - 2, 3)
        ]
    try:
        reply = _final(adapter.module_request(address, UDS_READ))
    except NoData as exc:
        raise AdapterError("The module stopped answering") from exc
    if reply[:2] != b"\x59\x02":
        raise AdapterError(f"Unsupported reply: {reply.hex(' ').upper()}")
    return [
        (reply[i : i + 3].hex().upper(), _uds_status(reply[i + 3]))
        for i in range(3, len(reply) - 3, 4)
    ]


def _uds_status(status):
    words = []
    if status & 0x01:
        words.append("present now")
    if status & 0x08:
        words.append("stored")
    elif status & 0x04:
        words.append("pending")
    return ", ".join(words) or f"status 0x{status:02X}"
