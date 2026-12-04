"""Configuration-driven fit preparation/retrieval, with no inference or gold feedback."""
import csv
import hashlib
import hmac
import json
import math
import re
import secrets
from pathlib import Path
from fit_b.data import split_records, quantile
from fit_b.deidentify import minimize_text, text_release_errors

LABELS = ('small', 'fit', 'large')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def fresh(path):
    path = Path(path)
    if path.exists():
        raise ValueError('Output exists; choose a fresh version, never overwrite a run')
    path.mkdir(parents=True)
    return path


def load_config(path):
    c = read(path)
    assert c['version'] == 'portable-fit-0.2'
    assert c['format'] in ('jsonl', 'csv')
    assert c['features'] and all(re.fullmatch(r'[a-z][a-z0-9_]*', n) for n in c['features'])
    assert 0 < c['split']['train_cumulative_fraction'] < c['split']['validation_cumulative_fraction'] < 1
    assert 0 < c['retrieval']['minimum_neighbours'] <= c['retrieval']['k']
    assert c['retrieval']['minimum_text_signals'] >= 1 and c['retrieval']['max_reviews'] >= 1
    assert c['retrieval']['max_characters'] >= 1
    assert c['category_values'] and set(c['labels'].values()) == set(LABELS)
    assert all(f['weight'] > 0 and f['kind'] in ('numeric', 'categorical') for f in c['features'].values())
    assert any(f['kind'] == 'numeric' and f.get('required_for_similarity') for f in c['features'].values())
    for f in c['features'].values():
        if f['kind'] == 'numeric':
            assert (f['unit'], f['canonical_unit']) in {('cm','cm'),('mm','mm'),('mm','cm'),('cm','mm'),('kg','kg'),('lb','kg'),('ft_in','cm')}
    assert set(('user','item','size','date','label','category','review','summary')) <= set(c['columns'])
    assert len(set(c['columns'].values()))==len(c['columns']), 'Core column mappings must be distinct; outcome cannot masquerade as size or identity'
    forbidden_columns=set(c['columns'].values())|{'rating','review_text','review_summary','fit'}
    assert all(f['column'] not in forbidden_columns for f in c['features'].values()), 'Hidden/identity field cannot be a profile feature'
    for f in c['features'].values():
        if f['kind']=='categorical':
            assert f.get('allowed_values') and all(isinstance(v,str) and re.fullmatch(r'[A-Za-z &-]{1,40}',v) for v in f['allowed_values'])
    return c


def numeric(value, unit, canonical_unit):
    if value is None or str(value).strip().lower() in ('','none','null','nan','n/a'):
        return None, 'missing'
    try:
        if unit == 'ft_in':
            m = re.fullmatch(r"(\d+)\s*'\s*(\d+(?:\.\d+)?)\s*\"?", str(value).strip())
            if not m or float(m[2]) >= 12: raise ValueError()
            n = (float(m[1])*12 + float(m[2]))*2.54
        else:
            n = float(value)
            n *= {('mm','cm'): .1, ('cm','mm'): 10, ('lb','kg'): .45359237}.get((unit,canonical_unit),1)
        if not math.isfinite(n) or n <= 0: raise ValueError()
        return n, 'valid'
    except (ValueError,TypeError):
        return None, 'parse_error'


