"""Load the starter catalog and prices: python -m app.seed [materials.csv] [prices.csv]"""
import sys
from pathlib import Path

from app.db import SessionLocal
from app.services.importer import import_materials, import_prices, read_rows

SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"


def main(materials_path: str | None = None, prices_path: str | None = None) -> None:
    mpath = Path(materials_path) if materials_path else SEED_DIR / "materials_sample.csv"
    ppath = Path(prices_path) if prices_path else SEED_DIR / "prices_sample.csv"
    with SessionLocal() as session:
        for label, path, fn in (("materials", mpath, import_materials), ("prices", ppath, import_prices)):
            result = fn(session, read_rows(path.read_bytes(), path.name))
            print(f"{label}: {result.created} created, {result.updated} updated, {result.skipped} skipped")
            for err in result.errors:
                print("  ", err)


if __name__ == "__main__":
    main(*sys.argv[1:3])
