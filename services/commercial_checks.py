"""Plain checks of a Commercial quotation's figures and details, made without the AI."""
import re
from decimal import Decimal

from services.calculations import format_inr


def _rupees(number):
    return format_inr(number).removesuffix('.00')


def commercial_checks(data):
    """Problems that can be worked out for certain, in the order they appear in the quotation."""
    from documents.manual_commercial import include_amount, is_price_column, price_value, suggested_number

    found = []
    number, day = str(data.get('number') or '').strip(), data.get('date')
    if number and hasattr(day, 'month'):
        year = suggested_number(day, '1').split('/')[1]
        written = re.fullmatch(r'NWTS/(\d{2}_\d{2})/.+', number)
        if written and written[1] != year:
            found.append(f'Quotation number says {written[1]}, but the quotation date falls in {year}.')

    columns = data.get('columns', [])
    label = lambda column: str(column.get('name') or '').strip() or 'New column'
    quantities = [c for c in columns if re.search(r'\b(?:qty|quantity)\b', label(c), re.I)]
    unit_prices = [c for c in columns if is_price_column(label(c))
                   and re.search(r'\b(?:per|unit|each|piece|rate)\b', label(c), re.I)]
    for index, row in enumerate(data.get('rows', []), 1):
        custom = row.get('custom') or {}
        for column in columns:
            value = str(custom.get(column['id']) or '').strip()
            if not value:
                found.append(f'Row {index}: {label(column)} is blank.')
            elif is_price_column(label(column)) and re.search(r'\d', value) and price_value(value) is None:
                found.append(f'Row {index}: {label(column)} "{value}" is not a plain price, '
                             'so the amount in words is not added.')
        entered = price_value(row.get('amount')) if include_amount(data) else None
        if entered is not None and len(quantities) == 1 and len(unit_prices) == 1:
            count = re.match(r'\d+(?:\.\d+)?(?![\d,])', str(custom.get(quantities[0]['id']) or '').strip())
            price = price_value(custom.get(unit_prices[0]['id']))
            if count and price is not None and Decimal(count[0]) * price != entered:
                found.append(f'Row {index}: {count[0]} × {_rupees(price)} is {_rupees(Decimal(count[0]) * price)}, '
                             f'but Amount is {_rupees(entered)}.')

    if not str(data.get('signatory_name') or '').strip():
        found.append('Signatory name is blank.')
    email = str(data.get('signatory_email') or '').strip()
    if not re.fullmatch(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+', email):
        found.append('Signatory email is blank or not a complete mail id.')
    return found