def prepare(config_path, source, out):
    c = load_config(config_path); source = Path(source)
    raw_bytes = source.read_bytes()
    if c['format'] == 'jsonl':
        raw_rows = [json.loads(line) for line in raw_bytes.decode('utf-8-sig').splitlines() if line.strip()]
    else:
        raw_rows = list(csv.DictReader(raw_bytes.decode('utf-8-sig').splitlines()))
    if c.get('synthetic') and any(not (r.get('synthetic_record') is True or (c['format']=='csv' and str(r.get('synthetic_record')).lower()=='true')) for r in raw_rows):
        raise ValueError('Synthetic configuration requires every row to assert synthetic_record=true')
    key = b'SYNTHETIC-DEMO-NOT-A-PRIVACY-SECRET' if c.get('synthetic') else secrets.token_bytes(32)
    ref = lambda prefix, x: prefix+'_'+hmac.new(key,canonical(x).encode(),'sha256').hexdigest()[:24]
    counts = {'input':len(raw_rows), 'duplicates_removed':0,'outside_category':0,'quarantined':0}
    rows=[]; seen=set(); cols=c['columns']
    for r in raw_rows:
        assert isinstance(r,dict)
        fp=digest(r)
        if fp in seen: counts['duplicates_removed']+=1; continue
        seen.add(fp)
        if r.get(cols['category']) not in c['category_values']:
            counts['outside_category']+=1; continue
        try:
            from datetime import date
            day=date.fromisoformat(str(r[cols['date']])).isoformat()
            label=c['labels'][str(r[cols['label']])]
            assert all(r.get(cols[n]) is not None and str(r[cols[n]]).strip() for n in ('user','item','size'))
        except (ValueError,KeyError,AssertionError):
            counts['quarantined']+=1; continue
        profile={}; flags={}
        for n,f in c['features'].items():
            v=r.get(f['column'])
            if f['kind']=='numeric': profile[n],flags[n]=numeric(v,f['unit'],f['canonical_unit'])
            else:
                profile[n]=str(v).strip() if v is not None and str(v).strip() in f['allowed_values'] else None
                flags[n]='missing' if profile[n] is None else 'valid'
        rows.append({'case_ref':ref('case',fp),'review_ref':ref('review',fp),
                     'user_ref':ref('user',r[cols['user']]),'item_ref':ref('item',r[cols['item']]),
                     'size_code':r[cols['size']],'date':day,'profile':profile,'feature_flags':flags,
                     'label':label,'review_text':str(r.get(cols['review']) or ''),
                     'review_summary':str(r.get(cols['summary']) or '')})
    splits,split=split_records(rows,c['split'])
    scales={}
    for n,f in c['features'].items():
        if f['kind']=='numeric':
            vals=[r['profile'][n] for r in splits['train'] if r['profile'][n] is not None]
            q1,q3=quantile(vals,.25),quantile(vals,.75)
            scales[n]=(q3-q1) if q1 is not None and q3>q1 else None
    out=fresh(out); private=out/'private'; private.mkdir(); private.chmod(0o700)
    if not c.get('synthetic'): (private/'reference_key.hex').write_text(key.hex())
    write(out/'config.json',c)
    write(private/'history.json',splits['train'])
    for split_name in ('validation','test'):
        write(out/(split_name+'_requests.json'),[
            {'case_ref':r['case_ref'],'target':{k:r[k] for k in ('item_ref','size_code','date','profile','feature_flags')}}
            for r in splits[split_name]])
        write(private/(split_name+'_gold.json'),{r['case_ref']:r['label'] for r in splits[split_name]})
    manifest={'version':'portable-fit-0.2','source_sha256':hashlib.sha256(raw_bytes).hexdigest(),
              'config_sha256':digest(c),'synthetic':bool(c.get('synthetic')),'counts':counts,
              'split':split,'training_scales':scales,
              'limitation':'Posting dates proxy availability; exact typed size equality; missing profiles retained.'}
    manifest['files_sha256']={str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()}
    write(out/'manifest.json',manifest)
    assert source.read_bytes()==raw_bytes
    return manifest


def verify_prepared(prepared):
    prepared=Path(prepared); m=read(prepared/'manifest.json')
    for rel,h in m['files_sha256'].items():
        # Gold is not opened, even for integrity hashing, on the inference path.
        if rel.endswith('_gold.json') or rel.endswith('reference_key.hex'):
            continue
        if hashlib.sha256((prepared/rel).read_bytes()).hexdigest()!=h:
            raise ValueError('Prepared input changed: '+rel)
    return m


def bundles(case, history, c, scales):
    t=case['target']; eligible=[r for r in history if r['item_ref']==t['item_ref'] and type(r['size_code']) is type(t['size_code']) and r['size_code']==t['size_code'] and r['date']<t['date']]
    ranked=[]
    required=[n for n,f in c['features'].items() if f.get('required_for_similarity')]
    for r in eligible:
        if any(t['profile'][n] is None or r['profile'][n] is None or (c['features'][n]['kind']=='numeric' and not scales.get(n)) for n in required): continue
        terms=[]
        for n,f in c['features'].items():
            a,b=t['profile'][n],r['profile'][n]
            if a is None or b is None: continue
            if f['kind']=='numeric':
                if not scales.get(n): continue
                delta=abs(a-b)/scales[n]
            else: delta=float(a!=b)
            terms.append((delta,f['weight']))
        if terms:
            distance=sum(d*w for d,w in terms)/sum(w for _,w in terms)
            ranked.append((distance,r['review_ref'],r))
    ranked.sort(key=lambda x:(x[0],x[1])); neighbours=ranked[:c['retrieval']['k']]
    counts={l:sum(r['label']==l for _,_,r in neighbours) for l in LABELS}
    total=sum(1/(1+d) for d,_,_ in neighbours)
    support={l:sum(1/(1+d) for d,_,r in neighbours if r['label']==l)/total if total else 0 for l in LABELS}
    a1={'case_ref':case['case_ref'],'candidate_count':len(eligible),'neighbour_count':len(neighbours),
        'neighbour_refs':[r['review_ref'] for _,_,r in neighbours], 'label_counts':counts,'weighted_support':support,
        'usable':len(neighbours)>=c['retrieval']['minimum_neighbours'],
        'comparisons':[{'review_ref':r['review_ref'],'profile':r['profile'],'distance':d,'reported_fit':r['label']} for d,_,r in neighbours]}
    a2={'case_ref':case['case_ref'],'records':[]}
    candidates=sorted([r for r in eligible if r['review_text'].strip() or r['review_summary'].strip()],key=lambda r:(-int(r['date'].replace('-','')),r['review_ref']))[:c['retrieval']['max_reviews']]
    for r in candidates:
        text={}; flags={}
        for field in ('review_text','review_summary'):
            text[field],_=minimize_text(r[field][:c['retrieval']['max_characters']])
            flags[field]=len(r[field])>c['retrieval']['max_characters']
        a2['records'].append({'review_ref':r['review_ref'],'profile':r['profile'],'size_code':r['size_code'],**text,'truncated':flags})
    if text_release_errors(a2): raise ValueError('Sanitised text release gate failed')
    return a1,a2
