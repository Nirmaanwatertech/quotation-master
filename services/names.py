"""How names are written: the first letter of every word a capital, however they were typed.

The same rule as the rest of the Nirmaan software (packages/shared/format/nirmaan-names.ts there).
"""
import re

_TITLES = {'mr', 'mrs', 'ms', 'dr', 'jr', 'sr', 'smt', 'shri', 'pvt', 'ltd', 'st'}
_SHORT_FORMS = set((
    'AMC RO STP ETP WTP CETP UF NF DM MB MBR MBBR SBR ZLD MEE ATFD CIP HVAC UV PLC KLD MLD LPH LPD TPH TPD TDS MIDC GIDC SIDC RIICO SEZ EPC LLP '
    'LLC USA UK UAE II III IV VI VII VIII IX XI XII ABB ACG BASF IOCL ONGC BHEL SAIL NTPC HPCL BPCL ITC LIC IIT AIIMS ISRO DRDO IPCA JSW MRF TCS UPL USV'
).split())
# Short everyday words, never a short form: "GOA" is Goa
_EVERYDAY = set('goa diu new old the and for of to in on at by is all one two six ten oil gas air bus car van box bag set kit cap key tap lab day pin sea bay east west'.split())
# Units after a number stay as typed: "90 mm", "25 m³/hr"
_UNITS = set('mm cm m km kg g gm mg l ltr ltrs litre litres ml hr hrs day nos pcs inch ft kw hp bar psi micron microns ppm ppb v w amp x'.split())
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]*)*")


def _init_cap(word):
    word = word.lower()
    if len(word) > 2 and word[1] in "'’":  # D'Souza
        return word[0].upper() + word[1] + word[2].upper() + word[3:]
    return word[:1].upper() + word[1:]


def _vowelless(word):
    return not re.search('[aeiouy]', word, re.I)


def _lines(value, change):
    return '\n'.join(_WORD.sub(lambda m: change(m.group(), m.string[:m.start()]), ' '.join(line.split())) for line in str(value or '').strip().splitlines())


def person_name(value):
    """"HARSH mohite" is "Harsh Mohite"; "RK Sharma" keeps its initials."""
    def change(word, before):
        if word.lower() in _TITLES:
            return _init_cap(word)
        if word.isupper() and len(word) <= 3 and _vowelless(word):
            return word
        if word.isupper() or word.islower() or (word[0].islower() and word[1:].isupper()):
            return _init_cap(word)
        return word[0].upper() + word[1:]
    return _lines(value, change)


def company_name(value):
    """MARICO LIMITED is "Marico Limited"; short forms (RO, MIDC, NGPL, "ACG Pharma") stay in capitals."""
    text = str(value or '').strip()
    shouted = len(text.split()) > 1 and text == text.upper()

    def change(word, before):
        if word.lower() in _TITLES:
            return _init_cap(word)
        if any(c.isnumeric() for c in word) or (word.lower() in _UNITS and re.search(r'[\d²³]\S*\s*$', before)):
            return word
        if word.upper() in _SHORT_FORMS and (word.isupper() or word.lower() != 'sail'):
            return word.upper()
        if word.lower() == 'ph':
            return 'pH'
        if len(word) > 1 and word.isupper():
            return word if _vowelless(word) or (not shouted and len(word) <= 3 and word.lower() not in _EVERYDAY) else _init_cap(word)
        return word[0].upper() + word[1:]
    return _lines(text, change)


def description(value):
    """A line of the price table: rewritten only when typed all in capitals or all in small letters."""
    text = str(value or '')
    if text.isupper() or text.islower():
        return company_name(text)
    return text


def tidy_state(state, key, change):
    """Rewrites what was typed in a box before the box is drawn again, so the person sees the tidy name."""
    if key in state and change(state[key]) != state[key]:
        state[key] = change(state[key])
