"""Plant-only positional PDF/OCR blocks with structural tables and complete source text."""
from __future__ import annotations
import io
import hashlib
import statistics
from collections import defaultdict
from PIL import Image
import pdfplumber


def _id(order,text,page):
    return 'b-'+hashlib.sha256(f'{order}:{page}:{text}'.encode()).hexdigest()[:16]


def _inside(bbox, container):
    x0,y0,x1,y1=bbox;cx0,cy0,cx1,cy1=container
    return (x0+x1)/2>=cx0 and (x0+x1)/2<=cx1 and (y0+y1)/2>=cy0 and (y0+y1)/2<=cy1


def _line_runs(chars):
    runs=[]
    for char in chars:
        font=char.get('fontname','');bold='bold' in font.casefold();italic=any(s in font.casefold() for s in ['italic','oblique'])
        sig=(font,bold,italic,char.get('size'))
        if runs and runs[-1]['sig']==sig:runs[-1]['text']+=char.get('text','')
        else:runs.append({'text':char.get('text',''),'font':font,'bold':bold,'italic':italic,'underline':False,'size_pt':char.get('size'),'sig':sig})
    for run in runs:run.pop('sig',None)
    return runs


def _pdf_table(page,table):
    xedges=sorted({round(v,2) for cell in table.cells if cell for v in [cell[0],cell[2]]})
    yedges=sorted({round(v,2) for cell in table.cells if cell for v in [cell[1],cell[3]]})
    nearest=lambda edges,value:min(range(len(edges)),key=lambda i:abs(edges[i]-value))
    rows=[{'cells':[],'repeat_header':False} for _ in range(max(0,len(yedges)-1))]
    grid=[[None]*(len(xedges)-1) for _ in rows]
    for bbox in sorted(set(table.cells),key=lambda c:(c[1],c[0])):
        row=nearest(yedges,bbox[1]);column=nearest(xedges,bbox[0]);rowspan=nearest(yedges,bbox[3])-row;colspan=nearest(xedges,bbox[2])-column
        cell_text=page.crop(bbox).extract_text() or ''
        chars=[c for c in page.chars if _inside((c['x0'],c['top'],c['x1'],c['bottom']),bbox)]
        cell={'row':row,'column':column,'rowspan':max(1,rowspan),'colspan':max(1,colspan),
              'text':cell_text,'paragraphs':[{'text':cell_text,'runs':_line_runs(chars)}],'vmerge':None,'tables':[]}
        rows[row]['cells'].append(cell)
        for ri in range(row,min(row+cell['rowspan'],len(grid))):
            for ci in range(column,min(column+cell['colspan'],len(xedges)-1)):
                grid[ri][ci]={'origin_row':row,'origin_column':column,'merged':(ri,ci)!=(row,column)}
    return {'kind':'table','text':'\n'.join('\t'.join(c['text'] for c in r['cells']) for r in rows),
            'rows':rows,'grid':grid,'column_count':len(xedges)-1,'bbox':list(table.bbox),'region':'body','style':None}


def _text_page(page,number):
    found=page.find_tables();tables=[_pdf_table(page,t) for t in found]
    items=list(tables);groups=[]
    sizes=[c.get('size',10) for c in page.chars if str(c.get('text','')).strip()]
    typical=statistics.median(sizes) if sizes else 10
    for line in page.extract_text_lines(return_chars=True):
        bbox=[line['x0'],line['top'],line['x1'],line['bottom']]
        if any(_inside(bbox,t['bbox']) for t in tables):continue
        runs=_line_runs(line.get('chars',[]));size=max([r['size_pt'] or typical for r in runs],default=typical)
        visible=[r for r in runs if r['text'].strip()]
        strongly=bool(visible) and all(r['bold'] for r in visible)
        numbered=bool(__import__('re').match(r'^\s*(?:\d+[.)\]]|[•●])',line['text']))
        heading=(size>typical*1.15 or strongly) and len(line['text'])<140
        merge=bool(groups) and not heading and not numbered and not groups[-1].get('heading') and \
            0<=line['top']-groups[-1]['bbox'][3]<=typical*.8 and abs(line['x0']-groups[-1]['bbox'][0])<35
        if merge:
            current=groups[-1];current['text']+='\n'+line['text'];current['runs'].append({'text':'\n','bold':False,'underline':False});current['runs'].extend(runs)
            current['bbox']=[min(current['bbox'][0],bbox[0]),current['bbox'][1],max(current['bbox'][2],bbox[2]),bbox[3]]
        else:groups.append({'kind':'paragraph','text':line['text'],'runs':runs,'bbox':bbox,'region':'body','heading':heading,
                            'style':'Heading 2' if heading else 'Normal','numbering':None})
    items.extend(groups)
    for image in page.images:
        bbox=[max(0,image['x0']),max(0,image['top']),min(page.width,image['x1']),min(page.height,image['bottom'])]
        items.append({'kind':'image','text':'','bbox':bbox,'region':'body','pdf_image':True})
    items.sort(key=lambda b:(b['bbox'][1],b['bbox'][0]))
    for b in items:b['page_number']=number;b['regions']=[{'page':number,'bbox':b['bbox']}]
    return items


