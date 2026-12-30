"""Read fault memory from BMW E46 modules over the K-line. Read only."""

from .adapters.base import AdapterError, NoData

# Names are a guide; equipment differs between cars. A full scan finds modules
# whatever their names.
MODULES = {
    0x00: "Body electronics (GM)",
    0x12: "Engine (DME/DDE)",
    0x29: "ABS / stability (DSC MK60)",
    0x32: "Transmission (EGS)",
    0x44: "Immobiliser (EWS)",
    0x56: "ABS / stability (older DSC/ASC)",
    0x5B: "Climate control",
    0x60: "Parking sensors (PDC)",
    0x80: "Instrument cluster",
    0xA4: "Airbags (MRS)",
    0xD0: "Lights (LCM)",
}

ALL_ADDRESSES = [a for a in range(0x100) if a != 0xF1]

KWP_MODULES = {0x12, 0x29}  # these may speak KWP2000* instead of DS2

OK, BUSY = 0xA0, 0xA1
IDENTIFY, READ_FAULTS = 0x00, 0x04


def read_faults(link, address):
    """Return [(code, detail)] for one module, or None if nothing answers."""
    try:
        status, data = link.ds2(address, [READ_FAULTS])
        if status == BUSY:
            status, data = link.ds2(address, [READ_FAULTS])
        if status != OK:
            status, data = link.ds2(address, [READ_FAULTS, 0x01])
    except NoData:
        return _read_kwp(link, address) if address in KWP_MODULES else None
    if status != OK:
        raise AdapterError(f"The module refused (status 0x{status:02X})")
    return _records(data)


def _records(data):
    """DS2 replies start with a fault count; record size differs per module."""
    if not data or data[0] == 0:
        return []
    count, body = data[0], data[1:]
    if not body or len(body) % count:
        return [("?", "raw " + data.hex(" ").upper())]
    size = len(body) // count
    return [
        (f"{body[i]:02X}", "record " + body[i : i + size].hex(" ").upper())
        for i in range(0, len(body), size)
    ]


def _read_kwp(link, address):
    try:
        reply = link.kwp(address, [0x18, 0x02, 0xFF, 0xFF])
    except NoData:
        return None
    if reply[:1] != b"\x58" or len(reply) < 2:
        raise AdapterError(f"Unsupported reply: {reply.hex(' ').upper()}")
    data = reply[2 : 2 + 3 * reply[1]]
    return [
        (data[i : i + 2].hex().upper(), f"status 0x{data[i + 2]:02X}")
        for i in range(0, len(data) - 2, 3)
    ]
