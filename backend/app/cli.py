"""Command-line tools for trying the pipeline on a PDF without the web app.

    uv run python -m app.cli pages  "path/to/drawings.pdf"
    uv run python -m app.cli takeoff "path/to/drawings.pdf" --pages 39,40,41 --out takeoff.csv

`pages` is free (no API call). `takeoff` sends the chosen pages to Claude and
costs API credits; it needs `ant auth login` or ANTHROPIC_API_KEY in .env.
"""
import argparse
import csv
import sys
from pathlib import Path

from app.services import finish_check
from app.services.cabinets import expand
from app.services.extraction import ExtractionError, draft_takeoff
from app.services.page_classifier import pick_with_sections, score_page
from app.services.pdf_pages import extract_pages, read_pages
from app.services.rules import Rules


def cmd_pages(path: Path) -> None:
    pages = read_pages(path.read_bytes())
    scores = [score_page(p.text, p.sheet_no) for p in pages]
    picks = pick_with_sections([p.text for p in pages], [s.score for s in scores])
    print(f"{path.name}: {len(pages)} pages")
    for p, s, k in zip(pages, scores, picks):
        if k or s.score >= 8 or not p.text_readable:
            flag = "MILLWORK" if k else ("UNREADABLE" if not p.text_readable else "")
            print(f"  page {p.page_no:>4}  sheet {p.sheet_no or '-':8} score {s.score:6}  {flag:10} {', '.join(s.reasons)[:90]}")
    print("Suggested pages:", ",".join(str(p.page_no) for p, k in zip(pages, picks) if k) or "none")


def cmd_takeoff(path: Path, page_list: str, out: Path, rules: Path | None, rule_file: Path | None = None) -> None:
    numbers = [int(x) for x in page_list.split(",") if x.strip()]
    sub = extract_pages(path.read_bytes(), numbers)
    labels = [f"{path.name} page {n}" for n in numbers]
    try:
        draft = draft_takeoff(sub, labels, rules.read_text() if rules else None)
    except ExtractionError as e:
        sys.exit(f"Error: {e}")
    with out.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig opens cleanly in Excel
        w = csv.writer(f)
        w.writerow(["area", "kind", "category", "finish_code", "description", "quantity", "unit",
                    "source_sheet", "source_page", "confidence", "notes"])
        for line in draft.lines:
            src = numbers[line.source_page - 1] if 1 <= line.source_page <= len(numbers) else ""
            w.writerow([line.area, line.kind, line.category, line.finish_code, line.description, line.quantity,
                        line.unit, line.source_sheet, src, line.confidence, line.notes])
        computed = expand(draft.cabinets, draft.supports, Rules.load(rule_file))
        for c in computed:
            w.writerow([c.area, "material", c.category, c.finish_code, c.description, c.quantity, c.unit,
                        c.source_sheet, "", c.confidence, f"from cabinet list: {c.notes}"])
    print(f"{len(draft.lines)} lines + {len(computed)} computed from {len(draft.cabinets)} cabinets "
          f"written to {out}")

    legend: dict[str, str] = {}
    for p in read_pages(path.read_bytes()):
        if p.page_no in numbers:
            legend.update(finish_check.parse_legend(p.text))
    issues = finish_check.check([(f"{l.area}: {l.description}", l.finish_code, l.description)
                                 for l in draft.lines], legend)
    if issues:
        print("\nFinish check:\n  " + "\n  ".join(f"{i.line_ref} -> {i.problem}" for i in issues))
    print("\nFinishes found:\n  " + "\n  ".join(draft.finishes))
    if draft.questions:
        print("\nQuestions for the estimator:\n  " + "\n  ".join(draft.questions))


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("pages", help="find the millwork pages in a PDF (free)")
    p1.add_argument("pdf", type=Path)
    p2 = sub.add_parser("takeoff", help="draft a takeoff from chosen pages with Claude (uses API credits)")
    p2.add_argument("pdf", type=Path)
    p2.add_argument("--pages", required=True, help="comma-separated page numbers, e.g. 39,40,41")
    p2.add_argument("--out", type=Path, default=Path("takeoff.csv"))
    p2.add_argument("--rules", type=Path, help="estimating rules file, e.g. ../docs/estimating_rules.md")
    p2.add_argument("--rule-file", type=Path, help="numeric rules (default ../docs/estimating_rules.toml)")
    args = parser.parse_args()
    if args.cmd == "pages":
        cmd_pages(args.pdf)
    else:
        cmd_takeoff(args.pdf, args.pages, args.out, args.rules, args.rule_file)


if __name__ == "__main__":
    main()
