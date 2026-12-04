"""Copy only explicitly approved aggregates from a local archive; never infer or score."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--initial-project',type=Path)
    a=p.parse_args();archive=a.archive.resolve();entries=[]
    def save(source,relative,keys=None):
        value=json.loads(source.read_text()) if keys else None
        content=(json.dumps({k:value[k] for k in keys},indent=2)+'\n').encode() if keys else source.read_bytes()
        if b'/Users/' in content or b'@gmail.' in content: raise ValueError('Personal path/contact indicator')
        dest=ROOT/relative;dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists() and dest.read_bytes()!=content: raise ValueError('Existing public output differs: '+relative)
        dest.write_bytes(content)
        entries.append({'destination':relative,'source':str(source.relative_to(archive)) if source.is_relative_to(archive) else 'initial-project/'+source.name,
                        'source_sha256':sha(source),'sha256':sha(dest),'transformation':'Selected aggregate fields only' if keys else 'Byte-identical copy'})
    save(archive/'artifacts/prepared-v1/manifest.json','results/data_preparation/preparation_summary.json',
         ['source_sha256','config_sha256','counts','measurement_counts','split','training_scales','duplicate_rule','date_limitation'])
    save(archive/'results/validation-coverage-v1/counts.json','results/data_preparation/validation_coverage.json',
         ['denominator','unit','counts','percentages','A2_interpretation_performed','model_calls'])
    source=archive/'results/codex-diagnostic-diagnosis-v1/rejected_a2_diagnosis.json'
    allowed=['case_number','schema_pass','case_bundle_review_references_pass','spans','matching_spans',
             'all_contract_checks_pass','output_tokens_including_reasoning','reasoning_tokens_subset',
             'threshold','excess','semantic_correctness_assessed']
    projection=[{k:row[k] for k in allowed} for row in json.loads(source.read_text())]
    dest=ROOT/'results/engineering_validation/a2_diagnosis_summary.json'
    content=(json.dumps(projection,indent=2)+'\n').encode()
    if dest.exists() and dest.read_bytes()!=content: raise ValueError('Public diagnosis differs')
    dest.write_bytes(content)
    entries.append({'destination':str(dest.relative_to(ROOT)),'source':str(source.relative_to(archive)),
                    'source_sha256':sha(source),'sha256':sha(dest),'transformation':'Only numeric/boolean diagnosis fields; no review strings, context IDs or role outputs'})
    if a.initial_project:
        initial=a.initial_project.resolve()
        for name in ['01_audit_data.py','02_verify_audit.py']:
            save(initial/'src'/name,'src/'+name)
        save(initial/'results/01_audit_summary.json','results/data_preparation/initial_audit.json',
             ['rows','columns','unique_users','unique_items','raw_bytes','sha256_before','sha256_after','exact_duplicate_rows_beyond_first','fit_counts','rows_removed'])
    dest=ROOT/'provenance/evidence_sources.json'
    dest.write_text(json.dumps({'generator':'tools/sync_public_evidence.py','generator_sha256':sha(Path(__file__)),
                               'inference':False,'original_metrics_recomputed':False,'files':entries},indent=2)+'\n')
    print('Copied public aggregate evidence; no original changed.')


if __name__=='__main__':main()
