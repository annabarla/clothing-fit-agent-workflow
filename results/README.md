# Evidence index

| Directory | Contents | Original generator / preparation |
| --- | --- | --- |
| final_experiment/ | Aggregate metrics, confusion, class metrics, baseline comparisons, separate computational agreement and known-plus-unknown resources | tools/score_combined_final.py, tools/score_final_experiment.py, fit_b/score.py and fit_b/recompute.py |
| engineering_validation/ | Same-six v1/v2 comparison; saved software-check receipts; numeric A2 diagnosis | tools/score_codex_diagnostic_v2.py, tools/diagnose_pilot_a2.py and named check scripts |
| data_preparation/ | Initial audit, preparation/split aggregates and validation coverage | src/01_audit_data.py, fit_b/data.py, tools/audit_validation_coverage.py |
| manual_review/ | Exact approved student field values and already revealed outcome/status projections | Original tools/build_student_manual_review_pack.py; student-approved CSV edits; documented public projection |

provenance/evidence_sources.json and publication_manifest.json record source/output hashes and transformations. Aggregate metrics and approved student field values were not rewritten or rescored. Packaging projects selected fields without releasing raw review strings, complete protected gold or per-card selection groups.

Software-check receipts are historical, not an additive count of independent tests. Current portable tests and clean-copy commands have separate receipts. New synthetic demo scores go to ignored results/local-* directories and must not be reported as observed model performance. Mechanical matching does not establish semantic interpretation.
