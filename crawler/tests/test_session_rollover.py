"""New legislative sessions must not erase or relabel last session's bills.

States reuse bill numbers every session. In January 2027 LegiScan's "current session"
search stops returning 2025-26 bills and starts returning new ones with the same numbers.
"""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler import main  # noqa: E402
from crawler.sources import legiscan, openstates  # noqa: E402


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(legiscan, "RUN", {"calls": 0, "errors": 0, "quota_error": None, "searched_states": []})
    monkeypatch.setattr(legiscan, "LEGISCAN_API_KEY", "test")

    async def no_wait(*a, **k):
        return None
    monkeypatch.setattr(legiscan.rate_limiter, "wait", no_wait)


def _b(bid, state, year, **kw):
    num = bid.split("-", 1)[1]
    return {"billId": bid, "state": state, "billNumber": num, "title": "t", "billType": "monitor", "status": "Introduced",
            "isActive": "Yes", "sourceUrl": f"https://legiscan.com/{state}/bill/{num}/{year}", **kw}


def _search(monkeypatch, rows_by_state):
    async def fake(client, op, **p):
        if op != "getSearch":
            return None
        rows = rows_by_state.get(p["state"], [])
        return {"searchresult": {"summary": {}, **{str(i): r for i, r in enumerate(rows)}}}
    monkeypatch.setattr(legiscan, "_api_call", fake)
    return asyncio.run(legiscan.fetch_all_science_bills(list(rows_by_state)))


def _row(num, year, state="TX", title="New title"):
    return {"bill_id": 9, "bill_number": num, "title": title, "relevance": 90, "url": f"https://legiscan.com/{state}/bill/{num}/{year}"}


# ── IDs ──────────────────────────────────────────────────────────────────

def test_ids_carry_the_year_only_from_2027():
    assert legiscan.make_bill_id("TX", "HB 730", 2025) == "TX-HB730"        # every saved label uses this form
    assert legiscan.make_bill_id("nj", "A.5677", 2026) == "NJ-A5677"
    assert legiscan.make_bill_id("TX", "HB 730", 2027) == "TX-HB730-2027"
    assert legiscan.make_bill_id("TX", "HB 730", None) == "TX-HB730"


def test_search_and_detail_give_a_new_session_bill_the_same_new_id(monkeypatch):
    found = _search(monkeypatch, {"TX": [_row("HB730", 2027)]})
    assert [b["billId"] for b in found] == ["TX-HB730-2027"]
    detail = {"bill_number": "HB730", "title": "x", "url": "https://legiscan.com/TX/bill/HB730/2027"}
    assert legiscan._normalize_bill(detail, "TX")["billId"] == "TX-HB730-2027"
    by_session = {"bill_number": "HB730", "title": "x", "session": {"year_start": 2027}}
    assert legiscan._normalize_bill(by_session, "TX")["billId"] == "TX-HB730-2027"


def test_new_bill_inherits_nothing_from_the_old_number(monkeypatch):
    old = _b("TX-HB730", "TX", 2025, billType="anti", sponsorships=[{"name": "A"}], rollCalls=[{"key": "LS-1"}], session_id=1)
    fresh = _search(monkeypatch, {"TX": [_row("HB730", 2027, title="Large electricity customers")]})
    main._merge_previous_bills(fresh, [old], {"TX"})
    main._carry_forward_sponsorships(fresh, [old])
    new = next(b for b in fresh if b["billId"] == "TX-HB730-2027")
    assert not new.get("sponsorships") and not new.get("rollCalls") and not new.get("session_id")
    assert next(b for b in fresh if b["billId"] == "TX-HB730")["billType"] == "anti"


def test_new_session_bills_saved_under_the_old_id_are_renamed():
    prev = [_b("NV-AB35", "NV", 2027), dict(_b("NV-SB6", "NV", 2027), billId="NV-SB6-2027"), _b("TX-HB1", "TX", 2025), {"billId": "US-119-HR1", "state": "US"}]
    assert main._restamp_ids(prev) == 1
    assert [b["billId"] for b in prev] == ["NV-AB35-2027", "NV-SB6-2027", "TX-HB1", "US-119-HR1"]


# ── Nothing reviewed disappears ──────────────────────────────────────────

