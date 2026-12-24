"""Plant report proofreading proposals; only explicit acceptance changes a draft."""
import copy
import hashlib
import json
import re
from pathlib import Path
from services.quotation_polish import correct_known_typos, preservation_error
from services.consistency import tidy
from services.spelling import safe_corrections, suspects
from services.scope_layout import layout, scope_cell_paths
from services.table_check import check as check_tables, serial_changes, table_hash, tables as vendor_tables
from difflib import SequenceMatcher
from ai.client import default_ai_client
from ai.pe_report_client import complete


def fields(snapshot):
    result=[]
    def add(path,label,column=None):
        value=get(snapshot,path)
        if isinstance(value,str) and value.strip() and re.search(r'[A-Za-z]',value):
            entry={'id':str(len(result)),'path':path,'label':label,'text':value}
            if column:entry['column']=column
            result.append(entry)
    for key,label in [('subject','Subject'),('pe_greeting','Greeting'),('introduction','Cover passage')]:
        if key in snapshot:add([key],label)
    def blocks(items, path, label='Technical'):
        for i,block in enumerate(items):
            base=path+[i]
            if 'rows' in block:
                headings,header_row=column_headings(block)
                for ri,row in enumerate(block.get('rows',[])):
                    for ci,cell in enumerate(row['cells']):
                        if cell.get('vmerge')=='continue':continue
                        cp=base+['rows',ri,'cells',ci]
                        # The column heading tells the AI a cell is a brand, a model or an item name
                        heading=headings.get(cell.get('column',ci)) if ri>header_row and (cell.get('colspan') or 1)==1 else None
                        add(cp+['text'],f'{label} table {i+1}, row {ri+1}, column {cell["column"]+1}',heading)
                        if cell.get('tables'):blocks(cell['tables'], cp+['tables'], f'{label} table {i+1}, row {ri+1} nested')
            elif block.get('kind') in {'paragraph','heading','list'}:add(base+['text'],f'Technical block {i+1}')
    blocks(snapshot.get('pe_vendor_document',{}).get('picked_blocks',[]),['pe_vendor_document','picked_blocks'])
    def add_visible_notes():
        if 'installation_commissioning' in snapshot.get('scope', {}):
            add(['scope', 'installation_commissioning'], 'Installation and commissioning')
        for key, label in [('project_notes', 'Project notes'), ('optional_offer_text', 'Optional offers')]:
            if key in snapshot:
                add([key], label)

    for key, enabled in [
        ('pricing_items', True),
        ('commercial_terms' if 'commercial_terms' in snapshot else 'terms', snapshot.get('add_commercial_terms', True)),
        ('agreement_terms', snapshot.get('add_agreement_terms', True)),
    ]:
        if key == 'agreement_terms':
            add_visible_notes()
        if not enabled:continue
        for i,row in enumerate(snapshot.get(key,[])):
            if key != 'pricing_items' and not row.get('selected', True):continue
            for attr in (['description','item_name'] if key=='pricing_items' else ['title','text']):
                if attr in row:add([key,i,attr],f'{key.replace("_"," ").title()} {i+1} · {attr}')
    return result


def column_headings(block):
    """({column: heading text}, header row index) of a table's column header row, or ({}, -1)."""
    for index,row in enumerate(block.get('rows',[])[:4]):
        cells=[c for c in row.get('cells',[]) if c.get('vmerge')!='continue']
        named=[c for c in cells if re.search(r'[A-Za-z]',c.get('text','')) and (c.get('colspan') or 1)==1]
        # A header names most of its columns; a title bar is one wide cell
        if len(named)>=2 and len(named)>=0.6*len(cells):
            return {c.get('column',0):' '.join(c['text'].split())[:60] for c in named},index
    return {},-1


def get(snapshot,path):
    value=snapshot
    for part in path:value=value[part]
    return value


def fingerprint(snapshot):
    # Table hashes cover cells with no letters too, such as Sr. No. and Quantity.
    state=[fields(snapshot),[table_hash(table['block']) for table in vendor_tables(snapshot)]]
    return hashlib.sha256(json.dumps(state,sort_keys=True).encode()).hexdigest()


