# Data dictionary — original dataset

Input: `data/raw/renttherunway_final_data.json`. It is JSON Lines: each line is a review record. It is not one JSON array. A person and a garment can appear in multiple records.

The original file remains intact. The schema and missingness were measured by `src/01_audit_data.py`; see `results/01_column_audit.csv`. Every record need not contain every key.

| Exact field | Meaning | Unit / format | Role in a before-rental prediction |
| --- | --- | --- | --- |
| `fit` | Renter's own assessment of the garment at the size rented | `small`, `fit`, `large` | Outcome to hide for target cases; keep gold answers separate |
| `user_id` | Dataset user identifier | String ID | Local grouping and split checks; never a body measure or raw prompt input |
| `bust size` | Self-reported bust band and cup | String, such as the example `34d` | Possible profile input after validated parsing; not a single linear measurement |
| `item_id` | Dataset garment identifier | String ID | Match the same garment in local code; use opaque internal references in model inputs |
| `weight` | Self-reported body weight | String in pounds (`lbs`) | Possible profile input after validated numeric conversion |
| `rating` | Post-rental overall rating, not the fit label | Numeric-looking string; some nulls | Exclude the target's rating; it is a post-rental outcome |
| `rented for` | Self-reported rental occasion | Categorical string | Optional context if the prospective user supplies it |
| `review_text` | Renter's written review | Free text | Exclude the target's own review; eligible historical reviews require de-identification before model use |
| `body type` | Self-reported body-shape category | Categorical string | Optional profile input, including explicit treatment of missingness |
| `review_summary` | Short review heading | Free text | Exclude the target's own heading; same privacy/availability rules as historical text |
| `category` | Garment category as recorded | Categorical string | Define analysis scope and possible garment context |
| `height` | Self-reported height | Feet and inches as text | Possible profile input after validated conversion |
| `size` | Size code attached to the rented garment | Integer dataset code | Essential garment/size context; retail mapping has not been verified |
| `age` | Self-reported age | Numeric-looking string, interpreted in years | Optional; usefulness for body similarity is not assumed |
| `review_date` | Date the review was posted | English month, day, year | Evidence-availability and split checks; not necessarily the rental date |

## Original label meanings

- `small`: the renter judged that garment at that selected size to be small.
- `fit`: the renter judged that garment at that selected size to fit.
- `large`: the renter judged that garment at that selected size to be large.

These are self-reports. If advice suggests sizing up or down, that is a direction inferred from the report, not an observed result for an alternative size.

## Category mapping status

`results/01_category_counts.csv` lists all observed category values. Categories such as `dress`, `gown`, `sheath` and `shift` occur separately. A strict `dress` filter must be described as such. A broader taxonomy is a future explicit mapping; values such as `for` or `print` require investigation rather than an invented garment meaning.

## Missingness and identifiers

An absent key, null or blank string is missing in the initial audit. No values have been imputed. Measurement plausibility, unit parsing and text redaction have not been validated. Raw IDs remain in the immutable input; use local grouping or protected mappings and avoid exporting raw records to a hosted model.
