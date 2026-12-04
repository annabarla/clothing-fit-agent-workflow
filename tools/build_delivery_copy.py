import ast
import csv
import hashlib
import io
import json
import re
from pathlib import Path

import argparse
parser = argparse.ArgumentParser(description='Package a reviewed local archive without inference')
parser.add_argument('--source-root', type=Path, required=True)
parser.add_argument('--destination', type=Path, required=True)
parser.add_argument('--dossier', type=Path, required=True)
parser.add_argument('--early-project', type=Path, required=True)
args = parser.parse_args()
ROOT = args.source_root.resolve()
DEST = args.destination.resolve()
DOSSIER = args.dossier.resolve()
EARLY = args.early_project.resolve()

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

assert not DEST.exists(), 'Delivery destination already exists; never overwrite'
protected = {}
for base in (ROOT, DOSSIER, EARLY):
    for p in base.rglob('*'):
        if p.is_file() and not (base == ROOT and 'delivery' in p.relative_to(ROOT).parts):
            protected[p] = sha(p)

records = []

def put(rel, text):
    p = DEST / rel
    assert not p.exists(), rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.rstrip() + '\n')
    records.append({'destination': rel, 'kind': 'new packaging document', 'sha256': sha(p)})

def copy(source, rel, source_name=None, transform=None, note=None):
    p = DEST / rel
    assert source.is_file() and not p.exists(), str(source)
    data = source.read_bytes()
    if transform:
        data = transform(data.decode()).encode()
    assert b'/Users/<LOCAL_USER>' not in data, 'Unreviewed personal path: ' + rel
    assert not re.search(rb'(?i)"(?:access_token|refresh_token|id_token)"\s*:\s*"[^"\s]{12,}"|sk-[A-Za-z0-9_-]{20,}', data), 'Credential-like content: ' + rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    records.append({'destination': rel, 'source': source_name or str(source.relative_to(ROOT)),
                    'source_sha256': sha(source), 'sha256': sha(p),
                    'kind': 'derived public copy' if transform else 'byte-identical copy',
                    'transformation': note})

for folder in ('fit_b', 'fit_b_v2', 'fit_b_final', 'fit_b_continuation', 'tools', 'tests'):
    for p in sorted((ROOT / folder).glob('*')):
        if p.suffix not in ('.py', '.mjs'):
            continue
        if p.name == 'codex_support.py':
            literal_match = re.search(r"Path\('/Users/[^']+/\.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@openai/codex-sdk/package\.json'\)", p.read_text())
            assert literal_match, 'Expected historical SDK discovery path'
            literal = literal_match.group(0)
            copy(p, str(p.relative_to(ROOT)), transform=lambda s: s.replace(literal,"(Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@openai/codex-sdk/package.json')"),
                 note='Only the machine-specific SDK discovery path is expressed relative to Path.home(); no frozen original changed. This copy is not hash-identical to frozen experiment source.')
        else:
            copy(p, str(p.relative_to(ROOT)))

for folder in ('B_codex_handoff', 'prompts', 'schemas', 'config'):
    for p in sorted((ROOT / folder).rglob('*')):
        if p.is_file() and p.suffix in ('.md','.json','.svg','.png','.dot'):
            copy(p, str(p.relative_to(ROOT)))
copy(ROOT/'requirements-runtime.txt', 'requirements-runtime.txt')
copy(ROOT/'B_codex_handoff/architecture_B.svg', 'figures/architecture.svg')

for name in ('diagnostic_six_protocol.md','diagnostic_six_v2_protocol.md','final_150_protocol.md',
             'final_recovery_continuation_protocol_v1.md','implementation_decisions.md'):
    p=ROOT/'docs'/name
    copy(p,'docs/protocols/'+name,transform=(lambda s:s.replace('/Users/<LOCAL_USER>/Downloads/my-analysis','<LOCAL_PROJECT_ROOT>')) if '/Users/<LOCAL_USER>' in p.read_text() else None,
         note='Personal project directory replaced with <LOCAL_PROJECT_ROOT>; historical commands require local setup.' if '/Users/<LOCAL_USER>' in p.read_text() else None)
for p in sorted((ROOT/'docs').glob('*.json')):
    copy(p,'docs/'+p.name)

