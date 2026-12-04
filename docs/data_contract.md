# Portable-fit v0.2 data contract

## Source

A configuration declares JSONL or CSV and maps `user`, `item`, `size`, `date`, `label`, `category`, `review` and `summary` to columns. Core column mappings must be distinct, preventing outcome values from masquerading as size or identity. Categories and input label mappings are explicit; canonical labels remain small/fit/large. Date values are ISO YYYY-MM-DD. Unknown labels, dates or missing identity/size are quarantined with counts. Exact duplicate complete records are removed before splitting. Missing profile features are retained and flagged.

Features have a unique name, source column, positive weight and `numeric` or `categorical` kind. Profile columns cannot point to identity, outcome, review or rating fields. Numeric units must be explicit: cm, mm, kg, lb or feet/inches; supported conversions are declared in code. Physical measurements must be finite/positive. Categorical values require an explicit approved vocabulary; unrecognised values become missing. See the [clothing config](../examples/clothing_metric/config.json) and [footwear config](../examples/footwear/config.json).

## Preparation and evidence

Whole-date chronological windows exclude users observed in previous windows. Training-only IQR scales numeric features; a missing/zero scale is unavailable, not divided by zero. Required comparison features must be available; optional missing features are excluded from the distance denominator. Eligible history matches exact item and typed size and is strictly earlier than the target cutoff. Ties use opaque review references.

Requests contain only opaque case/item references, size, cutoff and approved profile/flags. Target label/text/summary/rating stay outside role packets. A2 historical records contain profiles, sanitised text and truncation flags, not structured fit/rating. The controlled vocabulary is minimisation, not a formal anonymity proof. Required data-release authorisation is separate from authentication.

## Outputs, limits and failure

A1 copies computed counts/support/references exactly. A2 cites review reference, source field and exact quote; code rejects absent/ambiguous matches and computes offsets without altering raw output. Qualifying text signals require explicit direction, selected-size context, supported applicability and a valid quote. These checks do not certify semantic interpretations.

A3 returns a permitted class or null abstention, with known references and limitations. No usable branch requires abstention, but usable evidence does not force an answer. One native run starts at most three role turns, with no retry. Payload/time/tool controls are application controls; output 1,200/2,400 and total 20,000 token thresholds are observed after responses, not hard generation caps. Unknown consumption remains unknown. Existing outputs cannot be overwritten.

The output freeze is checked before the separate scorer opens gold. Real-data keys/mappings and prepared history remain private. Synthetic examples use reproducible public fixture identifiers and are labelled artificial.
