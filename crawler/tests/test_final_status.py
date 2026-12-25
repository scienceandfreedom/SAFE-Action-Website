"""Real last-action wording from data/bills.json (2026-11-10 publish) and the status each one means."""
import pytest

from crawler.sources.legiscan import _determine_status
from crawler.status_words import status_from_action

LAW = ["Signed by Governor", "Governor Signed", "Approved by the Governor - Chapter 12", "Approved by Governor 4/3/2026",
       "Chaptered by Secretary of State - Chapter 105, Statutes of 2025.", "Acts of Assembly Chapter text (CHAP0123)",
       "Public Law 45", "Comp. became Pub. Ch. 5", "Chapter 47", "Chapter 12, (2025 Laws): Effective date March 4, 2025.",
       "Effective date 4/18/2027.", "Effective date(s) 7/1/2026", "EFFECTIVE DATE(S) OF LAW 7/1/2026", "Effective immediately", "Effective on 9/1/2025",
       "Becomes law without Governor's signature 4/1/2026", "became law without Governor's Signature (Acts Ch. 12)", "Act No. 12",
       "House message: Governor approved bill on June 3, 2026", "Approved P.L.2026, c.74.", "SIGNED CHAP.12", "signed chap.441",
       "Assigned Pa 12'25 With Immediate Effect", "Chapter Number Assigned", "Enacted",
       "Law L26-0012, Effective from Aug 1, 2025 Published in DC Register Vol 72 and Page 1",
       "Reported Signed by Governor on March 3, 2026 Session Law Chapter 12 Effective: 7/1/2026",
       "Senate Motion to override veto prevailed; Yea: 30 Nay: 10", "Secretary of State Chapter 12 ", "Filed with Secretary Of State 04/12", "(S) Filed with Secretary of State",
       "Delivered to Secretary of State (G)", "Comp. became Pr. Ch. 12"]
DEAD = {"Vetoed": ["Governor Vetoed", "Vetoed by Governor", "Veto sustained.", "Consideration of Governor's veto stricken from file."],
        "Withdrawn": ["Withdrawn. H.J. 12.", "Withdrawn", "Withdrawn by Sponsor"],
        "Died in Committee": ["Action Postponed Indefinitely", "Indefinitely postponed", "Died in Process", "Placed in Legislative Files (DEAD)",
                              "Failed to pass pursuant to Senate Joint Resolution 1", "Inexpedient to Legislate, Motion Adopted, Voice Vote === BILL KILLED ===",
                              "Left in Committee Appropriations", "Senate Tabled", "Placed in the Legislative Files. (DEAD)",
                              "Failed for lack of motion in: Population Health Subcommittee", "In committee upon adjournment.", 'House Rules "X" file.',
                              "From committee: Filed with the Chief Clerk pursuant to Joint Rule 56.", "Second reading, failed to pass, yeas 10 nays 25"],
        "Replaced by Another Bill": ["SUBSTITUTED BY A1234", "substituted by s99", "Laid on Table, refer to CS/CS/SB 100"]}
ALIVE = ["Conference Committee Report; Not Signed Off; Senate Journal 12", "signed by the Speaker & ordered delivered to Governor",
         "Favorable Report, Tabled for the Calendar, Senate", "Rule 3-9(a) / Re-referred to Assignments", "Referred to Assignments",
         "Assigned to General Subcommittee of Senate Judiciary Committee", "House Withdrawn, Recommitted", "House Committee Favorably Reported By Substitute",
         "Laid on the table (Pursuant to House Rule 71)", "Laid on the table subject to call", "PASSED TO BE ENACTED, in concurrence.",
         "Enrolled. Signed by the President of the Senate and sent to the Secretary of State", "Referred to Public Health", "Delivered to Governor", "",
         "Motion Failed (JF)", "HA's failed of adoption: Ayes: 1 Nays: 2", "Tabled until future meeting.", "FISCAL NOTE MEMO TRANSMITTED TO GOVERNOR 4/1/2026",
         "Filed with Secretary of Senate", "Delivered to Secretary of the Senate"]


@pytest.mark.parametrize("text", LAW)
def test_these_words_mean_it_is_law(text):
    assert status_from_action(text) == "Signed into Law"
    assert _determine_status({"status": 1, "last_action": text}) == ("Signed into Law", "No")


@pytest.mark.parametrize("label,text", [(k, t) for k, v in DEAD.items() for t in v])
def test_these_words_mean_it_is_over(label, text):
    assert status_from_action(text) == label
    assert _determine_status({"status": 1, "last_action": text}) == (label, "No")


@pytest.mark.parametrize("text", ALIVE)
def test_these_words_do_not_end_a_bill(text):
    assert status_from_action(text) in (None, "Passed Both Chambers")
    assert _determine_status({"status": 1, "last_action": text})[1] == "Yes"


@pytest.mark.parametrize("text", ["PASSED TO BE ENACTED, in concurrence.", "Passed Senate (Passed Both Houses) (35-0)", "signed by the Speaker & ordered delivered to Governor"])
def test_past_both_chambers_is_said_plainly(text):
    assert _determine_status({"status": 1, "last_action": text})[0] == "Passed Both Chambers"


def test_a_final_code_from_the_source_is_kept():
    assert _determine_status({"status": 4, "last_action": "Referred to Committee on Health"}) == ("Signed into Law", "No")
