"""Summarise saved review outcomes without inference or metric rescoring."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "outputs/manual-review-pack-v1"
OUT = ROOT / "results/manual-review-summary-v1/summary.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    index = PACK / "review_cards.csv"
    with index.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    cards = []
    sources = {str(index.relative_to(ROOT)): digest(index)}
    for number in range(1, 9):
        card = f"card_{number:02d}"
        matches = [row for row in rows if row["card_id"] == card]
        assert len(matches) == 1, card
        row = matches[0]
        path = PACK / "reveal_key" / f"{card}_C_outcome.json"
        saved = json.loads(path.read_text())
        assert saved["card_id"] == card and saved["case_ref"] == row["case_ref"]
        sources[str(path.relative_to(ROOT))] = digest(path)
        fields = ["student_initial_reasoning", "student_initial_uncertainty",
                  "student_initial_assessment", "student_support_label",
                  "student_evidence_support_judgement", "student_uncertainty_assessment",
                  "student_learning"]
        assert all(row[field].strip() for field in fields), card
        cards.append({"card_id": card, "case_ref": row["case_ref"],
                      "status": saved["saved_A3_status"],
                      "prediction": saved["saved_A3_prediction"],
                      "actual": saved["recorded_self_reported_fit"],
                      "machine_scored_outcome": saved["machine_scored_outcome"],
                      "student_support_label": row["student_support_label"],
                      "student_field_sha256": {
                          field: hashlib.sha256(row[field].encode()).hexdigest()
                          for field in fields}})
    assert len({card["case_ref"] for card in cards}) == 8
    counts = dict(Counter(card["machine_scored_outcome"] for card in cards))
    result = {"generator": "tools/build_manual_review_summary.py",
              "generator_sha256": digest(Path(__file__)),
              "scope": "Eight saved diagnostic reviews only; no original metrics rescored",
              "source_sha256": sources, "cards": cards, "counts": counts,
              "groups": {category: [card["card_id"] for card in cards
                                    if card["machine_scored_outcome"] == category]
                         for category in counts}}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        assert json.loads(OUT.read_text()) == result, "Existing summary differs; do not overwrite"
    else:
        OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"output": str(OUT), "counts": counts}))


if __name__ == "__main__":
    main()