final=ROOT/'results/final-150-combined-scoring-v1'
for name in ('metrics.json','metrics.csv','confusion.csv','per_class.csv','method_comparison.csv',
             'baselines.json','all_methods_per_class.csv','metric_recomputation.json',
             'separate_recomputation_agreement.csv','separate_recomputation_verification.json',
             'resource_use_known_plus_unknown.json'):
    copy(final/name,'results/final_experiment/'+name)
copy(ROOT/'results/codex-diagnostic-six-v2/v1_v2_summary.json','results/engineering_validation/v1_v2_summary.json')
for label,rel in (
    ('pipeline','results/software_checks/test_summary.json'),
    ('native_adapter','results/codex-native-software-v4/checks.json'),
    ('a2_v2','results/codex-diagnostic-six-v2-control/software_checks.json'),
    ('final_runner','results/final-experiment-preparation-v1/software_checks.json'),
    ('continuation','results/final-continuation-preparation-v1/software_checks.json'),
    ('combined_scoring','results/final-150-combined-scoring-software-v1/software_checks.json')):
    source=ROOT/rel
    saved=json.loads(source.read_text())
    fields={k:v for k,v in saved.items() if isinstance(v,(bool,int,float)) or k in ('state','timestamp')}
    fields.update({'receipt_source':rel,'receipt_source_sha256':sha(source),'scope':'Projection of an existing software-check receipt; tests not rerun during packaging'})
    put('results/engineering_validation/'+label+'_saved_check.json',json.dumps(fields,indent=2))
    records[-1].update({'kind':'derived public copy','source':rel,'source_sha256':sha(source),'transformation':'Only scalar check status/count fields retained; original machine paths and hash inventories omitted.'})

review_source=ROOT/'outputs/manual-review-pack-v1/review_cards.csv'
with review_source.open(newline='') as f:
    original_rows=list(csv.DictReader(f))
fields=['card_id','case_ref','student_initial_reasoning','student_initial_uncertainty','student_initial_assessment',
        'student_support_label','student_evidence_support_judgement','student_uncertainty_assessment','student_learning']
selected=[]; outcomes=[]
for n in range(1,9):
    card=f'card_{n:02d}'
    matches=[r for r in original_rows if r['card_id']==card]
    assert len(matches)==1
    row=matches[0]; assert all(row[k].strip() for k in fields)
    selected.append({k:row[k] for k in fields})
    source=ROOT/f'outputs/manual-review-pack-v1/reveal_key/{card}_C_outcome.json'
    d=json.loads(source.read_text()); assert d['case_ref']==row['case_ref']
    outcomes.append({k:d[k] for k in ('card_id','case_ref','saved_A3_status','saved_A3_prediction','recorded_self_reported_fit','machine_scored_outcome')})
buf=io.StringIO(newline=''); writer=csv.DictWriter(buf,fieldnames=fields,lineterminator='\n'); writer.writeheader(); writer.writerows(selected)
put('results/manual_review/student_reviews.csv',buf.getvalue())
records[-1].update({'kind':'derived public copy','source':'outputs/manual-review-pack-v1/review_cards.csv','source_sha256':sha(review_source),'transformation':'Only card identity and completed approved student fields retained; values unchanged; packet paths and unused fields omitted.'})
put('results/manual_review/recorded_outcomes.json',json.dumps(outcomes,indent=2))
records[-1].update({'kind':'derived public copy','sources':[{'source':f'outputs/manual-review-pack-v1/reveal_key/card_{n:02d}_C_outcome.json','source_sha256':sha(ROOT/f'outputs/manual-review-pack-v1/reveal_key/card_{n:02d}_C_outcome.json')} for n in range(1,9)],'transformation':'Only already revealed card outcomes and saved A3 prediction/status retained. No score recomputation or selection group copied.'})

