# Millwork Estimating

Estimating, stock and project management for a millwork shop. This is **Phase 0: foundations**:
the database, the API skeleton, and the material catalog with supplier prices.

See the development guide for the full plan (Phases 0 to 5) and the LLM/MCP learning path.

## What is here

| Path | What it is |
| --- | --- |
| `docker-compose.yml` | PostgreSQL 16 (with pgvector), Redis, MinIO (S3-compatible file storage) |
| `backend/app/models/` | Database tables: `material`, `supplier`, `supplier_price`, `project` |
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
