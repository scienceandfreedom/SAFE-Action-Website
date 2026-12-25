"""The whole nightly crawl with the network stubbed: what it writes when a source is down.

- The site prints bills.json's generated_at as "Bill data updated". It must be the last day a state
  source answered, not the day the crawl ran: with LegiScan out of calls and no Open States key,
  every state bill is carried forward unchecked.
- One failed download must not take Congress, or a state's legislature, off the site. A rehearsal on
  2026-12-24 hit a 503 on the Congress list and wrote legislators.json without its 537 members."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler import main  # noqa: E402
from crawler.sources import congress, legiscan  # noqa: E402

OLD = "2026-11-10T14:25:52+00:00"
TX = {"billId": "TX-HB1", "billNumber": "HB1", "state": "TX", "title": "Vaccine exemptions", "billType": "anti",
      "status": "Introduced", "isActive": "Yes", "lastActionDate": "2026-11-01", "sponsorships": []}
US = {"billId": "US-119-HR1", "billNumber": "HR1", "state": "US", "title": "A federal bill", "billType": "monitor",
      "status": "Introduced", "isActive": "Yes", "lastActionDate": "2026-12-20", "sponsorships": []}
LEG = {"legislator_id": "TX-State-House-Doe-1", "name": "Jane Doe", "party": "D", "state": "TX", "district": "1",
       "chamber": "House", "level": "State"}


def member(state, n, level="Federal"):
    return {"legislator_id": f"{state}-House-M{n}", "name": f"Ann M{n}", "party": "D", "state": state, "district": str(n),
            "chamber": "House", "level": level}


def crawl(monkeypatch, tmp_path, searched=(), os_checked=0, refreshed=False, congress=(), states=(LEG,), before=()):
    data = tmp_path / "data"
    data.mkdir()
    (data / "bills.json").write_text(json.dumps({"generated_at": OLD, "bills": [TX]}))
    (data / "seats.json").write_text('{"seats": []}')
    (data / "legislators.json").write_text(json.dumps({"legislators": list(before)}))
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
    monkeypatch.setattr(main, "crawl_congress_members", stub([dict(m) for m in congress]))
    monkeypatch.setattr(main, "crawl_all_state_legislators", stub([dict(m) for m in states]))
    monkeypatch.setattr(main, "fetch_federal_bills", stub([dict(US)]))
    monkeypatch.setattr(main, "legiscan_fetch_bills", stub([dict(TX)] if searched else []))
    monkeypatch.setattr(main, "legiscan_refresh_bills", stub(refresh))
    monkeypatch.setattr(main, "refresh_bills_from_openstates", stub({"status": "ok" if os_checked else "no_key", "checked": os_checked}))
    monkeypatch.setattr(main, "fetch_state_votes", stub({"rollcalls": {}, "people": {}}))
    monkeypatch.setattr(main, "crawl_news_articles", stub([]))
    asyncio.run(main.run_full_crawl())
    return {n: json.loads((data / f"{n}.json").read_text()) for n in ("bills", "records", "scorecard", "legislators")}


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


def names(out, level):
    return sorted(m["name"] for m in out["legislators"]["legislators"] if m["level"] == level)


def test_a_failed_download_keeps_the_members_we_had(monkeypatch, tmp_path):
    before = [member("CA", n) for n in range(4)] + [member("TX", n, "State") for n in range(4)] + [member("OH", 1, "State")]
    out = crawl(monkeypatch, tmp_path, before=before, congress=(), states=[member("OH", 9, "State")])
    assert names(out, "Federal") == ["Ann M0", "Ann M1", "Ann M2", "Ann M3"]
    assert names(out, "State") == ["Ann M0", "Ann M1", "Ann M2", "Ann M3", "Ann M9"]   # Texas kept, Ohio's new member in


def test_members_who_left_are_dropped_when_the_download_worked(monkeypatch, tmp_path):
    before = [member("CA", n) for n in range(4)]
    out = crawl(monkeypatch, tmp_path, before=before, congress=[member("CA", n) for n in (1, 2, 7)])
    assert names(out, "Federal") == ["Ann M1", "Ann M2", "Ann M7"]


@pytest.mark.parametrize("down", ["LEGISLATORS_URL", "COMMITTEES_URL", "MEMBERSHIP_URL"])
def test_the_congress_list_is_retried_then_reported_as_failed(monkeypatch, down):
    tries = []

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, url, **k):
            tries.append(url)
            if url == getattr(congress, down):
                raise congress.httpx.ConnectError("503")
            return type("R", (), {"raise_for_status": lambda s: None, "json": lambda s: [{"x": 1}]})()

    async def no_wait(*a):
        return None
    monkeypatch.setattr(congress.httpx, "AsyncClient", Client)
    monkeypatch.setattr(congress.asyncio, "sleep", no_wait)
    assert asyncio.run(congress.crawl_congress_members()) == []      # no half-filled members without committees
    assert tries.count(getattr(congress, down)) == 3


def test_a_new_congress_without_committees_yet_is_not_a_failure(monkeypatch):
    new = {"id": {"bioguide": "N000001"}, "name": {"first": "New", "last": "Member"},
           "terms": [{"type": "rep", "state": "CA", "district": 1, "party": "Democrat", "start": "2027-01-03"}]}

    async def fetch(client, url, fallback=None):
        return {congress.LEGISLATORS_URL: [new], congress.COMMITTEES_URL: [], congress.MEMBERSHIP_URL: {}}[url]
    monkeypatch.setattr(congress, "_fetch_json", fetch)
    assert [m["name"] for m in asyncio.run(congress.crawl_congress_members())] == ["New Member"]
