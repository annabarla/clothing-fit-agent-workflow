"""Read-only public delivery checks. No process, provider, scoring or metrics writes."""
import ast
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

ROOT=Path(__file__).resolve().parents[1]
SKIP={'.git','.venv','__pycache__','artifacts','runs','node_modules'}


def files():
    return [p for p in ROOT.rglob('*') if p.is_file() and not any(x in SKIP for x in p.relative_to(ROOT).parts) and not str(p.relative_to(ROOT)).startswith('results/local-')]


def anchor(title):
    return re.sub(r'[^\w\- ]','',title.lower()).replace(' ','-')


def check():
    errors=[];paths=files()
    for p in paths:
        rel=str(p.relative_to(ROOT))
        if p.name in {'.env','gold.csv','reference_key.hex','identity_map.json','events.jsonl','selection_manifest.csv','selection_manifest.json'} or 'private' in p.relative_to(ROOT).parts:
            errors.append('Excluded artifact: '+rel)
        if p.suffix=='.py':
            try:ast.parse(p.read_text(),filename=rel)
            except SyntaxError:errors.append('Python syntax: '+rel)
        if p.suffix=='.json':
            try:json.loads(p.read_text())
            except ValueError:errors.append('JSON: '+rel)
        if p.suffix in {'.py','.md','.json','.jsonl','.csv','.txt','.mjs'}:
            text=p.read_text()
            if re.search(r'/Users/[A-Za-z0-9._-]+/',text):errors.append('Personal absolute path: '+rel)
            if re.search(r'(?:sk-[A-Za-z0-9_-]{20,}|Bearer\s+[A-Za-z0-9._~-]{20,}|"(?:access_token|refresh_token|id_token)"\s*:\s*"[^"\s]{12,}")',text):errors.append('Credential-like value: '+rel)
    # Historical handoff documentation deliberately retains original archive paths.
    # Check every navigation link in current reports/docs/examples rather than reinterpret those historical documents.
    docs=[ROOT/'README.md',ROOT/'data/README.md',ROOT/'results/README.md',ROOT/'figures/README.md',ROOT/'provenance/README.md']
    docs+=list((ROOT/'reports').glob('*.md'))+list((ROOT/'examples').rglob('*.md'))
    docs += [p for p in (ROOT/'docs').glob('*.md')]
    for p in docs:
        text=p.read_text()
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',text):
            if target.startswith(('https://','http://','mailto:')):continue
            path,_,frag=unquote(target).partition('#')
            dest=(p.parent/path).resolve() if path else p
            if not dest.is_relative_to(ROOT) or not dest.exists():errors.append('Broken/internal-escape link: '+str(p.relative_to(ROOT))+' -> '+target)
            elif frag and dest.suffix=='.md':
                anchors={anchor(s.lstrip('#').strip()) for s in dest.read_text().splitlines() if s.startswith('#')}
                if frag not in anchors:errors.append('Unknown anchor: '+target)
    manifest=json.loads((ROOT/'provenance/publication_manifest.json').read_text())
    for e in manifest['files']:
        p=ROOT/e['destination']
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=e['sha256']:errors.append('Manifest hash: '+e['destination'])
    for name in ['evidence_sources.json','figure_sources.json']:
        m=json.loads((ROOT/'provenance'/name).read_text())
        if name=='evidence_sources.json':
            for e in m['files']:
                if hashlib.sha256((ROOT/e['destination']).read_bytes()).hexdigest()!=e['sha256']:errors.append('Evidence projection changed')
        else:
            for rel,h in m['source_sha256'].items():
                if hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()!=h:errors.append('Figure source changed: '+rel)
            for name,h in m['figures'].items():
                if hashlib.sha256((ROOT/'figures'/name).read_bytes()).hexdigest()!=h:errors.append('Figure output changed: '+name)
            if hashlib.sha256((ROOT/m['generator']).read_bytes()).hexdigest()!=m['generator_sha256']:errors.append('Figure generator changed')
    with (ROOT/'results/manual_review/student_reviews.csv').open(newline='') as f: rows=list(csv.DictReader(f))
    assert len(rows)==8 and len({r['case_ref'] for r in rows})==8
    result={'passed':not errors,'files_checked':len(paths),'errors':errors,'model_calls':0,'original_metrics_recomputed':False,
            'limits':'Limited static checks; no complete security/legal certification or live backend validation.'}
    print(json.dumps(result,indent=2))
    if errors: raise SystemExit(1)
    return result


if __name__=='__main__':check()
