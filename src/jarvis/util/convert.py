"""Unit conversion for spoken questions such as "convert 5 km to miles" or "100 fahrenheit in celsius"."""
import re

# Unit name -> (dimension, factor to the dimension's base unit). Temperatures are handled separately.
UNITS = {}
for _dimension, _table in {
    "length": {"m": 1, "meter": 1, "metre": 1, "km": 1000, "kilometer": 1000, "kilometre": 1000, "cm": 0.01,
               "mm": 0.001, "mile": 1609.344, "mi": 1609.344, "ft": 0.3048, "foot": 0.3048, "feet": 0.3048,
               "inch": 0.0254, "in": 0.0254, "yard": 0.9144, "yd": 0.9144},
    "mass": {"kg": 1, "kilogram": 1, "g": 0.001, "gram": 0.001, "lb": 0.45359237, "pound": 0.45359237,
             "oz": 0.028349523125, "ounce": 0.028349523125, "stone": 6.35029318},
    "volume": {"l": 1, "liter": 1, "litre": 1, "ml": 0.001, "gallon": 3.785411784, "cup": 0.2365882365,
               "pint": 0.473176473, "tablespoon": 0.01478676478, "teaspoon": 0.00492892159},
    "speed": {"kmh": 1, "kph": 1, "mph": 1.609344, "mps": 3.6, "knot": 1.852},
    "time": {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800},
    "data": {"b": 1, "byte": 1, "kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3, "tb": 1024 ** 4},
}.items():
    for _name, _factor in _table.items():
        UNITS[_name] = (_dimension, _factor)
TEMPERATURES = {"c": "c", "celsius": "c", "centigrade": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}
_NUMBER = r"(-?\d+(?:\.\d+)?)"
_FORWARD = re.compile(rf"(?:convert )?{_NUMBER}\s*°?\s*([a-z/]+)\s+(?:to|in|into)\s+°?([a-z/]+)", re.I)
_BACKWARD = re.compile(rf"how many ([a-z/]+) (?:are |is )?in {_NUMBER}\s*°?\s*([a-z/]+)", re.I)


def _unit(word: str) -> str:
    word = word.lower().replace("/", "").replace("per", "")
    return word[:-1] if word.endswith("s") and word[:-1] in UNITS else word


def _celsius(value: float, unit: str) -> float:
    return {"c": value, "f": (value - 32) * 5 / 9, "k": value - 273.15}[unit]


def convert(text: str) -> str | None:
    """The spoken answer to a conversion request, or None when it is not one."""
    text = text.strip(" ?.")
    if backward := _BACKWARD.fullmatch(text):
        text = f"{backward[2]} {backward[3]} to {backward[1]}"
    match = _FORWARD.fullmatch(text)
    if not match:
        return None
    value, source, target = float(match[1]), _unit(match[2]), _unit(match[3])
    if source in TEMPERATURES and target in TEMPERATURES:
        celsius = _celsius(value, TEMPERATURES[source])
        result = {"c": celsius, "f": celsius * 9 / 5 + 32, "k": celsius + 273.15}[TEMPERATURES[target]]
    elif source in UNITS and target in UNITS and UNITS[source][0] == UNITS[target][0]:
        result = value * UNITS[source][1] / UNITS[target][1]
    else:
        return None
    return f"{match[1]} {match[2]} is {result:.6g} {match[3]}"
