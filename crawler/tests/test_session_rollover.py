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

def test_labelled_and_reviewed_bills_survive_a_full_search():
    previous = [_b("TX-HB1", "TX", 2025, billType="anti"), _b("TX-HB2", "TX", 2025, billType="pro", status="Signed into Law"),
                _b("TX-HB3", "TX", 2025, review={"note": "watch"}), _b("TX-HB4", "TX", 2025, rollCalls=[{"key": "LS-1"}]),
                _b("TX-HB5", "TX", 2025)]
    fresh = [_b("TX-HB1-2027", "TX", 2027)]
    main._merge_previous_bills(fresh, previous, {"TX"})
    assert [b["billId"] for b in fresh] == ["TX-HB1-2027", "TX-HB1", "TX-HB2", "TX-HB3"]  # votes on unlabelled bills would push records.json past GitHub's 100 MB limit


def test_a_state_whose_search_finds_nothing_is_not_complete(monkeypatch):
    _search(monkeypatch, {"MN": [], "TX": [_row("HB1", 2027)]})
    assert legiscan.RUN["searched_states"] == ["TX"]


# ── Ended sessions stop counting as active ───────────────────────────────

def test_ended_sessions_are_closed_in_mid_january():
    bills = [_b("TX-HB1", "TX", 2025), _b("GA-HB1", "GA", 2026), _b("NJ-A1", "NJ", 2026), _b("VA-HB1", "VA", 2026),
             _b("TX-HB1-2027", "TX", 2027), _b("NY-A2", "NY", 2025, status="Passed Both Chambers", lastActionDate="2026-12-20"),
             {"billId": "MN-HF9", "state": "MN", "isActive": "Yes", "status": "Introduced", "lastActionDate": "2026-03-01"}]
    assert main._close_ended_sessions(bills, date(2027, 1, 14)) == 0
    assert main._close_ended_sessions(bills, date(2027, 1, 15)) == 3
    active = {b["billId"] for b in bills if b["isActive"] == "Yes"}
    assert active == {"NJ-A1", "VA-HB1", "TX-HB1-2027", "NY-A2"}         # NJ and VA terms run 2026-27; NY-A2 may await a governor
    assert next(b for b in bills if b["billId"] == "TX-HB1")["sessionEnded"] is True
    main._close_ended_sessions(bills, date(2028, 1, 20))
    assert {b["billId"] for b in bills if b["isActive"] == "Yes"} == {"TX-HB1-2027"}     # no governor holds a bill for a year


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
    ("Assigned a chapter number, enactment subject to constitutional referendum", "Passed Both Chambers"),
    ("Signed by governor", "Signed into Law"), ("Effective on 9/1/25", "Signed into Law"), ("Died in chamber", "Died in Committee"),
])
def test_assigned_is_not_signed(monkeypatch, action, status):
    monkeypatch.setattr(legiscan, "ENRICH_CAP", 0)
    found = _search(monkeypatch, {"TX": [dict(_row("HB1", 2027), last_action=action)]})
    assert found[0]["status"] == status


# ── Special sessions, whose links end in /2027/X1 ────────────────────────

def test_special_session_bills_get_their_own_id(monkeypatch):
    url = "https://legiscan.com/FL/bill/S0006/2027/X1"
    row = dict(_row("S0006", 2027, state="FL"), url=url)
    found = _search(monkeypatch, {"FL": [_row("S0006", 2027, state="FL"), row]})
    assert sorted(b["billId"] for b in found) == ["FL-S0006-2027", "FL-S0006-2027X1"]
    assert legiscan._normalize_bill({"bill_number": "S0006", "title": "x", "url": url, "session": {"year_start": 2027}}, "FL")["billId"] == "FL-S0006-2027X1"
    old = {"bill_number": "S0006", "title": "x", "url": "https://legiscan.com/FL/bill/S0006/2026/X4"}
    assert legiscan._normalize_bill(old, "FL")["billId"] == "FL-S0006"      # saved labels use this form


def test_one_bill_is_one_row_when_search_and_detail_disagree_on_the_link(monkeypatch):
    row = dict(_row("S0006", 2027, state="FL"), url="https://legiscan.com/FL/bill/S0006/2027/X1")

    async def fake(client, op, **p):
        if op == "getSearch":
            return {"searchresult": {"summary": {}, "0": row}}
        return {"bill": {"bill_number": "S0006", "title": "New title", "session": {"year_start": 2027}}}   # no link
    monkeypatch.setattr(legiscan, "_api_call", fake)
    monkeypatch.setattr(legiscan, "ENRICH_CAP", 5)
    assert [b["billId"] for b in asyncio.run(legiscan.fetch_all_science_bills(["FL"]))] == ["FL-S0006-2027X1"]


# ── What rolls over with a bill ──────────────────────────────────────────

