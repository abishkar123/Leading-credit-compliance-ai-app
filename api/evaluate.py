"""Run python -m api.evaluate evaluation/questions.json on a labelled local corpus."""

import json
import sys
from pathlib import Path
from statistics import mean

from api.search import search


def evaluate(items):
    ranks = []
    false_hits = []
    for item in items:
        hits = search(item["q"], item.get("lender"), item.get("doc_type"), 50).matches
        if item["source_file"] is None:
            false_hits.append(bool(hits))
            continue
        ranks.append(
            next(
                (
                    i
                    for i, h in enumerate(hits, 1)
                    if h.source_file == item["source_file"]
                    and h.page_start <= item["page"] <= h.page_end
                    and item["passage"] in h.content
                ),
                0,
            )
        )
    return dict(
        recall_at_10=mean(0 < r <= 10 for r in ranks),
        mrr_at_50=mean(1 / r if r else 0 for r in ranks),
        false_positive_rate=mean(false_hits),
    )


if __name__ == "__main__":
    items = json.loads(Path(sys.argv[1]).read_text())
    for group in ("calibration", "holdout"):
        print(group, evaluate([i for i in items if i["split"] == group]))