def _ruled_tables(image):
    """Detect ruled OCR tables from repeated horizontal strokes; never guess unruled cell boundaries."""
    gray=image.convert('L');factor=min(1,1000/gray.width);small=gray.resize((int(gray.width*factor),int(gray.height*factor)))
    width,height=small.size;pixels=small.load();groups={}
    for y in range(height):
        start=None
        for x in range(width+1):
            dark=x<width and pixels[x,y]<120
            if dark and start is None:start=x
            if not dark and start is not None:
                if x-start>max(60,width*.25):groups.setdefault((round(start/8)*8,round(x/8)*8),[]).append(y)
                start=None
    result=[]
    for (left,right),ys in groups.items():
        lines=[]
        for y in ys:
            if not lines or y-lines[-1]>3:lines.append(y)
        if len(lines)<3:continue
        top,bottom=lines[0],lines[-1]
        row_height=statistics.median(b-a for a,b in zip(lines,lines[1:]))
        columns=[]
        for x in range(max(0,left-4),min(width,right+5)):
            longest=run=0
            for y in range(top,bottom+1):
                run=run+1 if pixels[x,y]<120 else 0
                longest=max(longest,run)
            # Internal dividers can stop at merged titles and total/footer cells.
            if longest>=min((bottom-top)*.7,row_height*1.8):
                if not columns or x-columns[-1]>3:columns.append(x)
        # A screenshot can cut off the table's outer border: the row lines still run to the edge,
        # so their ends stand in for the missing border (else the first column joins the next).
        if columns and columns[0]-left>12:columns.insert(0,max(0,left-1))
        if columns and right-columns[-1]>12:columns.append(min(width-1,right))
        if len(columns)<2:continue
        xs=[x/factor for x in columns];ys=[y/factor for y in lines]
        boundaries=[]
        for row_top,row_bottom in zip(lines,lines[1:]):
            boundaries.append([index for index,x in enumerate(columns)
                               if index in {0,len(columns)-1} or
                               sum(pixels[x,y]<120 for y in range(row_top+2,row_bottom-1))
                               >=max(1,row_bottom-row_top-3)*.6])
        result.append({'x':xs,'y':ys,'boundaries':boundaries})
    # Duplicate edges from thick lines can produce overlapping candidates.
    distinct=[]
    for candidate in sorted(result,key=lambda t:len(t['x'])*len(t['y']),reverse=True):
        bbox=[candidate['x'][0],candidate['y'][0],candidate['x'][-1],candidate['y'][-1]]
        if any(_inside(bbox,[t['x'][0],t['y'][0],t['x'][-1],t['y'][-1]]) for t in distinct):continue
        distinct.append(candidate)
    return distinct


def _add_unruled_last_rows(grid,words):
    """A last row whose bottom line is only partly drawn still belongs to the table.

    Words just under the last line, spread over two or more columns, become one more row
    (checked again for up to three rows, which also takes in a TOTAL line under the items).
    """
    xs,ys=grid['x'],list(grid['y'])
    if len(ys)<3:return
    row_height=statistics.median(b-a for a,b in zip(ys,ys[1:]))
    boundaries=grid.setdefault('boundaries',[list(range(len(xs)))]*(len(ys)-1))
    for _ in range(3):
        bottom=ys[-1]
        below=[w for w in words if xs[0]<=(w['bbox'][0]+w['bbox'][2])/2<=xs[-1]
               and w['bbox'][1]>bottom+1 and (w['bbox'][1]+w['bbox'][3])/2<bottom+row_height*1.5]
        columns={next(i for i in range(len(xs)-1) if (w['bbox'][0]+w['bbox'][2])/2<=xs[i+1]) for w in below}
        if len(columns)<2:break
        ys.append(min(max(w['bbox'][3] for w in below)+row_height*.25,bottom+row_height*1.6))
        boundaries.append(list(range(len(xs))))
    grid['y']=ys