def test_labelled_reviewed_and_voted_bills_survive_a_full_search():
    previous = [_b("TX-HB1", "TX", 2025, billType="anti"), _b("TX-HB2", "TX", 2025, billType="pro", status="Signed into Law"),
                _b("TX-HB3", "TX", 2025, review={"note": "watch"}), _b("TX-HB4", "TX", 2025, rollCalls=[{"key": "LS-1"}]),
                _b("TX-HB5", "TX", 2025)]
    fresh = [_b("TX-HB1-2027", "TX", 2027)]
    main._merge_previous_bills(fresh, previous, {"TX"})
    assert [b["billId"] for b in fresh] == ["TX-HB1-2027", "TX-HB1", "TX-HB2", "TX-HB3", "TX-HB4"]  # only the unlabelled one goes


def test_a_state_whose_search_finds_nothing_is_not_complete(monkeypatch):
    _search(monkeypatch, {"MN": [], "TX": [_row("HB1", 2027)]})
    assert legiscan.RUN["searched_states"] == ["TX"]


# ── Ended sessions stop counting as active ───────────────────────────────

def test_ended_sessions_are_closed_in_mid_january():
    bills = [_b("TX-HB1", "TX", 2025), _b("GA-HB1", "GA", 2026), _b("NJ-A1", "NJ", 2026), _b("VA-HB1", "VA", 2026),
             _b("TX-HB1-2027", "TX", 2027), _b("NY-A2", "NY", 2025, status="Passed Both Chambers"),
             {"billId": "MN-HF9", "state": "MN", "isActive": "Yes", "status": "Introduced", "lastActionDate": "2026-03-01"}]
    assert main._close_ended_sessions(bills, date(2027, 1, 14)) == 0
    assert main._close_ended_sessions(bills, date(2027, 1, 15)) == 3
    active = {b["billId"] for b in bills if b["isActive"] == "Yes"}
    assert active == {"NJ-A1", "VA-HB1", "TX-HB1-2027", "NY-A2"}         # NJ and VA terms run 2026-27; NY-A2 may await a governor
    assert next(b for b in bills if b["billId"] == "TX-HB1")["sessionEnded"] is True
    main._close_ended_sessions(bills, date(2028, 1, 20))
    assert {b["billId"] for b in bills if b["isActive"] == "Yes"} == {"TX-HB1-2027", "NY-A2"}


# ── Open States must not write a new bill onto an old one ────────────────

def test_open_states_rejects_a_bill_first_filed_after_ours_last_moved():
    ours = _b("TX-HJR91", "TX", 2025, title="Proposing a constitutional amendment on refusing vaccination", lastActionDate="2025-03-17")
    new = {"identifier": "HJR 91", "title": "Proposing a constitutional amendment on property appraisal caps",
           "first_action_date": "2026-11-20", "latest_action_date": "2026-11-20", "latest_action_description": "Filed"}
    same = dict(new, title=ours["title"], first_action_date="2025-01-10", latest_action_date="2025-05-01")
    assert openstates.os_pick([new], ours) is None
    assert openstates.os_pick([new, same], ours) is same


def test_open_states_does_not_spend_calls_on_ended_sessions():
    bills = [_b("TX-HB1", "TX", 2025, sessionEnded=True, level="State"), _b("TX-HB2-2027", "TX", 2027, level="State")]
    assert [b["billId"] for _, batch in openstates.plan_os_batches(bills, set(), 5) for b in batch] == ["TX-HB2-2027"]


# ── Status words ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("action,status", [
    ("Assigned to Finance Committee in Senate", "In Committee"), ("Reassigned to Committee on Ways and Means", "In Committee"),
    ("Chapter Number Assigned", "Signed into Law"), ("Assigned Pa 12'26 With Immediate Effect", "Signed into Law"),
    ("Assigned a chapter number, enactment subject to constitutional referendum", "Signed into Law"),
    ("Signed by governor", "Signed into Law"), ("Effective on 9/1/25", "Signed into Law"), ("Died in chamber", "Died in Committee"),
])
def test_assigned_is_not_signed(monkeypatch, action, status):
    monkeypatch.setattr(legiscan, "ENRICH_CAP", 0)
    found = _search(monkeypatch, {"TX": [dict(_row("HB1", 2027), last_action=action)]})
    assert found[0]["status"] == status
