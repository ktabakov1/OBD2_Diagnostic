# OBD2_Diagnostic

Desktop OBD2 diagnostic tool for ELM327 adapters.

- Read stored, pending and permanent fault codes; clear codes
- Live engine data
- VIN, adapter and protocol details, battery voltage, readiness monitors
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

## Limits

Only standard OBD2 (engine and emissions) data is read. ABS, airbag and other
manufacturer specific modules are not supported.

## Layout

| Path | Contents |
|---|---|
| `obd2diag/adapters/` | Adapter interface and ELM327 driver |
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
