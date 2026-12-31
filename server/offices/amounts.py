"""Reads amounts and numbers the way people in the office write them.

1,00,000 and 1,00,000/- and ₹ 1,00,000 and Rs. 1,00,000.50 and 1 00 000 are all read.
Anything that could mean two things, like 1,5 or 1.00.000, is refused and never guessed.
The page of the building rates uses the same PATTERN, so it must be valid in JavaScript too.
"""

import re
from decimal import Decimal

_SPACE = "[ \\u00a0\\u202f]"


def _grouped(comma):
    """Indian groups (12,34,567) or groups of three (1,234,567)."""
    return (
        f"[0-9]{{1,2}}(?:{comma}[0-9]{{2}})*{comma}[0-9]{{3}}"
        f"|[0-9]{{1,3}}(?:{comma}[0-9]{{3}})+"
    )


# 1: minus, which every field then refuses with its own limit. 2: whole part. 3: decimals.
PATTERN = (
    f"^{_SPACE}*(?:(?:₹|rs\\.?|inr){_SPACE}*)?([-−]?)"
    f"([0-9]+|{_grouped(',')}|{_grouped(_SPACE)})(\\.[0-9]*)?"
    f"(?:{_SPACE}*/{_SPACE}*-)?{_SPACE}*$"
)
_READ = re.compile(PATTERN, re.IGNORECASE)
NOT_READ = "This cannot be read as a number. Write it like 100000, 1,00,000 or 2500.50."


def read(text):
    """The number, or None when it is not clear what is meant."""
    text = str(text).strip()
    if re.fullmatch(r"-?\.[0-9]+", text) and len(text) <= 60:  # .5, as in the sheet
        return Decimal(text)
    found = _READ.match(text) if len(text) <= 60 else None
    if not found:
        return None
    minus, whole, decimals = found.groups()
    digits = re.sub("[^0-9]", "", whole) + (decimals or "")
    return Decimal(("-" if minus else "") + digits)