NUMBER=__import__('re').compile(r'\d+(?:[.,]\d+)?')


def _reread_number(image,box,pytesseract):
    """Readings of one small cell on its own: enlarged, black on white, digits only, at three contrasts."""
    left,top,right,bottom=box;inset=3
    crop=image.crop((int(left+inset),int(top+inset),int(right-inset),int(bottom-inset))).convert('L')
    if crop.width<2 or crop.height<2:return []
    crop=crop.resize((crop.width*4,crop.height*4),Image.LANCZOS)
    readings=[]
    # Each threshold turns coloured cell fills (yellow, blue) white and keeps dark digits
    for threshold in (110,140,170):
        bw=crop.point(lambda v,t=threshold:0 if v<t else 255)
        if bw.histogram()[0]<bw.width*bw.height*.003:continue
        framed=Image.new('L',(bw.width+40,bw.height+40),255);framed.paste(bw,(20,20))
        text=pytesseract.image_to_string(framed,config='--psm 7 -c tessedit_char_whitelist=0123456789.,',timeout=8).strip()
        if NUMBER.fullmatch(text):readings.append(text)
    return readings


HEADING=__import__('re').compile(r'\b(?:s\.?\s*r\.?\s*no|s\.?\s*no|sr|qty|quantity|nos|item|items|product|d[ei]s[ck]ription|'
    r'particulars|make|brand|model|specification|size|capacity|rate|price|amount|total|unit|remarks?)\b',__import__('re').I)
JUNK=__import__('re').compile(r'[|_@¥{}\[\]~\\]|—{1,}|_{2,}')


def _junk_ratio(text):
    """Share of characters that are stray marks rather than letters, digits or ordinary punctuation."""
    text=text.strip()
    if not text:return 1
    import re
    return len(re.findall(r'[^A-Za-z0-9\s.,:;/()"\'&+*%#-]|—|_',text))/len(text)


def _reread_text(image,box,pytesseract):
    """One cell read again on its own, black on white: coloured header fills garble page-wide OCR."""
    left,top,right,bottom=box;inset=3
    crop=image.crop((int(left+inset),int(top+inset),int(right-inset),int(bottom-inset))).convert('L')
    if crop.width<2 or crop.height<2:return ''
    crop=crop.resize((crop.width*3,crop.height*3),Image.LANCZOS).point(lambda v:0 if v<140 else 255)
    framed=Image.new('L',(crop.width+40,crop.height+40),255);framed.paste(crop,(20,20))
    return ' '.join(pytesseract.image_to_string(framed,config='--psm 6',timeout=8).split())


def _reread_number_columns(image,rows,pytesseract):
    """Sr. No. and quantity columns hold short numbers that page-wide OCR misreads ("ys", "i", 2 for 1)."""
    columns={}
    for row in rows[1:]:
        for cell in row['cells']:
            if cell['colspan']==1 and cell['text'].strip():
                columns.setdefault(cell['column'],[]).append(cell['text'].strip())
    numeric={column for column,values in columns.items()
             if len(values)>=3 and sum(bool(NUMBER.fullmatch(v)) for v in values)>=.5*len(values)}
    import re
    # The column header row (most of its cells are words) keeps its words: "QTY" is not a number
    header=next((index for index,row in enumerate(rows[:3])
                 if sum(len(re.findall(r'[A-Za-z]',c['text']))>=2 for c in row['cells'])>=max(2,len(row['cells'])*.6)),-1)
    for index,row in enumerate(rows):
        for cell in row['cells']:
            box=cell.pop('_box')
            text=cell['text'].strip()
            if index==header or JUNK.search(text):
                clearer=_reread_text(image,box,pytesseract)
                # A header cell takes the second reading when only that one is a usual column name
                heading=index==header and HEADING.search(clearer or '') and not HEADING.search(text)
                if clearer and (heading or JUNK.search(text) and _junk_ratio(clearer)<_junk_ratio(text)):
                    cell['text']=text=clearer;cell['paragraphs']=[{'text':clearer,'runs':[]}]
            if index<=header or cell['column'] not in numeric or cell['colspan']!=1 or len(text)>4:
                continue
            readings=_reread_number(image,box,pytesseract)
            # The first reading stands when a close reading agrees with it; otherwise the most common one wins
            if not readings or text in readings:
                continue
            reread=max(set(readings),key=readings.count)
            cell['text']=reread;cell['paragraphs']=[{'text':reread,'runs':[]}]


