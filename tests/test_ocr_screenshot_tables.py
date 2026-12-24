"""Text recognition on an Excel-style screenshot, used when no AI can read the picture.

The sheet is drawn like a vendor's screenshot: the left border is cut off, quantities are
single digits on a coloured fill, and the last row's bottom line is only partly drawn.
"""
import io
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from extraction.pe_pdf_blocks import read_ocr_blocks, _ruled_tables

FONTS = ['/System/Library/Fonts/Supplemental/Arial.ttf', '/Library/Fonts/Arial.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/dejavu/DejaVuSans.ttf']
FONT = next((path for path in FONTS if Path(path).is_file()), None)
pytestmark = pytest.mark.skipif(not shutil.which('tesseract') or not FONT, reason='needs tesseract and a font')

ROWS = [('SR NO', 'ITEM DESCRIPTION', 'BRAND', 'QTY'),
        ('1', 'RAW WATER PUMP', 'LUBI', '1'), ('2', 'HIGH PRESSURE PUMP', 'SHIMGE', '1'),
        ('3', 'VESSEL', 'PENTAIR', '2'), ('4', 'ROTAMETER', 'ASTER', '4'),
        ('5', 'PRESSURE GAUGE', 'POINTER', '4'), ('6', 'SKID', 'SS 304', '1'),
        ('7', 'PIPING', 'UPVC', '1'), ('', 'HARDNESS CHEMICAL', 'K170', '25')]
COLUMNS = [0, 90, 390, 690, 850]  # x = 0: the screenshot cut off the left border
ROW_HEIGHT = 30


def screenshot():
    font = ImageFont.truetype(FONT, 18)
    image = Image.new('RGB', (850, 40 + ROW_HEIGHT * len(ROWS) + 40), 'white')
    draw = ImageDraw.Draw(image)
    top = 20
    # The quantity column has a light blue fill, as in many vendor sheets
    draw.rectangle([COLUMNS[3], top, COLUMNS[4], top + ROW_HEIGHT * len(ROWS)], fill=(190, 225, 240))
    for index, row in enumerate(ROWS):
        y = top + index * ROW_HEIGHT
        for column, text in enumerate(row):
            left, right = COLUMNS[column], COLUMNS[column + 1]
            if column in (0, 3):  # numbers: right-aligned Sr. No., centred quantity
                width = draw.textlength(text, font=font)
                x = right - width - 6 if column == 0 else (left + right - width) / 2
            else:
                x = left + 6
            draw.text((x, y + 5), text, fill='black', font=font)
    bottom = top + ROW_HEIGHT * len(ROWS)
    for index in range(len(ROWS)):  # every row line but the last runs the full width
        draw.line((0, top + index * ROW_HEIGHT, 849, top + index * ROW_HEIGHT), fill='black')
    draw.line((0, bottom, 200, bottom), fill='black')  # the last row's bottom line is broken
    for x in COLUMNS[1:]:
        draw.line((min(x, 849), top, min(x, 849), bottom - ROW_HEIGHT), fill='black')
    output = io.BytesIO()
    image.save(output, format='PNG')
    return image, output.getvalue()


def test_cut_off_left_border_keeps_the_sr_no_column():
    image, _ = screenshot()
    grid = _ruled_tables(image)[0]
    assert len(grid['x']) == 5 and grid['x'][0] < 5


def test_screenshot_sr_no_quantities_and_last_row_are_read():
    _, data = screenshot()
    blocks, _ = read_ocr_blocks(data)
    table = next(b for b in blocks if b['kind'] == 'table')
    texts = [[cell['text'].strip() for cell in row['cells']] for row in table['rows']]
    body = [row for row in texts if len(row) == 4][1:]
    assert [row[0] for row in body[:7]] == ['1', '2', '3', '4', '5', '6', '7']
    assert [row[3] for row in body] == ['1', '1', '2', '4', '4', '1', '1', '25']
    assert body[-1][1] == 'HARDNESS CHEMICAL'
