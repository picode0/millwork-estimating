def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_material_crud_and_search(client):
    body = {"sku": "MDF-34", "name": "3/4 MDF", "category": "sheet_goods", "unit": "SHEET"}
    assert client.post("/materials", json=body).status_code == 201
    assert client.post("/materials", json=body).status_code == 409
    assert [m["sku"] for m in client.get("/materials", params={"q": "mdf"}).json()] == ["MDF-34"]
    assert client.get("/materials", params={"category": "hardware"}).json() == []


def test_upload_catalog_and_prices(client):
    cat = "sku,name,category,unit\nH1,Hinge,hardware,EA\n"
    r = client.post("/materials/import", files={"file": ("m.csv", cat, "text/csv")})
    assert r.json()["created"] == 1
    prices = "supplier,sku,price,unit,valid_from\nA,H1,6.4,EA,2026-01-01\n"
    client.post("/materials/prices/import", files={"file": ("p.csv", prices, "text/csv")})
    m = client.get("/materials").json()[0]
    assert float(m["latest_price"]) == 6.4 and m["latest_price_supplier"] == "A"


def test_projects(client):
    r = client.post("/projects", json={"name": "Clinic reception", "bid_due": "2027-01-15"})
    assert r.status_code == 201 and r.json()["status"] == "bidding"
    assert len(client.get("/projects").json()) == 1
