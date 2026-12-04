# clothing_metric: synthetic end-to-end software demonstration

All records are invented and explicitly marked synthetic. This example tests configurable columns, physical features, unit handling, separate role packets, quote resolution and post-freeze comparison. It is not a second real dataset or predictive benchmark.

From the repository root:

```sh
python3 -m portable_fit prepare --config examples/clothing_metric/config.json --input examples/clothing_metric/synthetic_reviews.jsonl --out artifacts/clothing_metric-v1
python3 -m portable_fit run --prepared artifacts/clothing_metric-v1 --backend fixture --out runs/clothing_metric-v1
python3 -m portable_fit score --prepared artifacts/clothing_metric-v1 --run runs/clothing_metric-v1 --out results/local-clothing_metric-v1
```

Use fresh output names on a repeat: completed folders are never overwritten. Fixture outputs are scripted Python, not A1/A2/A3 model responses. Native execution requires explicit authorisation and data-release reference; it was not run for this example.
