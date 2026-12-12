"""Scalar and canonical record contracts shared across the relay."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from hashlib import sha256
import json
import re

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def name(value, field):
    if not isinstance(value, str) or _NAME.fullmatch(value) is None:
        raise ValueError(f"{field} must be a short identifier")
    return value


def integer(value, field, lower=0, upper=1_000_000):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{field} must be an integer between {lower} and {upper}")
    return value


def scalar(value, field="value"):
    if type(value) not in (int, float, str, Decimal):
        raise ValueError(f"{field} must be numeric")
    try:
        d = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not d.is_finite() or abs(d.adjusted()) > 250 or len(d.as_tuple().digits) > 200:
        raise ValueError(f"{field} is outside the finite decimal input range")
    return Fraction(d)


def as_decimal(value):
    """Render finite inputs exactly. Use rational form for non-terminating outputs."""
    numerator, denominator = value.numerator, value.denominator
    scale = 0
    twos = fives = denominator
    while twos % 2 == 0:
        twos //= 2
        scale += 1
    five_scale = 0
    while fives % 5 == 0:
        fives //= 5
        five_scale += 1
    if twos // (denominator // fives) != 1:
        return f"{numerator}/{denominator}"
    scale = max(scale, five_scale)
    if not scale:
        return str(numerator)
    sign = "-" if numerator < 0 else ""
    digits = str(abs(numerator) * 10**scale // denominator).zfill(scale + 1)
    return f"{sign}{digits[:-scale]}.{digits[-scale:]}"


def fraction(value):
    return Fraction(value)


def object_fields(value, required, field, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    missing = set(required).difference(value)
    extra = set(value).difference(required, optional)
    if missing or extra:
        raise ValueError(f"{field} fields: missing {sorted(missing)}, unexpected {sorted(extra)}")
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return sha256(canonical(value).encode()).hexdigest()