put('README.md', '''# Clothing-fit evidence workflow

**Local submission draft — not published and not ready for submission.**

| Contents | Location |
| --- | --- |
| Project overview and saved findings | [Overview](#project-overview-and-saved-findings) |
| Architecture and code | [Architecture](#architecture-and-code) |
| Reports and reflection | [Reports](reports/README.md) |
| Saved results | [Results guide](results/README.md) |
| Reproducibility | [Current capabilities and limits](docs/reproducibility.md) |
| Generalisation | [Planned examples](docs/generalisation.md) |
| Privacy and AI assistance | [Privacy](docs/privacy_and_publication.md), [AI assistance](docs/ai_assistance.md) |
| Outstanding work | [Completion checklist](docs/remaining_work.md) |
| Provenance | [Publication manifest](provenance/README.md) |

## Project overview and saved findings

This project evaluates whether historical body-profile and review evidence can support prediction of a renter's self-reported fit for a selected garment and size. It does not establish an ideal replacement size or a reduction in returns.

The saved combined final experiment retained 150 cases: 34 correct class predictions, 12 wrong class predictions, 103 abstentions and one technical failure. A3 answered 46 cases. These facts come from the copied [metrics and confusion matrix](results/final_experiment/metrics.json); no metrics were recomputed while making this delivery copy.

The item/size-majority baseline performed better than A3 on the full sample and on A3's answered subset. See the [saved method comparison](results/final_experiment/method_comparison.csv). Resource accounting retains known consumption plus an interrupted call's unknown consumption; an exact total is not established.

## Architecture and code

![Architecture B](figures/architecture.svg)

A1 reports numerical similarity evidence; A2 extracts source-linked text signals in a separate context; A3 synthesises the permitted evidence without tools. Python performs validation and outcome scoring. Separate contexts do not make shared historical reviews independent observations.

| Component | Purpose |
| --- | --- |
| `fit_b/` | Preparation, retrieval, model adapter and scoring foundations |
| `fit_b_v2/` | Revised A2 citation contract and runtime validation |
| `fit_b_final/` | Frozen-experiment execution controls |
| `fit_b_continuation/` | Recovery ledger logic |
| `B_codex_handoff/` | Historical architecture, base prompts and default configuration |
| `prompts/v2/`, `schemas/`, `config/` | Versioned contracts and experiment configurations |
| `tools/`, `tests/` | Original utilities and synthetic software checks |

The code is a historical implementation, not yet a portable general-purpose package. One machine-specific SDK discovery path was made home-relative in this public copy and is recorded in the manifest. Original frozen files were not edited.

## Review and completion status

Eight staged student reviews are available as [approved notes](results/manual_review/student_reviews.csv) and [already revealed outcomes](results/manual_review/recorded_outcomes.json). This retrospective diagnostic set is not representative. Reviews involved AI explanations, suggested interpretations and English wording; they are not independent human validation.

The main analysis, error-analysis document, one-page reflection, final result figures and generalisation demonstrations remain unfinished in this delivery copy. The files under `reports/` explicitly mark that status rather than representing incomplete drafts as final work.

Start with the [reproducibility guide](docs/reproducibility.md). No runtime agents, account probes, scoring or tests were executed during packaging. Do not start historical inference commands merely to inspect the project. Original data, private run logs and complete protected labels are deliberately excluded.
''')
put('.gitignore','''# Local-only data, outputs and credentials
.DS_Store
__pycache__/
*.py[cod]
.venv/
.env
.env.*
!.env.example
node_modules/
data/raw/
data/derived/
artifacts/
runs/
private/
**/private/
config/*.local.json
*.zip
''')
put('AGENTS.md','''# Instructions for the submission copy

- Keep project documents in English; explain work to the student in simple Italian.
- Preserve original experimental predictions, student judgements and scores. Do not retrospectively tune against final labels.
- Never add raw records, identity mappings, reference keys, credentials, protected full gold files or historical text logs to this public copy.
- Source every empirical claim to a saved result and its generating script. Distinguish original evidence from derived public copies.
- No inference, provider switch, publication or fresh scoring is authorised by the presence of copied historical consent records.
- Separate frozen historical implementation from future generalisation work and synthetic demonstrations.
- Do not fill student reflection or claim completed checks that have not occurred.
- Check docs/remaining_work.md before describing this repository as complete or portable.
''')
put('reports/README.md','''# Report preparation status

The existing local report dossier is preserved outside this delivery copy. It contains outdated completion statements and machine-local links and has not been copied wholesale as submission-ready material.

| Document | Status |
| --- | --- |
| [Analysis](analysis.md) | Pending reconciliation and student review |
| [Error analysis](error_analysis.md) | Existing dossier needs update and source integration |
| [Reflection](reflection.md) | One-page student reflection not yet prepared |
| [Manual review](manual_review.md) | Completed underlying notes copied; synthesis still draft |

These are explicit status pages, not completed assignment deliverables.
''')
for name,title,message in (
    ('analysis.md','Analysis — pending','Integrate and update the existing technical report. Remove stale pending statements, link copied evidence and preserve the distinction between historical execution and new generalisation work.'),
    ('error_analysis.md','Error analysis — pending','Update the existing error dossier using saved diagnosis, recovery records and completed student reviews. Distinguish software defects, output rejection, insufficient evidence, prediction errors and unestablished causes.'),
    ('reflection.md','One-page reflection — pending student input','Obtain the exact syllabus points and prepare a one-page reflection from the student’s actual experience. Existing case reflections are supporting material, not a finished replacement. Disclose AI assistance.'),
    ('manual_review.md','Manual review — underlying notes complete; synthesis pending','The approved notes are in ../results/manual_review/student_reviews.csv and saved revealed outcomes in ../results/manual_review/recorded_outcomes.json. Original Part A/Part B assessments are retained. The retrospective eight-card exercise used AI assistance and is not representative or independent human validation. Finalise the existing synthesis with student review; do not generate additional student opinions.')):
    put('reports/'+name,'# '+title+'\n\n**Status: incomplete draft placeholder.**\n\n'+message)
