# Provenance and version boundaries

The current publication_manifest.json inventories this delivery, excluding itself and local ignored execution folders. publication_manifest.v1.json preserves the earlier packaging inventory; it is historical, not the current hash authority. Derived copies explicitly retain source hashes and transformations. Original frozen artifacts remain local and unmodified.

The original source/prompt/schema copies preserve their relative layout. The previously documented SDK path substitution is the sole change to historical fit_b source; new generalisation work lives in portable_fit/, with its own version/configurations and no claimed new real-model performance.

- documentation_sources.json: byte-identical historical plans, issue logs, original dictionary and aggregate column audit.
- evidence_sources.json: approved aggregate projections and initial audit sources, made by tools/sync_public_evidence.py.
- figure_sources.json: figure inputs, generator and output hashes, made by tools/make_figures.py.
- clean_copy_checks.json: actual offline commands run from a temporary relocated copy.
- completion_checks.json: completed extension work, checks and preservation scope.
- packaging_checks.json: earlier static checks at initial packaging, retained as historical evidence.
- delivery_clarification_checks_v1.json: checks and file inventory for the 4 December 2026 documentation-only revision; records the earlier verified public commit, preserved reflection/results and pending upload of the revision.

The tools/build_delivery_copy.py script describes initial packaging only, not the subsequent extension. tools/refresh_public_manifest.py updates the current inventory after authorised changes; tools/check_delivery.py checks it without modifying files. Neither script is a model scorer or substitute for human review of public contents. No original gold or selection key is published.
