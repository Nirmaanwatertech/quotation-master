"""Presentation-only normalization of engineering unit notation."""
import re

_SUPERSCRIPTS = str.maketrans('0123456789+-', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻')
# Only known unit tokens receive implicit superscripts; equipment IDs stay literal.
_UNIT_POWER = re.compile(
    r'(?<![A-Za-z_])(?P<unit>mm|cm|dm|km|m|ft|in|ltr|litre|liter|L)'
    r'(?P<power>[23])(?![A-Za-z0-9_])'
)
_EXPLICIT_POWER = re.compile(
    r'(?P<base>[^\W\d_]\w*)\^(?P<power>[+-]?\d+)(?![\w^])', re.UNICODE
)


def format_volume_units(value: str) -> str:
    """Format manual unit powers and explicit caret powers without changing quantities.

    Examples: m2 -> m², 25m3/day -> 25m³/day, ltr3 -> ltr³,
    x^2 -> x². Existing Unicode superscripts remain unchanged.
    """
    value = _EXPLICIT_POWER.sub(
        lambda match: match['base'] + match['power'].translate(_SUPERSCRIPTS), value
    )
    return _UNIT_POWER.sub(
        lambda match: match['unit'] + match['power'].translate(_SUPERSCRIPTS), value
    )


# Short forms vendors write, and the full word the quotation uses instead.
# "Equi." in "Make: A1 / Akash / Equi." means Equivalent, not Equipment.
# Technical acronyms and units (MOC, SS, HDPE, NRV, KLD, mm, lph) are not short forms.
_SHORT_FORMS = [
    (r'Equip\.|Eqpt\b\.?|Eqp\.', 'equipment'),
    (r'Equiv?\b\.?|Eqvt?\b\.?', 'equivalent'),
    (r'Approx\b\.?', 'approximately'),
    (r'Qty\b\.?', 'quantity'),
    (r'Std\b\.?', 'standard'),
    (r'Dia\b\.?', 'diameter'),
    (r'Incl\b\.?', 'including'),
    (r'Reqd\b\.?', 'required'),
    (r'Accs?\b\.', 'accessories'),
]
_SHORT_FORM_PATTERN = re.compile(
    r'(?<![\w.@-])(?:' + '|'.join(f'(?P<s{i}>{pattern})' for i, (pattern, _) in enumerate(_SHORT_FORMS)) + r')(?!\.?\w)',
    re.I,
)


def format_short_forms(value: str) -> str:
    """Write vendor short forms in full: "Equip." -> "Equipment", "Equi." -> "Equivalent".

    Quantity is always "Quantity", never "QUANTITY", however it was typed.
    """
    def expand(match):
        source = match.group()
        word = next(full for i, (_, full) in enumerate(_SHORT_FORMS) if match.group(f's{i}'))
        if word == 'quantity':
            return 'Quantity'
        if source.rstrip('.').isupper() and len(source.rstrip('.')) > 1:
            return word.upper()
        return word.capitalize() if source[0].isupper() else word
    value = _SHORT_FORM_PATTERN.sub(expand, str(value))
    return re.sub(r'^(\s*)QUANTITY\b', r'\1Quantity', value, flags=re.M)


def format_quantity_units(value: str) -> str:
    """Quotations always write the quantity unit as "Lot", never "Lots" ("lots of" is prose)."""
    return re.sub(r'\bLots\b(?!\s+of\b)', 'Lot', str(value), flags=re.I)


def format_engineering_units(value: str) -> str:
    """Format recognized engineering units; leave model identifiers and other powers literal."""
    return re.sub(
        r'(?<![\w.])(?P<quantity>\d+(?:\.\d+)?\s*)?(?P<unit>kg/cm|mm|cm|dm|km|m)(?:\^)?(?P<power>[23])(?![A-Za-z0-9_])',
        lambda match: (match['quantity'] or '') + match['unit'] + match['power'].translate(_SUPERSCRIPTS), str(value),
    )
