"""Diagnostic trouble code decoding."""


def decode(high, low):
    """Turn two bytes into a code such as P0301."""
    letter = "PCBU"[high >> 6]
    return f"{letter}{(high >> 4) & 3}{high & 0x0F:X}{low:02X}"


# A short list of common generic codes; others are shown without a text.
DESCRIPTIONS = {
    "P0100": "Mass air flow circuit",
    "P0101": "Mass air flow range/performance",
    "P0113": "Intake air temperature sensor high input",
    "P0118": "Coolant temperature sensor high input",
    "P0128": "Coolant temperature below thermostat regulating temperature",
    "P0130": "O2 sensor circuit (bank 1, sensor 1)",
    "P0135": "O2 sensor heater circuit (bank 1, sensor 1)",
    "P0141": "O2 sensor heater circuit (bank 1, sensor 2)",
    "P0171": "System too lean (bank 1)",
    "P0172": "System too rich (bank 1)",
    "P0174": "System too lean (bank 2)",
    "P0175": "System too rich (bank 2)",
    "P0300": "Random or multiple cylinder misfire",
    "P0301": "Cylinder 1 misfire",
    "P0302": "Cylinder 2 misfire",
    "P0303": "Cylinder 3 misfire",
    "P0304": "Cylinder 4 misfire",
    "P0325": "Knock sensor 1 circuit",
    "P0335": "Crankshaft position sensor circuit",
    "P0340": "Camshaft position sensor circuit",
    "P0401": "EGR flow insufficient",
    "P0420": "Catalyst efficiency below threshold (bank 1)",
    "P0430": "Catalyst efficiency below threshold (bank 2)",
    "P0440": "Evaporative emission system",
    "P0442": "Evaporative emission system small leak",
    "P0455": "Evaporative emission system large leak",
    "P0500": "Vehicle speed sensor",
    "P0505": "Idle control system",
    "P0562": "System voltage low",
    "P0563": "System voltage high",
    "P0700": "Transmission control system fault",
    "U0100": "Lost communication with engine control module",
    "U0101": "Lost communication with transmission control module",
}
