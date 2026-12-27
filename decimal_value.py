"""D is a signed integer in millionths. No binary floating-point conversions."""

import re
from dataclasses import dataclass

SCALE = 1_000_000


def trunc(x, y):
    q = abs(x) // abs(y)
    return -q if (x < 0) != (y < 0) else q


@dataclass(frozen=True, order=True)
class Fixed:
    units: int

    @classmethod
    def parse(cls, text):
        if not isinstance(text, str) or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)\.[0-9]{1,6}", text):
            raise ValueError(f"invalid decimal: {text!r}")
        whole, frac = text.lstrip("-").split(".")
        n = int(whole) * SCALE + int(frac.ljust(6, "0"))
        return cls(-n if text.startswith("-") else n)

    def __str__(self):
        whole, frac = divmod(abs(self.units), SCALE)
        digits = f"{frac:06}".rstrip("0") or "0"
        return f"{'-' if self.units < 0 else ''}{whole}.{digits}"

    def __add__(self, other):
        return Fixed(self.units + other.units)

    def __sub__(self, other):
        return Fixed(self.units - other.units)

    def __neg__(self):
        return Fixed(-self.units)

    def __mul__(self, other):
        return Fixed(trunc(self.units * other.units, SCALE))
