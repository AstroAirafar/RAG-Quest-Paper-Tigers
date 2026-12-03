"""Recognize complete INR literals without splitting grouped or decimal values."""

import re


_NUMBER = r"[+-]?\d(?:[\d,]*\d)?(?:\.\d+)?"
_UNIT = r"(?:\bINR\b|\bRs\b\.?|₹)"
MONEY = re.compile(rf"{_UNIT}\s*(?P<prefix>{_NUMBER})(?![\d,.]\d)|"
                   rf"(?<![\w,.])(?P<suffix>{_NUMBER})\s*{_UNIT}", re.I)
_GROUPED = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}|\d+)")


def paise(value):
    if value is None:
        return None
    literal = str(value).strip()
    if match := MONEY.fullmatch(literal):
        literal = match['prefix'] or match['suffix']
    integer, separator, fraction = (literal[1:] if literal.startswith(('+', '-')) else literal).partition('.')
    if not _GROUPED.fullmatch(integer) or len(integer.replace(',', '')) > 16:
        return None
    if separator and (not re.fullmatch(r'[0-9]+', fraction) or len(fraction.rstrip('0')) > 2):
        return None
    magnitude = int(integer.replace(',', '')) * 100 + int(fraction[:2].ljust(2, '0'))
    return -magnitude if literal.startswith('-') else magnitude


def money_values(text):
    return {amount for match in MONEY.finditer(text)
            if (amount := paise(match['prefix'] or match['suffix'])) is not None}


def cuts_money(text, boundary):
    # The lexer scans the parent text, so a valid short prefix is never treated as a complete amount.
    return any(match.start() < boundary < match.end() for match in MONEY.finditer(text))


def complete_quote(parent, excerpt):
    return bool(excerpt) and any(not cuts_money(parent, match.start()) and not cuts_money(parent, match.end())
                                 for match in re.finditer(re.escape(excerpt), parent))
