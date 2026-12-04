# footwear: synthetic end-to-end software demonstration

All records are invented and explicitly marked synthetic. This example tests configurable columns, physical features, unit handling, separate role packets, quote resolution and post-freeze comparison. It is not a second real dataset or predictive benchmark.

From the repository root:

```sh
python3 -m portable_fit prepare --config examples/footwear/config.json --input examples/footwear/synthetic_reviews.jsonl --out artifacts/footwear-v1
python3 -m portable_fit run --prepared artifacts/footwear-v1 --backend fixture --out runs/footwear-v1
python3 -m portable_fit score --prepared artifacts/footwear-v1 --run runs/footwear-v1 --out results/local-footwear-v1
```

Use fresh output names on a repeat: completed folders are never overwritten. Fixture outputs are scripted Python, not A1/A2/A3 model responses. Native execution requires explicit authorisation and data-release reference; it was not run for this example.
