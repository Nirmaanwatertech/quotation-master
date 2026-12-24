"""Generic heading/section and customer-page replacement detection; no vendor names/layout rules."""
import re

_CONTACT=re.compile(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?:\+\d[\d ()-]{8,}\d)|\b(?:www\.|https?://)|\b(?:phone|mobile|tel|fax|m\.\s*no)\s*[:.-]',re.I)
_REFERENCE=re.compile(r'\b(?:quotation|quote|offer|proposal|reference|ref\.?|document)\s*(?:no\.?|number|#|:)\s*[:.-]?\s*\S+',re.I)
_COMMERCIAL=re.compile(r'^(?:\d+[.)\]]\s*)?(?:price(?:s|\s*list)?\s*[:]?|commercial\s+terms|payment\s+terms|terms\s*(?:and|&)\s*conditions|tax(?:es)?\s*:|freight\s*:|transportation\s*(?:/freight)?\s*:|validity\s*:|delivery\s*:|packaging\s+and\s+forwarding\s*:|insurance[, ]|warranty(?:\s+of\s+equipment)?\s*:|force\s+majeure|arbitration)',re.I)
_LEGAL=re.compile(r'\b(?:terms\s*(?:and|&)\s*conditions|warranty|force\s+majeure|arbitration|consequential\s+damages|warehousing\s+charges)\b',re.I)
_PRICE_HEADER=re.compile(r'\b(?:prices?|amount|unit\s+rate|cost|subtotal|grand\s+total|currency)\b',re.I)
_PRICE_FOOTER=re.compile(r'^\s*[*:–-]*\s*(?:total(?:\s+amount)?(?=\s*(?:[:₹\d+]|$))|grand\s+total\b|sub\s*total\b|[cis]?gst\b|(?:[\d,]+(?:\.\d+)?\s*(?:\+|plus)\s*gst)\b)',re.I)
# Price lines outside a table, also as text recognition joins them ("TOTALAMOUNT = 9Q0000PLUSGST")
_PRICE_TEXT=re.compile(r'total\s*amount|grand\s*total|plus\s*gst|\+\s*gst|gst\s*extra|[\d,]+\s*/-',re.I)
_TITLE=re.compile(r'\b(?:techno[\s-]*commercial\s+(?:offer|proposal)|quotation|proposal\s+for|unpriced|offer\s+for)\b',re.I)


def heading_level(block):
    if block['kind'] not in {'paragraph','list','heading'}:return None
    text=block.get('text','').strip()
    if not text or len(text)>140:return None
    style=block.get('style','')
    match=re.search(r'heading\s*(\d+)',style,re.I)
    if match:return int(match[1])
    visible=[r for r in block.get('runs',[]) if r.get('text','').strip()]
    bold=bool(visible) and all(r.get('bold') for r in visible)
    underline=bool(visible) and all(r.get('underline') or r.get('bold') for r in visible) and any(r.get('underline') for r in visible)
    numbered=bool(re.match(r'^(?:\d+(?:\.\d+)*[.)\]]|[A-Z][.)])\s*\S',text)) and text.count('\t')<2
    letters=''.join(c for c in text if c.isalpha())
    caps=bool(letters) and sum(c.isupper() for c in letters)/len(letters)>.8
    # Plain numbered sentences are lists. A compact label or strong typography is a heading.
    if bold or underline or (numbered and (caps or text.endswith(':'))):
        if re.match(r'^(?:note|notes|important)\s*[:.]',text,re.I):return 3
        return 3 if numbered else 2
    return None


def classify_blocks(blocks):
    for block in blocks:
        level=heading_level(block)
        if level is not None:
            block['kind']='heading';block['level']=level
        elif block['kind']=='paragraph' and (block.get('numbering') or re.match(r'^\s*(?:\d+[.)\]]|[a-zA-Z][.)]|[•●-])\s+',block.get('text',''))):
            block['kind']='list'
    # Numbered/heading-styled cover metadata is not an engineering section boundary.
    def technical_start(b):
        text=b.get('text','').strip()
        return b.get('kind')=='heading' and not (_TITLE.search(text) or _REFERENCE.search(text) or _CONTACT.search(text) or _COMMERCIAL.search(text) or re.match(r'^(?:to|from|sub(?:ject)?|dear|for|thank(?:ing|s)?|yours|date)\b',text,re.I) or re.match(r'^(?:mr|mrs|ms|dr)\.?(?:\s|$)',text,re.I))
    body=[b for b in blocks if b.get('region')=='body']
    salutation=next((b['order'] for b in body if re.match(r'^\s*(?:dear|respected|greetings)\b',b.get('text',''),re.I)),-1)
    boundary=next((b['order'] for b in body if b['order']>salutation and technical_start(b)),None)
    # If a document has no headings, preserve technical tables/paragraphs; lock metadata individually.
    cover_active=boundary is not None
    commercial=False;legal=False;signatory=False
    for block in blocks:
        text=block.get('text','').strip()
        reasons=[]
        if block.get('region') in {'header','footer'}:reasons.append('Vendor '+block['region'])
        if cover_active and block['order']<boundary and block.get('region')=='body':reasons.append('Vendor cover / To–From block')
        if _REFERENCE.search(text):reasons.append('Vendor quotation reference')
        if _CONTACT.search(text):reasons.append('Vendor contact details')
        if re.match(r'^(?:to|from)\s*[:,]?$',text,re.I):reasons.append('Vendor To–From block')
        if re.match(r'^(?:for\s*[,,:]\s*\S|for\s+[A-Z]|yours\s+(?:faithfully|sincerely)|authori[sz]ed\s+signatory)',text,re.I):
            signatory=True
        elif block['kind']=='heading' and technical_start(block):signatory=False
        if signatory and block.get('region')=='body':reasons.append('Vendor signatory block')
        if block['kind']=='table':
            header=' '.join(c['text'] for r in block.get('rows',[])[:2] for c in r['cells'] if c.get('vmerge')!='continue')
            if block.get('contains_vendor_pricing') or _PRICE_HEADER.search(header) or any(
                _PRICE_FOOTER.search(c['text']) for r in block.get('rows',[]) for c in r['cells']
            ):
                # A technical table containing a price in a later row is still a price table.
                reasons.append('Vendor price table')
                commercial=True
            elif commercial and not legal:
                commercial=False
        if block['kind']!='table' and (_PRICE_FOOTER.search(text) or (len(text)<120 and _PRICE_TEXT.search(text))):
            reasons.append('Vendor price / tax footer')
        if _COMMERCIAL.search(text) or (block['kind']=='heading' and _LEGAL.search(text)):
            commercial=True
            reasons.append('Vendor commercial terms')
            if _LEGAL.search(text):legal=True
        elif block['kind']=='heading' and technical_start(block) and not legal:
            commercial=False
        if legal:reasons.append('Vendor terms and conditions')
        elif commercial and block.get('region')=='body':reasons.append('Vendor commercial section')
        block['lock_reasons']=list(dict.fromkeys(reasons))
        block['detected_locked']=bool(reasons)
        block.setdefault('unlocked_by_user',False)
    attach_sections(blocks)
    return blocks


def attach_sections(blocks):
    for index,block in enumerate(blocks):
        block['section_ids']=[]
        if block['kind']!='heading' or block.get('region')!='body':continue
        ids=[block['id']]
        for following in blocks[index+1:]:
            if following.get('region')!='body':break
            if following['kind']=='heading' and following.get('level',2)<=block.get('level',2):break
            ids.append(following['id'])
        block['section_ids']=ids


def is_locked(block):
    return block.get('detected_locked',False) and not block.get('unlocked_by_user',False)


def set_unlocked(document, block_id, unlocked):
    block=next(b for b in document['blocks'] if b['id']==block_id)
    block['unlocked_by_user']=bool(unlocked)
    document.setdefault('lock_overrides',{})[block_id]=bool(unlocked)


def block_title(block):
    text=block.get('text','').strip().replace('\n',' ')
    if block['kind']=='image':return 'Image'
    if block['kind']=='spacer':return 'Page break'
    if block['kind']=='table':return f"{'Technical components' if block.get('technical_projection') else 'Table'} · {len(block.get('rows',[]))} rows × {block.get('column_count',0)} columns"
    return text[:90] or block['kind'].title()