def clarification_items(snapshot):
    """Report absent quantities/label values without filling in technical facts."""
    result=[]
    for entry in fields(snapshot):
        for label in re.findall(r'\b(Make|Type|Material|MOC|Flow|Head|Capacity|Size)\s*:\s*(?=\n|$)',entry['text']):
            result.append({'label':entry['label'],'issue':label+' has no value; please confirm.'})
    def tables(blocks):
        for block in blocks:
            if 'rows' not in block:continue
            rows=block.get('rows',[])
            quantity=None;header_index=None
            for ri,row in enumerate(rows[:3]):
                for cell in row.get('cells',[]):
                    if re.sub(r'\s+','',cell.get('text','')).casefold() in {'quantity','qty','qty.'}:
                        quantity=cell['column'];header_index=ri
            if quantity is not None:
                for ri,row in enumerate(rows[header_index+1:],header_index+2):
                    cells=[c for c in row.get('cells',[]) if c['column']==quantity and c.get('vmerge')!='continue']
                    if cells and not cells[0].get('text','').strip():
                        result.append({'label':f'Table row {ri}','issue':'Quantity is missing; the document displays —. Please confirm the actual quantity.'})
            for row in rows:
                for cell in row.get('cells',[]):tables(cell.get('tables',[]))
    tables(snapshot.get('pe_vendor_document',{}).get('picked_blocks',[]))
    for key in ('equipment','client_rows'):
        for i,item in enumerate(snapshot.get(key,[]),1):
            if item.get('quantity') is None or str(item.get('quantity','')).strip()=='':
                result.append({'label':f'{key.replace("_"," ").title()} item {i}','issue':'Quantity is missing; please confirm.'})
    return result


ITEM_COLUMN = re.compile(r'\b(?:items?|products?|d[ei]scription|particulars?|components?|equipment)\b', re.I)
SHORTHAND = {
    'HPP': 'High Pressure Pump', 'LPS': 'Low Pressure Switch', 'HPS': 'High Pressure Switch',
    'SV': 'Solenoid Valve', 'TMF': 'Top Mount Filter Valve', 'SMF': 'Side Mount Filter Valve',
    'MPV': 'Multiport Valve',
}
_SHORTHAND = re.compile(r'(?<![\w/-])(' + '|'.join(SHORTHAND) + r')(?![\w/-])')


def expand_shorthand(text, column):
    """Write standard equipment-list shorthand in full, in item columns only, in the cell's letter case."""
    if not column or not ITEM_COLUMN.search(column) or re.search(r'\bmodel\b', column, re.I):
        return text
    upper = not re.search(r'[a-z]', text)
    def full(words):
        return words.upper() if upper else words
    if re.fullmatch(r'\s*raw\s+water\s*', text, re.I):
        pump = ' PUMP' if upper else ' Pump' if text.split()[-1].istitle() else ' pump'
        return text.rstrip() + pump + text[len(text.rstrip()):]
    return _SHORTHAND.sub(lambda match: full(SHORTHAND[match.group(1)]), text)


def _passages(entries):
    for entry in entries:
        text = entry['text']
        for index, line in enumerate(re.finditer(r'[^\r\n]+', text)):
            start, end = line.span()
            part = 0
            while start < end:
                stop = min(start + 1800, end)
                if stop < end:
                    # Keep word boundaries in unusually long unbroken paragraphs.
                    space = text.rfind(' ', start, stop)
                    if space > start:
                        stop = space + 1
                original = text[start:stop]
                if re.search(r'[A-Za-z]', original):
                    corrected = tidy(correct_known_typos(expand_shorthand(original, entry.get('column'))))
                    yield {
                        'id': f"{entry['id']}.{index}.{part}",
                        'entry': entry['id'], 'label': entry['label'], 'column': entry.get('column'),
                        'start': start, 'end': stop, 'text': corrected,
                        'hints': suspects(corrected),
                    }
                start = stop
                part += 1


def _batches(passages):
    batch = []
    size = 0
    for passage in passages:
        length = len(passage['text'])
        # Small batches keep each answer well inside the model's output limit.
        if batch and (len(batch) >= 10 or size + length > 2400):
            yield batch
            batch = []
            size = 0
        batch.append(passage)
        size += length
    if batch:
        yield batch


def _check_batch(batch, prompt):
    inputs = []
    for passage in batch:
        item = {key: passage[key] for key in ('id', 'label', 'text')}
        if passage.get('column'):
            item['column'] = passage['column']
        if passage.get('hints'):
            item['possible_misspellings'] = passage['hints']
        inputs.append(item)
    ok, content, reason = complete([
        {'role': 'system', 'content': prompt},
        {'role': 'user', 'content': json.dumps(inputs, ensure_ascii=False)},
    ])
    if not ok:
        retry_smaller = reason == 'response_truncated'
        stop = reason == 'invalid_api_key' or '429' in content
        return None, content or 'AI request failed.', retry_smaller, stop
    try:
        content = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', content)
        result = json.loads(content)
        if any(not isinstance(result[key], list) for key in ('reviewed', 'changes', 'clarifications')):
            raise ValueError('Invalid review')
    except (AttributeError, KeyError, TypeError, ValueError):
        return None, 'The AI returned an incomplete or unreadable response.', True, False
    return result, '', False, False