def test_restamp_moves_the_votes_with_the_bill():
    prev = [_b("VA-SB642", "VA", 2027), _b("TX-HB1", "TX", 2025)]
    votes = {"rollcalls": {"a": {"billId": "VA-SB642"}, "b": {"billId": "TX-HB1"}}}
    main._restamp_ids(prev, votes)
    assert [v["billId"] for v in votes["rollcalls"].values()] == ["VA-SB642-2027", "TX-HB1"]


def test_open_states_rejects_a_later_bill_when_ours_has_no_date():
    ours = _b("MO-HB1976", "MO", 2026, title="Modifies provisions relating to pharmacists and vaccines")
    new = {"identifier": "HB 1976", "title": "Modifies provisions relating to pharmacists", "first_action_date": "2026-12-01"}
    assert openstates.os_pick([new], ours) is None
    assert openstates.os_pick([dict(new, first_action_date="2026-01-07")], ours)


def test_a_bill_on_the_governors_desk_stays_open_for_90_days():
    at_desk = _b("NY-A9", "NY", 2025, lastAction="Delivered to Governor", lastActionDate="2026-12-18")
    mayor = _b("DC-B26", "DC", 2025, lastAction="Transmitted to Mayor, Response Due on Jan 20, 2027", lastActionDate="2027-01-05")
    stale = _b("NY-A8", "NY", 2025, lastAction="Delivered to Governor", lastActionDate="2026-06-01")
    bills = [at_desk, mayor, stale]
    assert main._close_ended_sessions(bills, date(2027, 1, 15)) == 1
    assert [b["isActive"] for b in bills] == ["Yes", "Yes", "No"]
    assert main._close_ended_sessions(bills, date(2027, 5, 1)) == 2


# ── Words that end a bill ────────────────────────────────────────────────

@pytest.mark.parametrize("action", [
    "Inexpedient to Legislate: Motion Adopted Voice Vote 05/14/2026", "Indefinitely postponed", "Action Postponed Indefinitely",
    "Pursuant to Joint Rule 310.3 Placed in Legislative Files (DEAD)", "House/ filed in House file for bills not passed",
    "Left in Committee Health and Human Services", "Passed by indefinitely in Courts of Justice with letter (15-Y 0-N)"])
def test_killed_bills_are_not_active(monkeypatch, action):
    monkeypatch.setattr(legiscan, "ENRICH_CAP", 0)
    found = _search(monkeypatch, {"TX": [dict(_row("HB1", 2027), last_action=action)]})
    assert (found[0]["status"], found[0]["isActive"]) == ("Died in Committee", "No")
    assert legiscan._determine_status({"last_action": action}) == ("Died in Committee", "No")


@pytest.mark.parametrize("action", [
    "Committee Report: Inexpedient to Legislate, 03/05/2026", "Passed on Second Consideration, refer to Senate Health and Welfare Committee",
    "Motion to indefinitely postpone failed in the House", "Laid on the table", "House Withdrawn, Recommitted",
    "Senate Withdrawn from Committee on Public Health and Welfare; Referred to Committee on Judiciary"])
def test_steps_that_are_not_a_death_or_a_chamber_vote(monkeypatch, action):
    if "failed" not in action:
        assert legiscan._determine_status({"last_action": action})[1] == "Yes"
    assert legiscan._determine_status({"last_action": action})[0] != "Passed One Chamber"
    monkeypatch.setattr(legiscan, "ENRICH_CAP", 0)
    found = _search(monkeypatch, {"TX": [dict(_row("HB1", 2027), last_action=action)]})
    assert found[0]["status"] != "Passed One Chamber"


# ── People and Congress ──────────────────────────────────────────────────

def test_a_departed_members_record_never_lands_on_a_namesake():
    from crawler.records import build_records
    legs = [{"legislator_id": "zoe", "name": "Zoe Smith", "state": "TX", "chamber": "House", "district": "77", "level": "State"}]
    def sponsor(first, district):
        return _b("TX-HB1", "TX", 2025, billType="anti", level="State", sponsorships=[
            {"name": f"{first} Smith", "first_name": first, "last_name": "Smith", "role": "Rep", "district": district, "type": "primary"}])
    def total(bill):
        return build_records([bill], legs)[0]["legislators"][0]["counts"]["total"]
    assert total(sponsor("Alan", "HD-012")) == 0
    assert total(sponsor("Zoe", "HD-077")) == 1
    assert total(sponsor("Zoe", "HD-012")) == 1       # same person after redistricting


@pytest.mark.parametrize("ours,theirs,same", [
    ("CHESHIRE 13", "HD-13-CHE", True), ("SULLIVAN 2", "HD-02-SUL", True), ("RUTLAND-10", "HD-RUT10", True),
    ("CHITTENDEN-FRANKLIN", "HD-CHI", True), ("6", "HD-006B", True), ("88", "SD-010", False), ("CHESHIRE 13", "HD-20-ROC", False)])
def test_the_same_seat_is_recognised_however_it_is_written(ours, theirs, same):
    from crawler.records import _same_seat
    assert _same_seat(ours, theirs) is same