def read_ocr_blocks(image_bytes, *, page_number=1, coordinate_scale=1):
    import shutil
    if not shutil.which('tesseract'):
        return [],['OCR engine is unavailable. The original page is retained; add or verify source blocks manually.']
    import pytesseract
    image=Image.open(io.BytesIO(image_bytes)).convert('RGB')
    grids=_ruled_tables(image)
    # Grid lines are read as "|", "i" or "1" and glue a Sr. No. to the next word: blank them first
    from PIL import ImageDraw
    image=image.copy();draw=ImageDraw.Draw(image)
    for grid in grids:
        left,right,top,bottom=grid['x'][0],grid['x'][-1],grid['y'][0],grid['y'][-1]
        for x in grid['x']:draw.rectangle([x-2,top-2,x+2,bottom+2],fill='white')
        for y in grid['y']:draw.rectangle([left-2,y-2,right+2,y+2],fill='white')
    output=pytesseract.image_to_data(image,output_type=pytesseract.Output.DICT,config='--psm 11',timeout=45)
    words=[]
    for index,text in enumerate(output.get('text',[])):
        if not text.strip():continue
        x,y,w,h=(output[key][index] for key in ['left','top','width','height'])
        words.append({'text':text,'bbox':[x,y,x+w,y+h], 'line':tuple(output[k][index] for k in ['block_num','par_num','line_num']),
                      'confidence':float(output['conf'][index])/100})
    tables=[];covered=set()
    for grid in grids:
        _add_unruled_last_rows(grid,words)
        xs,ys=grid['x'],grid['y'];rows=[];logical=[]
        for ri,(top,bottom) in enumerate(zip(ys,ys[1:])):
            cells=[];logical.append([])
            boundaries=grid.get('boundaries',[list(range(len(xs)))]*(len(ys)-1))[ri]
            for ci,end in zip(boundaries,boundaries[1:]):
                left,right=xs[ci],xs[end]
                matched=[(i,w) for i,w in enumerate(words) if _inside(w['bbox'],[left,top,right,bottom])]
                covered.update(i for i,_ in matched)
                matched.sort(key=lambda pair:(round(pair[1]['bbox'][1]/8),pair[1]['bbox'][0]))
                text=' '.join(w['text'] for _,w in matched)
                if not text:
                    # Sparse-page OCR can omit isolated quantities (especially 0/1).
                    # Retry visible cell content without the surrounding grid lines.
                    inset=max(2,image.width/1000*2)
                    crop_box=(int(left+inset),int(top+inset),int(right-inset),int(bottom-inset))
                    if crop_box[2]>crop_box[0] and crop_box[3]>crop_box[1]:
                        crop=image.crop(crop_box)
                        histogram=crop.convert('L').histogram()
                        if sum(histogram[:120])>=max(5,crop.width*crop.height*.002):
                            text=pytesseract.image_to_string(crop,config='--psm 6',timeout=8).strip()
                cells.append({'row':ri,'column':ci,'rowspan':1,'colspan':end-ci,'text':text,'paragraphs':[{'text':text,'runs':[]}],'vmerge':None,'tables':[],
                              '_box':(left,top,right,bottom)})
                logical[-1].extend({'origin_row':ri,'origin_column':ci,'merged':column!=ci} for column in range(ci,end))
            rows.append({'cells':cells,'repeat_header':False})
        _reread_number_columns(image,rows,pytesseract)
        bbox=[xs[0],ys[0],xs[-1],ys[-1]]
        tables.append({'kind':'table','text':'\n'.join('\t'.join(c['text'] for c in r['cells']) for r in rows),
                       'rows':rows,'grid':logical,'column_count':len(xs)-1,'bbox':bbox,'region':'body','ocr':True,
                       'requires_verification':True})
    groups=defaultdict(list)
    for index,word in enumerate(words):
        if index not in covered:groups[word['line']].append(word)
    blocks=list(tables)
    for line in groups.values():
        line.sort(key=lambda w:w['bbox'][0]);text=' '.join(w['text'] for w in line)
        bbox=[min(w['bbox'][0] for w in line),min(w['bbox'][1] for w in line),max(w['bbox'][2] for w in line),max(w['bbox'][3] for w in line)]
        blocks.append({'kind':'paragraph','text':text,'runs':[],'bbox':bbox,'region':'body','style':'Normal',
                       'ocr':True,'requires_verification':True,'confidence':sum(w['confidence'] for w in line)/len(line)})
    blocks.sort(key=lambda b:(b['bbox'][1],b['bbox'][0]))
    for block in blocks:
        block['bbox']=[v/coordinate_scale for v in block['bbox']]
        block['page_number']=page_number;block['regions']=[{'page':page_number,'bbox':block['bbox']}]
    warnings=['Scanned source: verify every OCR value and table cell against the original page. Unruled or merged tables may need manual reconstruction.']
    return blocks,warnings


