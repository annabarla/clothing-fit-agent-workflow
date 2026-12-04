"""Version the delivery manifest after authorised edits; never edits study sources."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def refresh():
    target=ROOT/'provenance/publication_manifest.json'
    old=json.loads(target.read_text())
    old_hashes={e['destination']:e for e in old['files']}
    previous=ROOT/'provenance/publication_manifest.v1.json'
    if not previous.exists():previous.write_bytes(target.read_bytes())
    entries=[]
    for p in sorted(ROOT.rglob('*')):
        if not p.is_file():continue
        rel=str(p.relative_to(ROOT))
        if rel=='provenance/publication_manifest.json' or any(n in p.relative_to(ROOT).parts for n in {'.git','.venv','__pycache__','artifacts','runs','node_modules'}) or rel.startswith('results/local-'):continue
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        e=dict(old_hashes.get(rel,{'destination':rel,'kind':'new delivery extension/documentation'}))
        if e.get('sha256') and e['sha256']!=h:
            e['previous_public_sha256']=e['sha256'];e['kind']='updated delivery documentation/tool; original source unchanged'
        e['sha256']=h;entries.append(e)
    approval_file=ROOT/'provenance/reflection_approval.json'
    approved=approval_file.exists() and json.loads(approval_file.read_text()).get('status')=='approved'
    status=('Source-linked delivery with offline-tested extension; reflection approved by student; publication pending'
            if approved else 'Source-linked delivery with offline-tested extension; student reflection/publication review pending')
    result={**{k:v for k,v in old.items() if k!='files'},'status':status,
            'delivery_version':'0.2.0','syntax_checks':'See packaging_checks.json and completion_checks.json',
            'new_runtime_model_calls':0,'files':entries}
    target.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print('Updated public manifest; original v1 manifest retained.')


if __name__=='__main__':refresh()
