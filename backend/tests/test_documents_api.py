from types import SimpleNamespace

import pytest

from app.services import extraction
from app.services.extraction import DraftLine, TakeoffDraft
from tests.pdf_fixtures import ELECTRICAL, FLOOR_PLAN, MILLWORK_SHEET, make_pdf


@pytest.fixture(autouse=True)
def tmp_storage(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.storage.settings.storage_dir", str(tmp_path))


def _project(client):
    return client.post("/projects", json={"name": "Test reception"}).json()["id"]


def _upload(client, pid, pdf, name="set.pdf"):
    return client.post(f"/projects/{pid}/documents", files={"file": (name, pdf, "application/pdf")},
                       data={"kind": "drawings"})


def test_upload_scores_pages_and_rejects_duplicates(client):
    pid = _project(client)
    pdf = make_pdf([(FLOOR_PLAN, "A101"), (MILLWORK_SHEET, "A800"), (ELECTRICAL, "E2.01")])
    r = _upload(client, pid, pdf)
    assert r.status_code == 201
    doc = r.json()
    assert doc["page_count"] == 3 and doc["millwork_pages"] == [2]
    assert _upload(client, pid, pdf, "copy.pdf").status_code == 409

    pages = client.get(f"/documents/{doc['id']}/pages").json()
    assert pages[1]["sheet_no"] == "A800" and pages[1]["is_millwork"]

    # The estimator adds the floor plan by hand.
    client.patch(f"/pages/{pages[0]['id']}", json={"is_millwork": True})
    assert [p["page_no"] for p in client.get(f"/documents/{doc['id']}/pages?millwork_only=true").json()] == [1, 2]


def test_estimate_lines_and_totals(client):
    pid = _project(client)
    est = client.post(f"/projects/{pid}/estimates", json={"overhead_mode": "flat", "overhead_value": 0,
                                                          "profit_mode": "percent", "profit_value": 20}).json()
    client.post(f"/estimates/{est['id']}/lines", json={"kind": "material", "description": "PL1 laminate",
                                                       "quantity": 10, "unit": "SHEET", "unit_cost": 80})
    r = client.get(f"/estimates/{est['id']}").json()
    assert float(r["totals"]["cost"]) == 800 and float(r["totals"]["price"]) == 1000
    assert r["lines"][0]["extended"] == "800.00"


def test_draft_from_documents_adds_unreviewed_lines(client, monkeypatch):
    pid = _project(client)
    _upload(client, pid, make_pdf([(FLOOR_PLAN, "A101"), (MILLWORK_SHEET, "A800")]))
    est = client.post(f"/projects/{pid}/estimates", json={}).json()

    seen = {}

    def fake_draft(pdf_bytes, labels, estimating_rules=None, client=None):
        seen["labels"] = labels
        return TakeoffDraft(
            lines=[DraftLine(area="Reception desk", kind="material", category="laminate", finish_code="PL1",
                             description="Arborite W2001-AW", quantity=4, unit="SHEET", source_sheet="A800 detail 02",
                             source_page=1, confidence=0.8, notes="front panels 108 SF / 32 SF per sheet")],
            finishes=["PL1 Arborite Natural Artisan Walnut W2001-AW"],
            questions=["Is QZ1 quartz or Corian on the curved front?"],
        )

    monkeypatch.setattr("app.api.estimates.draft_takeoff", fake_draft)
    r = client.post(f"/estimates/{est['id']}/draft-from-documents").json()
    assert r["lines_added"] == 1 and r["questions"]
    assert seen["labels"] == ["set.pdf page 2, sheet A800"]

    line = client.get(f"/estimates/{est['id']}").json()["lines"][0]
    assert line["drafted_by_ai"] and not line["reviewed"] and line["source_ref"] == "A800 detail 02"
    assert client.get(f"/estimates/{est['id']}").json()["totals"]["unreviewed_lines"] == 1


def test_draft_takeoff_parses_claude_output():
    """draft_takeoff with a fake client: checks the request shape and the parsing."""
    payload = TakeoffDraft(lines=[], finishes=["PL2"], questions=[]).model_dump_json()
    captured = {}

    class FakeStream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=payload)])

    def fake_stream(**kwargs):
        captured.update(kwargs)
        return FakeStream()

    fake_client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=fake_stream)))
    result = extraction.draft_takeoff(b"%PDF-1.7", ["set.pdf page 2"], "Waste 10%", client=fake_client)
    assert result.finishes == ["PL2"]
    assert captured["model"] == "claude-opus-5-5" and captured["output_format"] is TakeoffDraft
    content = captured["messages"][0]["content"]
    assert content[0]["type"] == "document" and "Waste 10%" in content[1]["text"]


def test_draft_takeoff_raises_on_refusal():
    class FakeStream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(stop_reason="refusal", content=[])

    fake_client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=lambda **k: FakeStream())))
    with pytest.raises(extraction.ExtractionError):
        extraction.draft_takeoff(b"%PDF", ["p1"], client=fake_client)


def test_missing_credentials_give_a_clear_error(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", "/nonexistent")  # no `ant auth login` profile
    monkeypatch.setattr("app.services.extraction.settings.anthropic_api_key", "")
    with pytest.raises(extraction.ExtractionError, match="credentials"):
        extraction.draft_takeoff(b"%PDF", ["p1"])
