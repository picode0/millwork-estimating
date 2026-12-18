# Seed data

- `materials_template.csv` / `prices_template.csv`: empty templates. Fill these with your real catalog and supplier prices.
- `materials_sample.csv` / `prices_sample.csv`: **made-up example rows and prices** to show the format. Replace before real use.

Rules the importer enforces:
- `category`: sheet_goods, solid_wood, veneer, laminate, solid_surface, edgebanding, hardware, finish, fastener, other
- `unit`: EA, LF, SF, SHEET, BF, BOX, GAL
- A price's `unit` must match the material's `unit`, otherwise the row is rejected.
- A price for an unknown SKU is rejected (add the material first).
- Prices are never overwritten: a new `valid_from` date adds a new price row.
