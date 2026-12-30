# OBD2_Diagnostic

Desktop OBD2 diagnostic tool for ELM327 adapters, with BMW module fault reading.

- Read stored, pending and permanent fault codes; clear codes
- Live engine data
- VIN, adapter and protocol details, battery voltage, readiness monitors
- BMW module fault codes (ABS/DSC, airbags, transmission, body and more)
- Built-in simulator, so it runs without a car or adapter

## Run (Windows)

Install Python 3.9 or newer, then:

```
pip install -r requirements.txt
python -m obd2diag
```

## Connect the ELM327

1. Plug the adapter into the car's OBD2 port and turn the ignition on.
2. Pair it in Windows Bluetooth settings (PIN is usually `1234` or `0000`).
3. Find its **outgoing** COM port under *More Bluetooth options* > *COM Ports*.
4. Pick that port in the app and press **Connect**.

Without hardware, pick **Simulator** and press **Connect**.

## BMW D-CAN

The **BMW D-CAN** tab reads fault codes over D-CAN (E and F series, about 2007
on). **Scan main modules** tries common addresses; **Full scan** tries 0x00-0x7F
and takes a few minutes. Turn the ignition on with the engine off. Double-click
a code to search for it online.

It only reads. It does not clear module codes, and it shows no module live data.
Older K-line cars (such as E46 and E39) are not supported for modules. The
adapter must support `ATCEA`, which some ELM327 clones lack. This has been
tested against the simulator only.

## BMW E46 (K-line)

The **E46 K-line** tab reads module fault codes through a **K+DCAN USB cable**,
not the ELM327.

1. Install the cable's driver (usually FTDI) and note its COM port.
2. Plug it into the car and turn the ignition on, engine off. If the cable has a
   switch, set it to K-line; otherwise it needs OBD pins 7 and 8 joined. Some
   cars need the round 20-pin connector under the bonnet to reach every module.
3. Open the tab, choose the port and press **Scan main modules**.

It only reads. DS2 fault records differ between modules, so the code shown is
the first byte of each record and the whole record is listed beside it. This has
been tested against the simulator only.

The BMW D-CAN tab is for BMWs built from about March 2007.

## Limits

Apart from BMW fault codes, only standard OBD2 (engine and emissions) data is
read.

## Layout

| Path | Contents |
|---|---|
| `obd2diag/adapters/` | Adapter interface and ELM327 driver |
| `obd2diag/bmw.py` | BMW module addresses and fault reading |
| `obd2diag/kline.py`, `obd2diag/e46.py` | K-line messages and E46 fault reading |
| `obd2diag/scanner.py` | OBD2 services, independent of the adapter |
| `obd2diag/simulator.py` | Fake ELM327 and car |
| `obd2diag/gui.py` | Desktop interface |

A Delphi/Autocom adapter can be added by implementing `Adapter` in
`obd2diag/adapters/base.py`. Manufacturer specific functions will need more
than that interface's OBD2 requests.

## Tests

```
python -m unittest
```