def test_new_hampshire_districts_keep_their_first_letter():
    from crawler.records import _district
    assert [_district(x) for x in ("SULLIVAN 2", "HD-012", "SD-10", "S 4", "HILLSBOROUGH 3")] == ["SULLIVAN 2", "12", "10", "4", "HILLSBOROUGH 3"]


def test_the_congress_number_follows_the_date():
    from crawler.sources.govinfo import current_congress
    assert [current_congress(d) for d in (date(2026, 12, 31), date(2027, 1, 2), date(2027, 1, 3), date(2028, 6, 1), date(2029, 1, 3))] == [119, 119, 120, 120, 121]


def test_the_live_page_counts_only_the_current_session(tmp_path):
    import json
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_live
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "bills.json").write_text(json.dumps({"bills": [
        _b("TX-HB1", "TX", 2025, billType="anti", sessionEnded=True, isActive="No"), _b("TX-HB1-2027", "TX", 2027, billType="pro")]}))
    out = build_live.build(tmp_path)
    assert [b["id"] for b in out["bills"]] == ["TX-HB1-2027"]
    assert out["states"]["TX"] == {"name": "Texas", "anti": 0, "pro": 1, "tracked": 1}


def test_a_bill_that_finished_last_session_is_marked_too(tmp_path):
    """/live must not list last year's dead and signed bills as current."""
    bills = [_b("MS-HB1", "MS", 2026, billType="anti", isActive="No", status="Died in Committee", lastActionDate="2026-02-01"),
             _b("NJ-A1", "NJ", 2026, billType="anti", isActive="No", status="Vetoed", lastActionDate="2026-02-01")]
    assert main._close_ended_sessions(bills, date(2027, 1, 20)) == 0
    assert [b.get("sessionEnded") for b in bills] == [True, None]


def test_a_congress_bill_number_is_not_a_year():
    assert legiscan.session_year({"state": "US", "url": "https://www.congress.gov/bill/119th-congress/house-bill/2010"}) is None
    assert legiscan.session_year({"state": "TX", "sourceUrl": "https://legiscan.com/TX/bill/HB730/2025"}) == 2025


def test_a_new_decision_saves_a_bill_before_the_merge_drops_it():
    _merge_previous_bills = main._merge_previous_bills
    prev = [_b("TX-HB9999", "TX", 2025, billType="monitor")]
    assert _merge_previous_bills([], prev, {"TX"}) == 0
    assert _merge_previous_bills([], prev, {"TX"}, keep={"TX-HB9999"}) == 1


def test_federal_actions_are_read_newest_first():
    from crawler.sources.govinfo import _parse_bill_xml
    def xml(items, laws=""):
        acts = "".join(f"<item><actionDate>{d}</actionDate><text>{t}</text></item>" for d, t in items)
        return f"<billStatus><bill><number>1</number><type>HR</type><congress>119</congress><title>Vaccine Act</title><actions>{acts}</actions>{laws}</bill></billStatus>"
    steps = [("2026-03-02", "Presented to President."), ("2026-02-01", "Passed Senate without amendment."), ("2025-02-18", "Introduced in House")]
    got = _parse_bill_xml(xml(steps))
    assert (got["lastAction"], got["lastActionDate"], got["status"], got["isActive"]) == ("Presented to President.", "2026-03-02", "Sent to President", "Yes")
    got = _parse_bill_xml(xml(steps, "<laws><item><type>Public Law</type><number>119-12</number></item></laws>"))
    assert (got["status"], got["isActive"]) == ("Signed into Law", "No")


@pytest.mark.parametrize("day,want", [((2026, 12, 24), [119]), ((2027, 1, 2), [119]), ((2027, 1, 3), [120, 119]),
                                      ((2027, 2, 28), [120, 119]), ((2027, 3, 1), [120]), ((2028, 1, 10), [120])])
def test_the_last_congress_is_read_until_march(day, want):
    from crawler.sources.govinfo import congresses
    assert congresses(date(*day)) == want


def test_a_bill_from_the_last_congress_ends_when_the_new_one_opens():
    """Its last action can be a signature in January 2027; the bill is still from the 119th Congress."""
    old = {"billId": "US-119-HR9", "state": "US", "isActive": "Yes", "status": "In Committee", "lastActionDate": "2027-01-04", "lastAction": "Referred"}
    new = {"billId": "US-120-HR9", "state": "US", "isActive": "Yes", "status": "In Committee", "lastActionDate": "2027-01-04", "lastAction": "Referred"}
    main._close_ended_sessions([old, new], date(2027, 1, 20))
    assert (old["isActive"], old.get("sessionEnded")) == ("No", True)
    assert (new["isActive"], new.get("sessionEnded")) == ("Yes", None)
    during = {**old, "isActive": "Yes", "lastActionDate": "2026-12-20"}
    during.pop("sessionEnded")
    main._close_ended_sessions([during], date(2026, 12, 31))
    assert during["isActive"] == "Yes"
    signing = {**during, "lastAction": "Presented to President.", "lastActionDate": "2026-12-30"}
    main._close_ended_sessions([signing], date(2027, 1, 4))
    assert signing["isActive"] == "Yes"