def read_picture_blocks(image_bytes, *, page_number=1, coordinate_scale=1):
    """A picture of a page: read by a vision AI when one is set up, otherwise by OCR."""
    from extraction.pe_ai_reader import read_page_with_ai
    read,reason=read_page_with_ai(image_bytes,page_number=page_number,coordinate_scale=coordinate_scale)
    if read:return read,reason  # the AI's blocks and warnings
    blocks,warnings=read_ocr_blocks(image_bytes,page_number=page_number,coordinate_scale=coordinate_scale)
    # Text recognition misses values in screenshots: say so plainly, with the reason
    warnings=[f'Page {page_number} is a picture and the AI could not read it ({reason}). Text recognition was used instead, '
              'and it often misses quantities and whole rows in screenshots: check every row against the original page, '
              'or upload the page again in a minute.']+warnings
    return blocks,warnings


def read_pdf_blocks(file_bytes, page_images):
    blocks=[];warnings=[];methods=[];dimensions=[]
    with pdfplumber.open(io.BytesIO(file_bytes)) as document:
        for number,page in enumerate(document.pages,1):
            dimensions.append({'page':number,'width':float(page.width),'height':float(page.height)})
            text=page.extract_text() or ''
            if len(text.strip())<20:
                data=page_images[number-1]
                with Image.open(io.BytesIO(data)) as img:scale=img.width/page.width
                extracted,messages=read_picture_blocks(data,page_number=number,coordinate_scale=scale)
                blocks.extend(extracted);warnings.extend(messages);methods.append('ocr')
            else:blocks.extend(_text_page(page,number));methods.append('direct')
    # Text, logos and bars repeated near the page edges are the vendor's letterhead, independently of vendor.
    # The band is a fifth of the page: letterheads run to an address line or a row of partner logos.
    def signature(block):
        text=' '.join(block.get('text','').split()).casefold()
        if text:return text
        # A logo or a coloured bar has no text: it repeats at the same place on every page
        return (block['kind'],)+tuple(round(v) for v in block['bbox'])
    def edge(block):
        page=dimensions[block['page_number']-1]
        if block['bbox'][3]<page['height']*.2:return 'header'
        if block['bbox'][1]>page['height']*.8:return 'footer'
        return None
    repeats=defaultdict(set)
    for block in blocks:
        if edge(block):repeats[signature(block)].add(block['page_number'])
    for index,block in enumerate(blocks):
        region=edge(block)
        if region and len(repeats.get(signature(block),[]))>1:
            block['region']=region
        block.update(order=index,id=_id(index,block.get('text',''),block['page_number']))
    return {'blocks':blocks,'assets':{},'pages':dimensions,'warnings':list(dict.fromkeys(warnings)),
            'method':'hybrid_pdf' if len(set(methods))>1 else 'ocr_pdf' if 'ocr' in methods else 'direct_pdf'}
