"""Score the millwork page finder against past bids.

    SAMPLES_DIR=/path/to/unzipped/projects uv run python ../evals/run_page_finding.py

Recall (finding every page the estimator used) matters most: a missed page means
missed scope. Extra picks only cost the estimator a glance.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services.page_classifier import pick_with_sections, score_page  # noqa: E402
from app.services.pdf_pages import read_pages  # noqa: E402


def main() -> int:
    root = Path(os.environ.get("SAMPLES_DIR", "."))
    cases = json.loads((Path(__file__).parent / "page_finding_cases.json").read_text())["cases"]
    all_ok = True
    for case in cases:
        path = root / case["file"]
        if not path.exists():
            print(f"SKIP  {case['name']}: {path} not found")
            continue
        pages = read_pages(path.read_bytes())
        scores = [score_page(p.text, p.sheet_no).score for p in pages]
        picked = {p.page_no for p, k in zip(pages, pick_with_sections([p.text for p in pages], scores)) if k}
        must, may = set(case["must_find"]), set(case["may_find"])
        missed = sorted(must - picked)
        noise = sorted(picked - must - may)
        unreadable = [p.page_no for p in pages if not p.text_readable]
        ok = not missed
        all_ok &= ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['name']}: {len(pages)} pages, picked {len(picked)}, "
              f"missed {missed or 'none'}, extra {noise or 'none'}"
              + (f", unreadable text on {len(unreadable)} pages" if unreadable else ""))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
