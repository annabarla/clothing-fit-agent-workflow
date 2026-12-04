# Implementation decisions before final-test inference

Source design: `B_codex_handoff/architecture_B.md` and `config/project_B.json` in the handoff. No final-test inference has been run.

| Setting | Meaning / implemented interpretation |
| --- | --- |
| Architecture B | Exactly three separate inference contexts; A1/A2 thread concurrency, then A3; deterministic verifier outside the roles |
| Category / occasion | Exact `dress`; retain all occasions |
| Duplicates | SHA-256 of sorted-key compact UTF-8 complete JSON objects; first occurrence wins, before category filtering |
| Chronological fractions | Choose whole-date cumulative counts nearest 0.70 and 0.85, leaving three nonempty windows; never use fit labels to choose dates |
| New users | Exclude users seen in any earlier original window; training stays fixed as the only evidence pool |
| Date formats | Full/abbreviated English month date, ISO date and month/day/year; undated or unparseable rows quarantined locally |
| Missing identity / gold | Quarantine missing user/item/size and invalid target labels with reasons; invalid JSON objects are also quarantined |
| Height and weight | Feet/inches to cm, pounds to kg; finite positive values; unusual ranges 120–220 cm and 30–250 kg flag values without removing them |
| Size | Typed original JSON code, exact equality; no adjacent-size assumption |
| A1 scaling | Training IQR with linear interpolation; zero/undefined IQR removes that feature; both observed height and weight are still required; body type can remain usable if both numeric scales are unavailable |
| A1 distance | Weighted mean over available configured features; weights 1, nominal mismatch 1; k=8, usable at >=3 neighbours; 1/(1+distance); stable opaque reference ties |
| A1 validation | Exact references/counts/status; numeric support comparison tolerance 1e-9; invalid answers are logged and retried once, never silently replaced |
| A2 sampling | Independent of A1; latest eligible same-item/same-size reviews, stable reference tie, max 8; bounded 2,000/300 characters after token redaction |
| A2 semantics | Enums, full supplied-review coverage, references and Python character offsets checked; code counts distinct explicit applicable selected-size reviews, usable at >=2; semantic correctness is not certified |
| Text release | Original default disallows hosted release. Regex removes common email/URL/handle/phone tokens; it does not establish anonymity. Literal loopback endpoint is the default supported local route. Hosted route requires explicit authorization plus a compatible policy reference |
| A3 | No tools. Only validated outputs, permitted source context and exact cited sanitized spans. Neither usable branch requires abstention; one usable branch is allowed |
| Native tool protocol | Each A1/A2 uses one model request to select its sole tool and another to produce final JSON; repairs have no tools. This is five model calls per normal case, not three |
| Sampling / budgets | 6 validation pilot cases; up to 150 test cases sampled without replacement, seed 20261125. Pilot reservations carry into final total (1,000 calls / 1,000,000 tokens); configured output maximum 1,200 and input maximum 8,000 per call |
| Tokenizer requirement | Explicit tiktoken encoding matched to the chosen model; tokenizer-derived input estimate plus framing safety margin. Usage overruns poison the backend for remaining requests. Missing usage is logged as unavailable and the reservation is retained; no deterministic-output claim from temperature 0 |
| Backend | Explicit local or hosted OpenAI-compatible chat/completions HTTP endpoint with native tools and JSON-object output; unsupported sampling parameters become logged transport/protocol failures, never hidden fallbacks |
| Cache / versions | Per-run private cache keyed by role, model/settings, full prompt/config and exact allowed packet/bundle. Frozen prompts/config/data/code digests and selection saved before first call; directories never silently overwritten |
| Restart / interruption | Preparation, inference and scoring use distinct immutable version directories. Interrupted inference can be scored with unsaved scheduled predictions treated as errors. Automatic continuation/rerun of final-test cases is intentionally unavailable; a new experiment needs a documented protocol |
| Opaque references | HMAC-SHA256 with a local 32-byte key. Keep key for exact reference/ranking reproduction via prepare --reference-key. It is not a raw-ID hash intended for sharing |
| Baselines | Training majority; eligible item/size majority at >=3 records; A1 weighted vote if usable; latter two fall back to global training majority; ties small, fit, large |
| Metrics | All scheduled cases in denominator; three-label macro F1 includes abstention/error false negatives; zero predicted-class precision and zero-support F1 defined as 0; no answered-case accuracy if no answers |
| Separate recomputation | `fit_b/recompute.py` reads saved CSVs without importing scorer metric code; counts exact, rate tolerance 1e-12; also checks all baselines |

Offline code uses Python standard library. Workbook export uses the bundled Artifact Tool, with optional tokenizer only needed for actual model inference. Dependency availability and model access are separate from coding-assistant access. Existing audit artifacts were unavailable and are not credited as newly verified. Existing student notes are preserved and new entries attributed to the coding assistant.