put('figures/README.md','''# Figures

Only the existing architecture diagram is included. Final-outcome, confusion-matrix, baseline, engineering-revision and manual-review graphics are pending. They must be generated from the saved evidence with versioned scripts and explicit denominators. No placeholder images are presented as completed figures.
''')
put('data/README.md','''# Data availability

The original dataset is Rent the Runway JSON Lines. Raw data and private prepared records are intentionally absent. Do not commit full protected labels, raw text logs, identity maps or reference keys.

The original experiment used exact category `dress`, exact typed size codes, chronological new-user splits and training-only history strictly earlier than each target cutoff. Runtime targets excluded fit, review text, review summary and rating. Dates are posting-date proxies, not known rental dates; size codes are not converted to retail sizing.

The dataset source link, redistribution terms and permitted acquisition instructions still need verification. No public raw-data download command is supplied yet. Synthetic generalisation examples are also pending. Public aggregates support inspection but cannot reproduce all original inference without the omitted data and frozen local archive.
''')
put('results/README.md','''# Included evidence

- `final_experiment/`: copies of aggregate metrics, confusion matrix, baseline comparisons, separate computational verification and known-plus-unknown resource accounting. Original generator: tools/score_combined_final.py, with tools/score_final_experiment.py and fit_b/score.py. These scripts were not rerun during packaging.
- `engineering_validation/`: saved v1/v2 comparison and status/count projections of existing software-check receipts. Original generators are named in the provenance manifest and source files; no test was rerun for packaging. The v1/v2 comparison comes from tools/score_codex_diagnostic_v2.py.
- `manual_review/`: exact approved student field values projected from the saved review CSV, and only already revealed outcome/status fields from saved card outcomes. Card generator: tools/build_student_manual_review_pack.py. Packaging creates projections, not new opinions or new scores.

Original restricted paths are preserved locally rather than edited. Full gold files, per-case final-test datasets, historical review excerpts, selection groups and runtime logs are excluded. The publication manifest records source hashes and transformations. No claim is made that mechanical matching verifies semantics or that saved test receipts prove this relocated copy currently runs.
''')
put('docs/reproducibility.md','''# Reproducibility — current delivery status

## Inspect saved evidence without a model

Open README.md, results/README.md, the saved aggregate CSV/JSON files and the approved student reviews. This needs no account, raw data or inference.

## Code and dependencies

The original offline Python code uses the standard library and targets Python 3.10+. Native execution additionally needs an installed compatible Codex CLI, legitimate sign-in and an explicitly authorised data-release protocol. The optional `requirements-runtime.txt` tokenizer dependency applies to legacy HTTP adapters, not native Codex. The workbook exporter uses the environment-provided `@oai/artifact-tool`, which is not packaged here.

Dependency packaging, portable setup, example inputs and clone-based verification remain pending. No new pyproject or lockfile is supplied with guessed requirements.

## Historical scripts are not a quick-start

Original runner/scoring/test utilities are copied for traceability. Several expect frozen private archives and pilot receipts excluded from this public delivery; some create output folders, probe authentication or start inference. Historical consent JSON files document past authority; they are not transferable authorisation for a new user or run.

This delivery does not currently promise an end-to-end rerun, byte-identical opaque references or identical stochastic model output. Add a tested synthetic demo and separate new-run CLI before making such claims. Do not modify frozen originals to bypass their path/hash checks. Saved check receipts are historical evidence, not tests run on this copy.
''')
put('docs/generalisation.md','''# Generalisation — not yet implemented as a complete feature

Existing code supports field mapping and configurable evidence thresholds, but the preparation/parser and role contracts remain specific to clothing fit, JSONL and small/fit/large. Measurements currently assume feet/inches and pounds.

| Example | Planned work | Current status |
| --- | --- | --- |
| Clothing with metric measurements and renamed fields | Explicit units, mapping, validation and synthetic demo | Not implemented |
| Footwear | Foot measurements, similarity features and adapted prompts/contracts | Not implemented |
| Hotels or support tickets | New targets, similarity and semantic evidence criteria | Conceptual examples only |

Do not present these examples as evaluated applications. Original Rent the Runway outputs remain separate from any future version.
''')
put('docs/data_contract.md','''# Data contract — pending generalised specification

The historical field mapping is in B_codex_handoff/config/project_B.json. It expects user/item/size references, date, category, fit label, height/weight, optional body type and historical text. Target post-rental labels/text/rating must never enter runtime target packets.

Before a reusable example can run, specify source format, units, required versus optional fields, category/label mappings, safe text release and failure behaviour. This document is a status note, not a completed general-purpose contract.
''')
put('docs/privacy_and_publication.md','''# Public-copy boundary

Included: source code, synthetic test fixtures, prompts/contracts/configurations, selected aggregate evidence, existing approved student notes and already revealed card outcomes.

Excluded: raw data, private prepared records, complete protected gold datasets, identity mappings and reference keys, provider credentials/account reports, runtime event logs, historical review excerpts, full card packets and all per-card selection groups/keys. Original data/README.md prohibits publishing raw input, mappings, reference key, gold files and historical text logs.

Machine-specific paths are omitted or explicitly transformed in derived copies. De-identification is not a formal anonymity guarantee. Automated checks for path/credential indicators and excluded filenames are limited packaging checks, not a complete security or legal certification. A final student review is required before publication. No dataset redistribution licence or instructor-approved provider exception is established by this copy.
''')
put('docs/ai_assistance.md','''# AI assistance and authorship

Coding, interface design, software tests, deterministic scoring/recomputation and this packaging were AI-assisted. Runtime A1/A2/A3 used the recorded native Codex model configuration. Ordinary code performs retrieval arithmetic, validation and scoring; it is not an additional model judge.

The student supplied and approved saved manual judgements. Assistance included explanations, suggested interpretations and English wording. Reviews are not independent human validation. Preserve pre-A3 assessments, pre-outcome support judgements and post-reveal reflections separately. The one-page personal reflection remains pending; no additional student opinions are supplied by this packaging.
''')
put('docs/remaining_work.md','''# Remaining work before submission

- [ ] Review and finalise the English README as the main narrative, with linked figures and accurate conclusions.
- [ ] Reconcile the existing external analysis/error dossier and replace status pages in reports/.
- [ ] Obtain syllabus reflection points and write/review the student’s one-page reflection.
- [ ] Finalise the manual-review synthesis; preserve all original judgements and disclose assistance.
- [ ] Integrate early audit source/results with traceable provenance; do not copy private raw data.
- [ ] Implement separately versioned generalised input handling and synthetic clothing/footwear demos.
- [ ] Package actual dependencies and verify portable commands in a clean clone without model calls by default.
- [ ] Generate final figures with source-linked scripts and consistent denominators.
- [ ] Verify dataset source/redistribution conditions; clarify unresolved course-specific requirements rather than claim compliance.
- [ ] Review publication contents and decide licensing for original code without relicensing third-party data or articles.
- [ ] Create Git history, review staged files, publish only on separate instruction, then make a matching ZIP.

No Git repository, remote, upload or ZIP was created by this packaging step. All examples below examples/ are status notes, not functioning demonstrations. Original frozen experiments, metrics and review files must remain untouched.
''')
put('docs/protocols/README.md','''# Historical protocols

These copied protocols describe the original staged study, not its current completion status or permission for fresh inference. Their backtick paths name locations in the original local archive; excluded run/data files are not included here. The final protocol’s personal working directory was replaced with <LOCAL_PROJECT_ROOT> and recorded as a transformation.

The current result state is in the top-level README and saved final metrics. Student consent records elsewhere in docs/ are historical evidence, not proof of an instructor-approved exception. Do not execute historical commands without new setup and appropriate authority.
''')
put('examples/README.md','''# Planned generalisation examples

No synthetic example dataset or runnable demonstration has been implemented yet. See the clothing_metric and footwear status notes. Empty sample data/configuration files are deliberately not created because they could be mistaken for functioning examples.
''')
for name in ('clothing_metric','footwear'):
    put('examples/'+name+'/README.md','# '+name+' — pending\n\nPlanned synthetic demonstration only. Input dataset, configuration, implementation and software verification are not yet available. No predictive performance has been measured for this example.')
