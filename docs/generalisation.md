# Generalisation: an explicit, bounded claim

## Evaluated study versus reusable implementation

The original experiment evaluated Rent the Runway with frozen v2 inference policies. The new `portable_fit/` implementation is separately versioned 0.2.0 and does not alter that experiment. It generalises the *workflow contract* for selected-size fit data; it does not demonstrate predictive transfer to another real dataset.

The reusable steps are: configure columns/physical features and units; normalise and split without leaking users; retrieve eligible training evidence; create separate A1/A2 packets; validate model/fixture outputs; resolve unique exact citations in code; pass validated outputs to A3; freeze; and compare with protected labels using a separate command. Runtime gold files are not opened even for hashing. Raw outputs and code-derived offsets are saved separately.

## Implemented examples

- [Metric clothing](../examples/clothing_metric/README.md): renamed fields; stature in cm, mass in kg and body-type categories.
- [Footwear](../examples/footwear/README.md): length/width in mm and a categorical arch profile, without relabelling them as height/weight.

Both have explicit synthetic records and complete software demonstrations. The fixture uses fixed phrase rules and a scripted similarity vote; it is not an LLM and has no inference tokens. Passing those demonstrations establishes wiring and safeguards, not semantic validity or accuracy in another population.

## Native interface

A single-case native path reuses the historical Codex adapter, with fresh ephemeral contexts, bounded dynamic evidence tools for A1/A2 and no tools for A3. It requires explicit case reference, model ID, operator inference authorisation and data-release reference. No API billing fallback is enabled. There are no repairs or correctness-driven retries in this new version. A failed/unknown-consumption attempt stops rather than automatically resuming.

This path is implemented but not exercised with the new prompts/domains. Its live backend/model compatibility must be checked before fresh authority is used. It is not claimed to reproduce the original policy exactly. The new scope is one case per run; a general-purpose batch recovery runner is not supplied.

## Boundaries

CSV/JSONL and configured units are supported; CSV sizes remain strings while JSONL retains types. No retail conversion, unit inference or unlabelled feature substitution is performed. Target dates are ISO format. Existing clothing heuristics are not universal semantic ground truth for shoes. Similarity thresholds, feature weights and applicability must be justified on suitable development data for any real application.

Hotels and support tickets illustrate a transferable architecture, not implemented objectives. They require new labels, role contracts, relevance rules and verification data. No claim is made that arbitrary data can be handled without a valid contract.
