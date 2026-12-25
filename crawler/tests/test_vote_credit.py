"""A vote or sponsorship goes to the person who cast it, or to nobody."""
import pytest

from crawler.records import build_records


def leg(i, name, state="TX", chamber="House", district="", **k):
    return {"legislator_id": i, "name": name, "state": state, "chamber": chamber, "district": district, "party": "R", "level": "State", **k}


def credited(legs, voters, state="TX", chamber="House", level="State"):
    bill = {"billId": f"{state}-HB1", "billNumber": "HB1", "state": state, "level": level, "billType": "anti", "title": "t"}
    rc = {"rollcalls": {"r": {"billId": bill["billId"], "chamber": chamber, "state": state, "votes": voters}}, "people": {}}
    return {r["legislator_id"]: [v["vote"] for v in r["votes"]] for r in build_records([bill], legs, rollcalls=rc)[0]["legislators"] if r["votes"]}


def v(name, vote="Yea", district="", state="TX", **k):
    first, _, last = name.rpartition(" ")
    return {"name": name, "first_name": first, "last_name": last, "district": district, "state": state, "vote": vote, **k}


def test_a_former_member_of_congress_is_nobody_on_the_roster():
    legs = [leg("new", "Darline Graham", "SC", "Senate", level="Federal", bioguide_id="G000999"),
            leg("ga", "Gerald Greene", "GA", "House", "154")]
    assert credited(legs, [v("Lindsey Graham", state="SC")], "US", "Senate", "Federal") == {}
    assert credited(legs, [{**v("Greene", state="GA"), "first_name": "", "bioguide_id": "G000596"}], "US", "House", "Federal") == {}


@pytest.mark.parametrize("roster,voter", [("Bob Carter", "Robert Carter"), ("Liz Guzmán", "Elizabeth Guzman"), ("Chris Turner", "Christopher Turner"),
                                          ("SJ Howell", "S.J. Howell"), ("Mike Henderson", "Michael Henderson")])
def test_a_nickname_is_the_same_person_after_redistricting(roster, voter):
    assert credited([leg("a", roster, district="96")], [v(voter, district="HD-098")]) == {"a": ["Yea"]}


def test_a_namesake_in_another_seat_is_not():
    assert credited([leg("ken", "Ken King", district="88"), leg("phil", "Phil King", chamber="Senate", district="10")],
                    [v("Phil King", "Nay", "SD-010")], chamber="Senate") == {"phil": ["Nay"]}
    assert credited([leg("a", "Mary Murphy", district="27")], [v("Michael Murphy", district="HD-006")]) == {}


def test_two_members_with_one_surname_are_told_apart_by_seat_first():
    legs = [leg("mary", "Mary Murphy", "NH", district="HILLSBOROUGH 27"), leg("mike", "Michael Murphy", "NH", district="COOS 6")]
    got = credited(legs, [v("Michael Murphy", "NV", "HD-06-COO", "NH"), v("Mary Murphy", "Yea", "HD-27-HIL", "NH")], "NH")
    assert got == {"mary": ["Yea"], "mike": ["NV"]}
    legs = [leg("chip", "Chip Fitzpatrick", "MT", district="42"), leg("steve", "Steve Fitzpatrick", "MT", district="24")]
    assert credited(legs, [v("Chip Fitzpatrick", district="HD-042", state="MT")], "MT") == {"chip": ["Yea"]}


@pytest.mark.parametrize("state,chamber,seat,roster,voter", [
    ("TN", "House", "93", "T.J. Hardaway", "G.A. Hardaway"), ("OH", "House", "87", "Jeffrey McClain", "Riordan McClain"),
    ("OH", "Senate", "13", "Gayle Manning", "Nathan Manning"), ("VA", "House", "11", "Gretchen Bulova", "David Bulova")])
def test_a_relative_who_takes_the_seat_does_not_inherit_the_votes(state, chamber, seat, roster, voter):
    assert credited([leg("new", roster, state, chamber, seat)], [v(voter, district=f"{chamber[0]}D-0{seat}", state=state)], state, chamber) == {}


@pytest.mark.parametrize("state,chamber,seat,roster,voter", [("AK", "House", "17", "Zack Fields", "William Fields"), ("OH", "Senate", "8", "Bill Blessing", "Louis Blessing"),
                                                             ("VT", "House", "Franklin-7", "Penny Demar", "Allen Demar")])
def test_a_checked_nickname_keeps_its_votes(state, chamber, seat, roster, voter):
    assert credited([leg("m", roster, state, chamber, seat)], [v(voter, district=seat, state=state)], state, chamber) == {"m": ["Yea"]}


def test_the_same_district_number_in_the_other_chamber_is_another_seat():
    assert credited([leg("john", "John Doe", chamber="Senate", district="12")], [v("Mary Doe", district="HD-012A")]) == {}


def test_a_two_part_surname_still_matches_the_seat():
    assert credited([leg("cm", "Christian Manuel", district="22"), leg("h", "Ann Hayes", district="57")], [{**v("Christian Manuel", district="HD-022"), "last_name": "Hayes"}]) == {"cm": ["Yea"]}


