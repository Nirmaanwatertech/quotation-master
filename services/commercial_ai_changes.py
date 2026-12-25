"""Validate field-specific wording corrections before offering them in the editor."""
from collections import Counter
import re

from ai.language_review import _PROTECTED
from services.quotation_polish import preservation_error


def validate_language_edits(fields, edits):
    """Only accept exact, unambiguous replacements for supplied text fields."""
    if not isinstance(edits, list):
        return []
    counts = Counter(edit.get('field') for edit in edits
                     if isinstance(edit, dict) and isinstance(edit.get('field'), str))
    accepted = []
    for edit in edits:
        if not isinstance(edit, dict):
            continue
        key = edit.get('field')
        if not isinstance(key, str) or key not in fields or counts[key] != 1:
            continue
        original, corrected = edit.get('original'), edit.get('corrected')
        if not isinstance(original, str) or not isinstance(corrected, str):
            continue
        if not original.strip() or not corrected.strip() or original == corrected:
            continue
        if original != fields[key]['text'] or preservation_error(original, corrected):
            continue
        # Keep literal values in order, including punctuation in identifiers and amounts.
        protected = lambda value: [match.group() for match in _PROTECTED.finditer(value)]
        if protected(original) != protected(corrected):
            continue
        # Quantities may be written as words, and time periods carry contractual meaning.
        quantities = (r'\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|'
                      r'thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|'
                      r'thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakh|'
                      r'crore|million|billion|dozen|seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b')
        literals = lambda value: [match.casefold() for match in re.findall(quantities, value, re.I)]
        if literals(original) != literals(corrected):
            continue
        # Even small changes to these words can reverse a commercial obligation.
        qualifications = r'\b(?:shall|must|may|will|is|responsible|excluding|exclusive|included|including|only|unless|except|free)\b'
        words = lambda value: Counter(re.findall(qualifications, value, re.I))
        if words(original.lower()) != words(corrected.lower()):
            continue
        reason = edit.get('reason')
        accepted.append({'field': key, 'original': original, 'corrected': corrected,
                         'reason': reason if isinstance(reason, str) else '',
                         'label': fields[key]['label']})
    return accepted
