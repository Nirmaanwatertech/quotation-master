"""Offer a technical projection of mixed vendor BOM/price tables.

The complete source table stays available (and locked). Never infer item prices,
deduplicate serial numbers, fill empty descriptions, or correct source quantities.
"""
from __future__ import annotations

import re
from services.pe_vendor_selection import table_subset


def _label(text):
    return re.sub(r'[^a-z0-9]+', ' ', text.casefold()).strip()


ITEM_HEADERS = {'item', 'items', 'product', 'products', 'component', 'components',
                'description', 'discription', 'item description', 'item discription',
                'particulars'}
QTY_HEADERS = {'qty', 'quantity', 'nos', 'no s', 'numbers'}
PRICE_HEADERS = {'price', 'unit price', 'rate', 'unit rate', 'amount', 'total',
                 'total amount', 'cost', 'subtotal', 'grand total'}
COMMERCIAL_ROW = re.compile(
    r'^\s*[*:–-]*\s*(?:total(?:\s+amount)?(?=\s*(?:[:₹\d+]|$))|sub\s*total\b|grand\s+total\b|discount\b|transportation\b|'
    r'freight|taxable\s+amount|[cis]?gst|tax(?:es)?|amount\s+chargeable|'
    r'bank\s+details|payment\s+terms|[\d,]+(?:\.\d+)?\s*(?:\+|plus)\s*gst)\b', re.I)


def prepare_component_tables(blocks):
    result = []
    for block in blocks:
        result.append(block)
        if block['kind'] != 'table':
            continue
        rows = block.get('rows', [])
        header_index = next((i for i, row in enumerate(rows[:4])
                             if {_label(c['text']) for c in row['cells']} & ITEM_HEADERS
                             and {_label(c['text']) for c in row['cells']} & QTY_HEADERS), None)
        if header_index is None:
            continue
        price_columns = set()
        for cell in rows[header_index]['cells']:
            if _label(cell['text']) in PRICE_HEADERS:
                price_columns.update(range(cell['column'], cell['column'] + cell.get('colspan', 1)))
        commercial_rows = {i for i, row in enumerate(rows) if i != header_index
                           and any(COMMERCIAL_ROW.search(c['text']) for c in row['cells'])}
        if not price_columns and not commercial_rows:
            continue
        block['contains_vendor_pricing'] = True
        # A continuation following a total belongs to the commercial footer too.
        footer = min((i for i in commercial_rows if i > header_index), default=len(rows))
        retained_rows = [i for i in range(footer) if i not in commercial_rows]
        retained_columns = [i for i in range(block['column_count']) if i not in price_columns]
        if not retained_columns or not any(i > header_index for i in retained_rows):
            continue
        technical = table_subset(block, retained_rows, retained_columns)
        technical.update(id=block['id'] + '-technical', source_block_id=block['id'],
                         source_rows=retained_rows, source_columns=retained_columns,
                         contains_vendor_pricing=False, technical_projection=True)
        result.append(technical)
    # Keep explicit source order for section picking, including derived blocks.
    for order, block in enumerate(result):
        block['order'] = order
    return result
