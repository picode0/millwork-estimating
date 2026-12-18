# Millwork Estimating

Estimating, stock and project management for a millwork shop.

- **Phase 0 (done):** database, API skeleton, material catalog with supplier prices.
- **Phase 1, part 1:** upload drawings and spec books, find the millwork pages, draft a takeoff with Claude,
  and price it with % or flat markups, margin and discount.
- **Phase 1, part 2 (this):** Claude lists cabinets and the program computes laminate, carcass sheets and
  hardware from your rules; a finish check against the drawings' legend; alternates; the bid PDF.

See the development guide for the full plan (Phases 0 to 5) and the LLM/MCP learning path.

## What is here

| Path | What it is |
| --- | --- |
| `docker-compose.yml` | PostgreSQL 16 (with pgvector), Redis, MinIO (S3-compatible file storage) |
| `backend/app/models/` | Database tables: catalog and prices, `project`, `document`/`doc_page`, `estimate`/`estimate_line` |
| `backend/app/services/pdf_pages.py`, `page_classifier.py` | Read PDFs page by page, repair garbled text, score pages for millwork |
| `backend/app/services/extraction.py` | The Claude call that drafts takeoff lines (structured output) |
| `backend/app/services/pricing.py` | Totals, overhead, margin or flat profit, discount |
| `backend/app/cli.py` | Command-line tools: `pages` and `takeoff` |
| `evals/` | Accuracy checks against past bids (PDFs not included) |
| `backend/app/units.py` | The one place where units are converted (board feet, sheets, waste) |
| `backend/app/services/importer.py` | Imports the catalog and supplier price lists from CSV or Excel |
| `backend/app/api/` | REST endpoints for materials, prices and projects |
| `backend/alembic/` | Database migrations |
| `backend/tests/` | Tests (run on SQLite, no Docker needed) |
| `data/seed/` | Catalog and price templates, plus sample rows with made-up prices |
| `docs/` | Your Phase 0 homework: estimating rules and test-project checklist |

## Setup on Windows

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/), [Git](https://git-scm.com/download/win),
   and [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python package manager; it installs Python for you):
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
2. Start the services from the project folder:
   ```powershell
   copy .env.example .env
   docker compose up -d
   ```
3. Install the backend, create the tables, and load the sample catalog:
   ```powershell
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run python -m app.seed
   ```
4. Run the API and open the interactive docs at http://localhost:8000/docs
   ```powershell
   uv run uvicorn app.main:app --reload
   ```
5. Run the tests:
   ```powershell
   uv run pytest
   ```

macOS and Linux use the same commands (`cp` instead of `copy`).

## Loading your real catalog

1. Fill `data/seed/materials_template.csv` with your materials (or an Excel sheet with the same columns).
2. Fill `data/seed/prices_template.csv` with supplier prices.
3. Either upload them at http://localhost:8000/docs (`POST /materials/import`, then `POST /materials/prices/import`),
   or run `uv run python -m app.seed ../data/seed/materials_template.csv ../data/seed/prices_template.csv`.

The importer rejects rows with unknown categories or units, prices for SKUs not in the catalog, and prices whose
unit differs from the material's unit, and tells you which row. Importing the same file twice updates, never duplicates.

## Phase 1: drawings to takeoff

### Try it from the command line

```powershell
cd backend
# 1. Find the millwork pages (free, no API call)
uv run python -m app.cli pages "C:\path\to\drawings.pdf"
# 2. Draft a takeoff from the pages you choose (calls Claude, uses API credits)
uv run python -m app.cli takeoff "C:\path\to\drawings.pdf" --pages 39,40,41 --rules ..\docs\estimating_rules.md --out takeoff.csv
```

`takeoff.csv` opens in Excel. Every line cites its sheet and has a confidence score. Treat it as a draft to check, not a final takeoff.

### Claude credentials

`ant auth login`, or put `ANTHROPIC_API_KEY=...` in `.env`. Never paste the key into chat or commit `.env`.
The extraction uses `claude-opus-5-5` with server-side fallbacks on, so a declined request is retried on
another model instead of failing. A run on 3 to 4 drawing pages should cost well under $1 (rough estimate; check
the Console's usage page after your first run).

### In the API (http://localhost:8000/docs)

1. `POST /projects/{id}/documents`: upload a PDF. Pages are split, sheet numbers read, and millwork pages picked.
2. `GET /documents/{id}/pages?millwork_only=true`: check the picks. `PATCH /pages/{id}` to include or exclude a page.
3. `POST /projects/{id}/estimates`: create an estimate. Set overhead and profit as `percent` or `flat`, plus `discount`.
4. `POST /estimates/{id}/draft-from-documents`: Claude drafts lines from the chosen pages, marked unreviewed.
5. `PATCH /lines/{id}`: fix quantities, add prices, mark reviewed. `GET /estimates/{id}` shows the totals.
6. `GET /estimates/{id}/finish-check`: lines whose finish isn't in the drawings' legend, or that name a different
   product (for example PL1 priced as Sap Walnut 8221-38 when the legend says Arborite W2001-AW).
7. Put options the drawings ask for (such as counter Option 2) on lines with an `alternate` name. They are left out of
   the base bid and priced separately.
8. Set `inclusions` and `exclusions` on the estimate (one per line), then `GET /estimates/{id}/bid.pdf`
   (add `?show_area_prices=true` to print a price per area).

### Your rules: `docs/estimating_rules.toml`

Claude counts cabinets, doors, drawers and bins from the elevations. The program turns that list into laminate SF,
carcass sheets, hinges, slides, pulls, bins and brackets using `docs/estimating_rules.toml`: waste %, sheet size,
default cabinet sizes, which faces get laminate, hinges per door, and bracket spacing. Change the numbers there; no
code change is needed. Every computed line lists each cabinet's share in its notes, so you can check the arithmetic.
On the Sobeys Level 2 kitchenette this reproduces your hardware counts exactly (13 pulls, 12 hinges, 7 slide pairs,
4 bins, 6 shelf brackets, 10 support brackets).

### How pricing works

```
cost      = materials + unit-rate items + labour + subcontract + other
overhead  = % of non-labour cost, or a flat amount
price     = (cost + overhead) / (1 - margin %)    or  cost + overhead + flat profit
bid       = price - discount
```
The tests reproduce both real estimates on file: Sobeys ($127,022.85 at 10% overhead and a 35% margin) and
Fernie ($133,288.80 with $8,000 overhead and $40,000 profit).

### Checking accuracy on past bids

`evals/run_page_finding.py` scores the page finder against past projects. The PDFs are client documents and
are not in this repo:
```powershell
$env:SAMPLES_DIR="C:\path\to\unzipped\projects"; uv run python ..\evals\run_page_finding.py
```

### Known gaps (next steps)

- Some PDFs have no usable text layer (the Fernie finish schedule, 27 pages). They are flagged as unreadable.
  The next step is to have Claude look at those pages as images.
- Bid document (PDF) generation, and comparing the drafted takeoff with your real takeoff, come in part 2.

## Changing the database

After editing a model in `backend/app/models/`:
```powershell
uv run alembic revision --autogenerate -m "describe the change"
uv run alembic upgrade head
```

## Phase 0 exit test

- [ ] The app runs locally (`/health` returns ok).
- [ ] The catalog holds your top 200 materials with current prices.
- [ ] `docs/estimating_rules.md` is filled in.
- [ ] 3 to 5 past projects are collected (see `docs/test_projects.md`).