def review(snapshot, previous=None, progress=None):
    entries = fields(snapshot)
    passages = list(_passages(entries))
    current = fingerprint(snapshot)
    previous = previous or {}
    if previous.get('fingerprint') != current or previous.get('complete'):
        previous = {}
    reviewed = dict(previous.get('reviewed', {}))
    clarifications = list(previous.get('clarifications', []))
    warnings = []
    stopped = False
    pending = [passage for passage in passages if passage['id'] not in reviewed]
    batches = list(reversed(list(_batches(pending))))
    prompt = (Path(__file__).resolve().parents[1] / 'ai/prompts/final_quotation_review.txt').read_text()
    if not default_ai_client.is_available and batches:
        warnings.append('The AI provider is unavailable. Common spelling fixes are still shown below when found.')
        batches = []
    while batches:
        batch = batches.pop()
        response, error, split, stop = _check_batch(batch, prompt)
        if response is None:
            if split and len(batch) > 1:
                middle = len(batch) // 2
                batches.extend([batch[middle:], batch[:middle]])
                continue
            warnings.append(error)
            if stop:
                stopped = True
                break
            continue

        confirmed = {str(value) for value in response['reviewed']}
        proposed = {
            str(item.get('id')): item.get('corrected')
            for item in response['changes'] if isinstance(item, dict)
        }
        confirmed |= set(proposed)
        if len(batch) == 1:
            # A valid answer about a single passage covers it, even without the ID list.
            confirmed.add(batch[0]['id'])
        missing = []
        for passage in batch:
            pid = passage['id']
            if pid not in confirmed:
                missing.append(passage)
                continue
            original = passage['text']
            corrected = proposed.get(pid, original)
            if not isinstance(corrected, str) or not corrected.strip() or re.search(r'[\r\n]', corrected):
                warnings.append(f"{passage['label']}: the AI returned an invalid correction.")
                corrected = original
            elif error := preservation_error(original, corrected):
                warnings.append(f"{passage['label']}: a suggested edit {error}.")
                corrected = original
            reviewed[pid] = corrected

        by_id = {passage['id']: passage for passage in batch}
        for item in response['clarifications']:
            if isinstance(item, dict) and isinstance(item.get('issue'), str):
                pid = str(item.get('id'))
                if pid in by_id and pid in reviewed:
                    clarification = {'label': by_id[pid]['label'], 'issue': item['issue']}
                    if clarification not in clarifications:
                        clarifications.append(clarification)
        if missing and len(batch) > 1:
            middle = max(1, len(missing) // 2)
            batches.extend(reversed([group for group in (missing[:middle], missing[middle:]) if group]))
        if progress:
            progress(len(reviewed), len(passages))

    by_entry = {}
    for passage in passages:
        by_entry.setdefault(passage['entry'], []).append(passage)
    spelling = []
    proofread = {}
    for entry in entries:
        corrected = entry['text']
        for passage in reversed(by_entry.get(entry['id'], [])):
            value = _final_text(passage, reviewed.get(passage['id'], passage['text']))
            for word, suggestions in passage['hints'].items():
                # Report clear misspellings that remain; capitalised words may be names.
                if word.islower() and re.search(r'(?<![\w-])' + re.escape(word) + r'(?![\w-])', value):
                    note = {'label': passage['label'], 'word': word, 'suggestions': suggestions}
                    if note not in spelling:
                        spelling.append(note)
            start, end = passage['start'], passage['end']
            corrected = corrected[:start] + value + corrected[end:]
        proofread[entry['id']] = corrected

    # Once a scope-table cell is proofread, lay it out in the house style.
    scope_paths = scope_cell_paths(snapshot)
    scope_entries = [entry for entry in entries if tuple(entry['path']) in scope_paths]
    laid_out = {key: value for key, value in previous.get('layout', {}).items()
                if key in proofread and value.get('from') == proofread[key]}
    layout_done = {key for key in previous.get('layout_done', []) if key in proofread}
    todo = [{'id': entry['id'], 'label': entry['label'], 'text': proofread[entry['id']]}
            for entry in scope_entries if entry['id'] not in layout_done
            and all(passage['id'] in reviewed for passage in by_entry.get(entry['id'], []))]
    table_list = vendor_tables(snapshot)
    total_work = len(passages) + len(scope_entries) + len(table_list)
    if todo and not stopped and default_ai_client.is_available:
        done_before = len(layout_done)
        report = (lambda count: progress(len(reviewed) + done_before + count, total_work)) if progress else None
        results, layout_warnings, finished, layout_stopped = layout(todo, report)
        stopped = stopped or layout_stopped
        warnings.extend(layout_warnings)
        layout_done |= finished
        for key, text in results.items():
            laid_out[key] = {'from': proofread[key], 'text': text}

    # Then look at every table whole: Sr. No. sequence, repeats, quantities, missing facts.
    scope_done = sum(entry['id'] in layout_done for entry in scope_entries)
    before_tables = len(reviewed) + scope_done
    report = (lambda count: progress(before_tables + count, total_work)) if progress else None
    table_results, table_warnings, tables_stopped = check_tables(
        snapshot, previous.get('tables'), available=default_ai_client.is_available and not stopped, progress=report)
    warnings.extend(table_warnings)
    stopped = stopped or tables_stopped
    tables_done = sum(result.get('by') == 'ai' for result in table_results.values())
    table_issues = [issue for table in table_list for issue in table_results.get(table['key'], {}).get('issues', [])]

    changes = []
    for entry in entries:
        corrected = laid_out.get(entry['id'], {}).get('text', proofread[entry['id']])
        if corrected != entry['text']:
            changes.append({**entry, 'corrected': corrected})
    changed_paths = {tuple(change['path']) for change in changes}
    changes.extend(change for change in serial_changes(snapshot, table_results)
                   if tuple(change['path']) not in changed_paths)
    return {
        'success': True, 'fingerprint': current, 'changes': changes,
        'reviewed': reviewed, 'total': len(passages),
        'complete': (len(reviewed) == len(passages) and scope_done == len(scope_entries)
                     and tables_done == len(table_list)),
        'layout': laid_out, 'layout_done': sorted(layout_done),
        'scope_total': len(scope_entries), 'scope_done': scope_done,
        'warnings': list(dict.fromkeys(warnings)), 'clarifications': clarifications,
        'spelling': spelling,
        'tables': table_results, 'tables_total': len(table_list), 'tables_done': tables_done,
        'table_issues': table_issues,
    }


def _final_text(passage, value):
    """Add unambiguous dictionary fixes the AI missed, within the same safety checks."""
    fixed = safe_corrections(value)
    if fixed != value and not preservation_error(value, fixed):
        return fixed
    return value


def replace_paragraph(p,old,new):
    runs=p.get('runs',[]);styles=[]
    for run in runs:styles.extend([{k:v for k,v in run.items() if k!='text'}]*len(run.get('text','')))
    updated=[]
    for tag,a,b,c,d in SequenceMatcher(None,old,new,autojunk=False).get_opcodes():
        for offset,char in enumerate(new[c:d]):
            origin=a+offset if tag=='equal' else a
            style=styles[min(origin,len(styles)-1)] if styles else {}
            if updated and {k:v for k,v in updated[-1].items() if k!='text'}==style:updated[-1]['text']+=char
            else:updated.append(dict(copy.deepcopy(style),text=char))
    p['text']=new;p['runs']=updated


def apply(snapshot,result,selected):
    if not result.get('success') or result.get('fingerprint')!=fingerprint(snapshot):raise ValueError('The quotation changed. Run the AI check again before accepting corrections.')
    allowed={c['id']:c for c in result['changes']}
    if not set(selected)<=set(allowed):raise ValueError('Invalid correction selection.')
    for cid in selected:
        change=allowed[cid];path=change['path'];parent=get(snapshot,path[:-1]);parent[path[-1]]=change['corrected']
        if path[-1]=='text' and 'pe_vendor_document' in path:
            lines=change['corrected'].split('\n')
            if 'paragraphs' in parent and parent['paragraphs'] and len(lines)!=sum(p.get('text','').count('\n')+1 for p in parent['paragraphs']):
                # The scope layout changed the number of lines: one paragraph per line,
                # styled like the cell's first (item name) or second (detail) paragraph.
                old=parent['paragraphs'];rebuilt=[]
                for index,line in enumerate(lines):
                    template=copy.deepcopy(old[0 if index==0 else min(1,len(old)-1)])
                    style={k:v for k,v in (template.get('runs') or [{}])[0].items() if k!='text'}
                    template['text']=line;template['runs']=[dict(style,text=line)] if line else []
                    rebuilt.append(template)
                parent['paragraphs']=rebuilt
            elif 'paragraphs' in parent:
                offset=0
                for p in parent['paragraphs']:
                    old=p.get('text','');count=old.count('\n')+1
                    text='\n'.join(lines[offset:offset+count]);offset+=count
                    replace_paragraph(p,old,text)
            else:replace_paragraph(parent,change['text'],change['corrected'])
        if path==['subject']:snapshot['plant_name']=change['corrected']
        if path==['introduction']:snapshot['pe_passage_edited']=True
    def refresh(block):
        if 'rows' in block:
            block['text']='\n'.join('\t'.join(c['text'] for c in row['cells'] if c.get('vmerge')!='continue') for row in block['rows'])
            for row in block['rows']:
                for cell in row['cells']:
                    for nested in cell.get('tables',[]):refresh(nested)
    for block in snapshot.get('pe_vendor_document',{}).get('picked_blocks',[]):refresh(block)
    return len(selected)