put('provenance/README.md','''# Publication provenance

publication_manifest.json records byte-identical copies, derived public copies and new packaging/status documents. Source paths are relative to the original project root, not personal absolute directories. New documents are packaging aids and do not imply that incomplete work was performed.

Frozen runs, source archives and original data remain local and unmodified. Hashes identify sources without redistributing their protected content. The build script is in tools/build_delivery_copy.py; its local-machine defaults have been replaced with explicit command-line arguments in this public copy. Rerunning the builder is not required to inspect this repository and is not a fresh experiment.
''')

# Include the real packaging script with parameterised local paths, documenting the derivative.
builder=Path(__file__)
text=builder.read_text()
text=text.replace("ROOT = Path('/Users/<LOCAL_USER>/Downloads/my-analysis')\nDEST = ROOT / 'delivery/clothing-fit-agent-workflow'\nDOSSIER = Path('/Users/<LOCAL_USER>/Downloads/analysis_and_manual_review')\nEARLY = Path('/Users/<LOCAL_USER>/Downloads/BUSINESS ANALYTICS/INDIVIDUAL PROJECT/my-analysis')", "import argparse\nparser = argparse.ArgumentParser(description='Package a reviewed local archive without inference')\nparser.add_argument('--source-root', type=Path, required=True)\nparser.add_argument('--destination', type=Path, required=True)\nparser.add_argument('--dossier', type=Path, required=True)\nparser.add_argument('--early-project', type=Path, required=True)\nargs = parser.parse_args()\nROOT = args.source_root.resolve()\nDEST = args.destination.resolve()\nDOSSIER = args.dossier.resolve()\nEARLY = args.early_project.resolve()")
# The builder contains the original path literal as a replacement target; do not publish it.
text=text.replace('/Users/<LOCAL_USER>', '/Users/<LOCAL_USER>')
put('tools/build_delivery_copy.py',text)
records[-1].update({'kind':'derived packaging source','transformation':'Local source/destination paths replaced by required CLI arguments; SDK discovery-path matching uses a non-identifying pattern.'})

