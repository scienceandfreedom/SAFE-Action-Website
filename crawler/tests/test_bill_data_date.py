"""The site prints bills.json's generated_at as "Bill data updated". It must be the last day a
state source answered, not the day the crawl ran: with LegiScan out of calls and no Open States
key, every state bill is carried forward unchecked. Runs the whole crawl with the network stubbed."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler import main  # noqa: E402
from crawler.sources import legiscan  # noqa: E402

OLD = "2026-11-10T14:25:52+00:00"
TX = {"billId": "TX-HB1", "billNumber": "HB1", "state": "TX", "title": "Vaccine exemptions", "billType": "anti",
      "status": "Introduced", "isActive": "Yes", "lastActionDate": "2026-11-01", "sponsorships": []}
US = {"billId": "US-119-HR1", "billNumber": "HR1", "state": "US", "title": "A federal bill", "billType": "monitor",
      "status": "Introduced", "isActive": "Yes", "lastActionDate": "2026-12-20", "sponsorships": []}
LEG = {"legislator_id": "TX-State-House-Doe-1", "name": "Jane Doe", "party": "D", "state": "TX", "district": "1",
       "chamber": "House", "level": "State"}


def crawl(monkeypatch, tmp_path, searched=(), os_checked=0, refreshed=False):
    data = tmp_path / "data"
    data.mkdir()
    (data / "bills.json").write_text(json.dumps({"generated_at": OLD, "bills": [TX]}))
    (data / "seats.json").write_text('{"seats": []}')
    monkeypatch.setattr(main, "DATA_DIR", data)
    monkeypatch.setattr(main, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(main, "LEGISCAN_API_KEY", "test")
    run = {"calls": 1, "errors": 0, "quota_error": None if searched or refreshed else "limit", "searched_states": list(searched)}
    monkeypatch.setattr(legiscan, "RUN", run)
    monkeypatch.setattr(main, "LEGISCAN_RUN", run)
    monkeypatch.setattr(main, "should_recrawl", lambda k: True)
    monkeypatch.setattr(main, "load_cached_data", lambda k: None)
    for name in ("save_cached_data", "update_cache_timestamp"):
        monkeypatch.setattr(main, name, lambda *a, **k: None)

    def stub(value):
        async def f(*a, **k):
            return value(*a) if callable(value) else value
        return f

    def refresh(bills):
        for b in bills:
            if refreshed and b["state"] == "TX":
                b.update(statusSource="legiscan", statusCheckedAt="2999-01-01T00:00:00+00:00")
        return bills
    monkeypatch.setattr(main, "crawl_congress_members", stub([]))
    monkeypatch.setattr(main, "crawl_all_state_legislators", stub([dict(LEG)]))
    monkeypatch.setattr(main, "fetch_federal_bills", stub([dict(US)]))
    monkeypatch.setattr(main, "legiscan_fetch_bills", stub([dict(TX)] if searched else []))
    monkeypatch.setattr(main, "legiscan_refresh_bills", stub(refresh))
    monkeypatch.setattr(main, "refresh_bills_from_openstates", stub({"status": "ok" if os_checked else "no_key", "checked": os_checked}))
    monkeypatch.setattr(main, "fetch_state_votes", stub({"rollcalls": {}, "people": {}}))
    monkeypatch.setattr(main, "crawl_news_articles", stub([]))
    asyncio.run(main.run_full_crawl())
    return {n: json.loads((data / f"{n}.json").read_text()) for n in ("bills", "records", "scorecard")}


def test_the_date_stays_put_when_no_state_source_answered(monkeypatch, tmp_path):
    out = crawl(monkeypatch, tmp_path)
    assert {b["billId"] for b in out["bills"]["bills"]} == {"TX-HB1", "US-119-HR1"}
    assert [out[n]["generated_at"] for n in ("bills", "records", "scorecard")] == [OLD] * 3
    assert out["bills"]["crawled_at"] > OLD


@pytest.mark.parametrize("answer", [{"searched": ("TX",)}, {"os_checked": 1}, {"refreshed": True}])
def test_the_date_moves_when_a_state_source_answered(monkeypatch, tmp_path, answer):
    out = crawl(monkeypatch, tmp_path, **answer)
    assert out["bills"]["generated_at"] == out["bills"]["crawled_at"] > OLD
    assert out["records"]["generated_at"] == out["scorecard"]["generated_at"] == out["bills"]["generated_at"]