def test_a_bare_surname_counts_only_when_one_member_has_it():
    bare = {**v("Doe"), "first_name": "", "last_name": "Doe"}
    assert credited([leg("a", "Jane Doe", district="1")], [bare]) == {"a": ["Yea"]}
    assert credited([leg("a", "Jane Doe", district="1"), leg("b", "Jim Doe", district="2")], [bare]) == {}


def test_a_senator_filed_as_rep_is_found_by_the_seat():
    """LegiScan lists Texas Senator Phil King with role "Rep" and district SD-010."""
    legs = [leg("ken", "Ken King", district="88"), leg("phil", "Phil King", chamber="Senate", district="10")]
    bill = {"billId": "TX-HB1", "billNumber": "HB1", "state": "TX", "level": "State", "billType": "anti", "title": "t"}
    rc = {"people": {"1": {"name": "Phil King", "first_name": "Phil", "last_name": "King", "role": "Rep", "district": "SD-010", "state": "TX"}},
          "rollcalls": {"r": {"billId": "TX-HB1", "chamber": "Senate", "state": "TX", "votes": [{"people_id": 1, "vote": "Yea"}]}}}
    got = {r["legislator_id"]: len(r["votes"]) for r in build_records([bill], legs, rollcalls=rc)[0]["legislators"]}
    assert got == {"ken": 0, "phil": 1}


def test_a_seatmate_with_the_same_surname_is_not_credited():
    """Andre and Steve Johnson shared Maryland House 34; only Steve is on this roster."""
    person = lambda n: {"name": f"{n} Johnson", "first_name": n, "last_name": "Johnson", "role": "Rep", "district": "HD-034", "state": "MD"}
    bill = {"billId": "MD-HB1", "billNumber": "HB1", "state": "MD", "level": "State", "billType": "anti", "title": "t"}
    rc = {"people": {"1": person("Andre"), "2": person("Steve")}, "rollcalls": {
        "a": {"billId": "MD-HB1", "chamber": "House", "state": "MD", "votes": [{"people_id": 1, "vote": "Yea"}, {"people_id": 2, "vote": "Nay"}]},
        "b": {"billId": "MD-HB1", "chamber": "House", "state": "MD", "votes": [{"people_id": 1, "vote": "Yea"}]}}}
    recs = build_records([bill], [leg("steve", "Steve Johnson", "MD", district="34A")], rollcalls=rc)[0]["legislators"]
    assert [(v["rollCallKey"], v["vote"]) for v in recs[0]["votes"]] == [("a", "Nay")]


def test_the_everyday_name_counts_as_well_as_the_formal_one():
    voter = {**v("Tony Exum", district="HD-009", state="CO"), "first_name": "Thomas"}
    assert credited([leg("t", "Tony Exum", "CO", district="17")], [voter], "CO") == {"t": ["Yea"]}


def test_two_people_filed_under_one_id_do_not_cancel_each_other():
    """Four pairs on the roster share a seat, a surname and so an ID. Only the last one listed gets a page."""
    legs = [leg("MD-34A", "Andre Johnson", "MD", district="34A"), leg("MD-34A", "Steve Johnson", "MD", district="34A")]
    got = credited(legs, [v("Steven Johnson", "NV", "HD-034", "MD"), v("Andre Johnson", "Yea", "HD-034", "MD")], "MD")
    assert got == {"MD-34A": ["NV"]}


@pytest.mark.parametrize("state,chamber,seat,roster,voter,last", [
    ("CA", "House", "77", "Tasha Boerner", "Tasha Boerner Horvath", "Boerner Horvath"), ("PA", "House", "161", "Leanne Krueger", "Leanne Krueger-Braneky", "Krueger-Braneky"),
    ("MD", "House", "33C", "Heather Bagnall Tudball", "Heather Bagnall", "Bagnall"), ("OR", "House", "59", "Vikki Breese Iverson", "Vikki Breese-Iverson", "Breese-Iverson")])
def test_a_surname_that_grew_or_shrank_is_the_same_member(state, chamber, seat, roster, voter, last):
    voters = [{**v(voter, district=f"HD-0{seat}", state=state), "last_name": last}]
    assert credited([leg("m", roster, state, chamber, seat)], voters, state, chamber) == {"m": ["Yea"]}


def test_part_of_a_surname_is_not_enough_without_the_seat_and_the_first_name():
    voter = {**v("Yolonda Fountain Henderson", district="HD-085", state="MO"), "last_name": "Fountain Henderson"}
    assert credited([leg("m", "Mike Henderson", "MO", "House", "85")], [voter], "MO") == {}
    assert credited([leg("m", "Yolonda Henderson-Smith", "MO", "House", "12")], [voter], "MO") == {}
    assert credited([leg("m", "Yolonda Fountain-Henderson", "MO", "Senate", "85")], [voter], "MO") == {}