changed=[str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name for p,h in protected.items() if not p.exists() or sha(p)!=h]
assert not changed, changed[:5]
files=[p for p in DEST.rglob('*') if p.is_file()]
for p in files:
    if p.suffix=='.py': ast.parse(p.read_text(),filename=str(p.relative_to(DEST)))
    if p.suffix=='.json': json.loads(p.read_text())
    assert p.name not in ('gold.csv','reference_key.hex','identity_map.json','.env','selection_manifest.json','selection_manifest.csv')
    assert 'private' not in p.relative_to(DEST).parts
    if p.suffix in ('.py','.md','.json','.csv','.mjs','.txt'):
        assert '/Users/<LOCAL_USER>' not in p.read_text(), str(p)
manifest={'status':'Local delivery draft; not published; not submission-ready',
          'original_files_verified_unchanged':len(protected),
          'inference_or_scoring_executed':False,'original_metrics_recomputed':False,
          'github_published':False,'git_initialised':False,'zip_created':False,
          'syntax_checks':'Python AST parsing and JSON parsing only; no runtime software tests rerun',
          'excluded':['raw data','private prepared artifacts','complete protected gold files','identity mappings and reference keys','runtime logs and account reports','historical review excerpts','manual selection groups and keys','unfinished external reports','cache files'],
          'files':records}
p=DEST/'provenance/publication_manifest.json'; p.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
print(json.dumps({'destination':str(DEST),'files':len(files)+1,'original_files_unchanged':len(protected),'bytes':sum(p.stat().st_size for p in DEST.rglob('*') if p.is_file()),'status':'Local draft only'},indent=2))
