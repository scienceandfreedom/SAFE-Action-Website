"""Real last-action wording from data/bills.json (2026-11-10 publish) and the status each one means."""
import pytest

from crawler.sources.legiscan import _determine_status
from crawler.sources.openstates import apply_os_update
from crawler.status_words import chamber_step, status_from_action

LAW = ["Signed into law", "File No. 12. (Effective May 1, 2025)", "Signed by Governor", "Governor Signed", "Approved by the Governor - Chapter 12", "Approved by Governor 4/3/2026",
       "Chaptered by Secretary of State - Chapter 105, Statutes of 2025.", "Acts of Assembly Chapter text (CHAP0123)",
       "Public Law 45", "Comp. became Pub. Ch. 5", "Chapter 47", "Chapter 12, (2025 Laws): Effective date March 4, 2025.",
       "Effective date 4/18/2027.", "Effective date(s) 7/1/2026", "EFFECTIVE DATE(S) OF LAW 7/1/2026", "Effective immediately", "Effective on 9/1/2025",
       "Becomes law without Governor's signature 4/1/2026", "became law without Governor's Signature (Acts Ch. 12)", "Act No. 12",
       "House message: Governor approved bill on June 3, 2026", "Approved P.L.2026, c.74.", "SIGNED CHAP.12", "signed chap.441",
       "Assigned Pa 12'25 With Immediate Effect", "Chapter Number Assigned", "Enacted",
       "Law L26-0012, Effective from Aug 1, 2025 Published in DC Register Vol 72 and Page 1",
       "Reported Signed by Governor on March 3, 2026 Session Law Chapter 12 Effective: 7/1/2026",
       "Senate Motion to override veto prevailed; Yea: 30 Nay: 10", "Secretary of State Chapter 12 ", "Filed with Secretary Of State 04/12", "(S) Filed with Secretary of State",
       "Delivered to Secretary of State (G)", "Comp. became Pr. Ch. 12",
       "Ch. SL 2025-60", "Published 4-4-2026", "APPROVAL MEMO.79", "Law W/out Governor's Signature", "See remarks for effective date",
       "Act A26-0149 Published in DC Register Vol 72 and Page 1, Expires on Nov 1, 2026", "Transmitted to Congress, Projected Law Date is Mar 1, 2027",
       "Public Act . . . . . . . . . 104-0003",
       # A veto of single lines leaves the rest of the budget as law (2025 Wisconsin Act 15, Illinois Public Act 104-0003).
       "Failed to pass partial veto notwithstanding the objections of the Governor pursuant to Senate Joint Resolution 1", "Item/Reduction Veto Stands 104-0003", "THRU LINE VETO MEMO.24"]
DEAD = {"Vetoed": ["Governor Vetoed", "Vetoed by Governor", "Veto sustained.", "Consideration of Governor's veto stricken from file."],
        "Withdrawn": ["Withdrawn. H.J. 12.", "Withdrawn", "Withdrawn by Sponsor", "enacting clause stricken", "Stricken in House",
                      "Stricken at request of Patron in Education and Health (15-Y 0-N)"],
        "Died in Committee": ["Action Postponed Indefinitely", "Indefinitely postponed", "Died in Process", "Placed in Legislative Files (DEAD)",
                              "Failed to pass pursuant to Senate Joint Resolution 1", "Inexpedient to Legislate, Motion Adopted, Voice Vote === BILL KILLED ===",
                              "Left in Committee Appropriations", "Senate Tabled", "Placed in the Legislative Files. (DEAD)",
                              "Failed for lack of motion in: Population Health Subcommittee", "In committee upon adjournment.", 'House Rules "X" file.',
                              "From committee: Filed with the Chief Clerk pursuant to Joint Rule 56.", "Second reading, failed to pass, yeas 10 nays 25",
                              "(Pursuant to Joint Standing Rule No. 14.3.1, no further action allowed.)", "(No further action taken.)", "Third Read and Defeated (H)",
                              "Indefinitely Postpone (Rep. B. Sullivan): Motion Adopted Regular Calendar 11-4 1/8/2026 House Journal 1 P. 5",
                              "Refer for Interim Study: Motion Adopted Voice Vote 3/12/2026 House Journal 7 P. 12", "Refer to Interim Study, Motion Adopted, Voice Vote; 3/5/2026; Senate Journal 5",
                              "House Committee on Judiciary Postpone Indefinitely", "Left in Health and Human Services", "Bill read. No further consideration.", "Read third time. Refused passage. (Ayes 30. Noes 40.).",
                              "House Stricken from Calendar by Rule 1507", "Reconsider Interim Study (Rep. Seibert): Motion Failed Regular Calendar 11-4 1/8/2026 House Journal 1", "Health and Human Services Deferred to the 41st legislative day, Passed, YEAS 9, NAYS 3. H.J. 201",
                              "Failed to concur in Senate amendment pursuant to Senate Joint Resolution 1",
                              "Accompanied a study order, see S2815", "Accompanied a study order (under JR10), see S2887", "Did not Consider for Introduction", "House Third Reading Lost"],
        "Replaced by Another Bill": ["SUBSTITUTED BY A1234", "substituted by s99", "Laid on Table, refer to CS/CS/SB 100",
                                     "Withdrawn Because Approved P.L.2025, c.283.", "Bill Combined w/SCS SBs 1 & 2",
                                     "Title of substitute read and adopted; becomes Senate Bill No. 512.",
                                     "Committee report approving bill, renumbered as HF 2710.", "Accompanied a new draft, see S2623", "Accompanied H760",
                                     "Incorporated by Education (HB1301-Thomas) (Voice Vote)"]}
ALIVE = ["Conference Committee Report; Not Signed Off; Senate Journal 12", "signed by the Speaker & ordered delivered to Governor",
         "Favorable Report, Tabled for the Calendar, Senate", "Rule 3-9(a) / Re-referred to Assignments", "Referred to Assignments",
         "Assigned to General Subcommittee of Senate Judiciary Committee", "House Withdrawn, Recommitted", "House Committee Favorably Reported By Substitute",
         "Laid on the table (Pursuant to House Rule 71)", "Laid on the table subject to call", "PASSED TO BE ENACTED, in concurrence.",
         "Enrolled. Signed by the President of the Senate and sent to the Secretary of State", "Referred to Public Health", "Delivered to Governor", "",
         "Motion Failed (JF)", "HA's failed of adoption: Ayes: 1 Nays: 2", "Tabled until future meeting.", "FISCAL NOTE MEMO TRANSMITTED TO GOVERNOR 4/1/2026",
         "Filed with Secretary of Senate", "Delivered to Secretary of the Senate",
         # Each of these bills moved again after this action (saved versions of data/bills.json, March to November 2026).
         "Read by title, passed by a vote of 33 yeas and 0 nays, and ordered returned to the House. Motion to reconsider tabled.", "Motion to Reconsider Tabled",
         "Failed Concur In S Com Sub", "Failed Concur In H Com Sub", "Work Session Held: TABLED", "Sponsor(s) withdrawn.",
         "Representative Subeck withdrawn as a cosponsor", "Representative Subeck withdrawn as a coauthor", "Cavanaugh, M. name withdrawn",
         "House COM Committee action: Withdrawn, voting: (0-0-0-0-0-0)", "EFFECTIVE DATE(S) SAME AS PASSAGE", "Public Act 26-5",
         "April 8 set for first hearing. Failed passage in committee. (Ayes 6. Noes 6.) Reconsideration granted.",
         # Ways to pause a bill that can still be undone.
         "Laid on the table", "Committee report approving bill, renumbered as [].", "Pending Motion Interim Study; 2/5/2026; Senate Journal 3", "Left in abeyance", "Amendment withdrawn", "Objection withdrawn"]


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


@pytest.mark.parametrize("text", ["FINALLY PASSED, in concurrence.", "Truly Agreed To and Finally Passed", "In Assembly. Ordered to Engrossing and Enrolling.",
                                  "Assembly amendments concurred in. (Ayes 30. Noes 5.) Ordered to engrossing and enrolling.", "Public Act 26-5",
                                  "PASSED TO BE ENACTED, in concurrence.", "Passed Senate (Passed Both Houses) (35-0)", "signed by the Speaker & ordered delivered to Governor"])
def test_past_both_chambers_is_said_plainly(text):
    assert _determine_status({"status": 1, "last_action": text})[0] == "Passed Both Chambers"


def test_a_final_code_from_the_source_is_kept():
    assert _determine_status({"status": 4, "last_action": "Referred to Committee on Health"}) == ("Signed into Law", "No")


@pytest.mark.parametrize("code,label", [(4, "Signed into Law"), (5, "Vetoed"), (6, "Failed")])
def test_passing_both_chambers_does_not_reopen_a_finished_bill(code, label):
    """Maine stops at this line. LD 93 is Public Law chapter 440, and only LegiScan's code says so."""
    assert _determine_status({"status": code, "last_action": "PASSED TO BE ENACTED, in concurrence."}) == (label, "No")


@pytest.mark.parametrize("label,text", [
    ("Passed One Chamber", "Passed by the Assembly (60-10-0)"), ("Passed One Chamber", "PASSED ASSEMBLY"),
    ("Passed One Chamber", "Read third time. Passed. Ordered to the Assembly. (Ayes 30. Noes 5.)"),
    ("Passed One Chamber", "Third reading, passed; yeas, 58; nays, 38; absent, 0; excused, 2."),
    ("Passed One Chamber", "Second reading, passed, yeas 47 nays 0"), ("Passed One Chamber", "Third Read and Passed (H)"),
    ("Passed One Chamber", "Received in the Senate, Referred to Senate Health, Human Services and Senior Citizens Committee"),
    ("In Committee", "Passed on Second Consideration, refer to Senate Judiciary Committee"), ("In Committee", "Passed Second Reading, as amended (SD 1) and referred to WAM."),
    ("In Committee", "Recommitted to Committee on Medical, Military, Public and Municipal Affairs"), ("In Committee", "AMEND AND RECOMMIT TO HEALTH"),
    ("In Committee", "Second Read and Referred S Education Committee (S.12)"), ("In Committee", "Assigned to s/c Health Subcommittee"),
    ("Passed One Chamber", "3rd reading, passed 30-5 with Committee Substitute (1)"), ("Passed One Chamber", "Senate Third Reading Passed with Amendments - Committee"),
    ("In Committee", "REFERRED TO HEALTH"), ("Floor Vote Scheduled", "Ordered to third reading."), ("Floor Vote Scheduled", "Placed on House Floor calendar"),
    ("Introduced", "Public Hearing Scheduled (S) - Wednesday, March 25, 2026, 12:00 p.m., Senate Committee Room-1st Floor"),
    ("Introduced", "Public Hearing Scheduled (S) - Tuesday, 8:00 a.m., Senate Lounge - 3rd Floor"),
    ("Floor Vote Scheduled", "Assembly Floor Amendment Passed (Voice)")])
def test_the_stage_the_last_action_shows(label, text):
    assert _determine_status({"last_action": text}) == (label, "Yes")


@pytest.mark.parametrize("code,label", [(2, "Passed One Chamber"), (3, "Passed Both Chambers")])
def test_a_later_step_does_not_undo_a_chamber_vote(code, label):
    for text in ("Referred to Committee on Health", "Ordered to third reading.", "Public hearing held"):
        assert _determine_status({"status": code, "last_action": text})[0] == label


@pytest.mark.parametrize("step,number,text", [
    ("first", "A5677", "Passed by the Assembly (67-6-2)"), ("second", "A5677", "Passed Senate (35-0)"), ("second", "S41", "Passed by the Assembly (67-6-2)"),
    ("first", "A5677", "Received in the Senate, Referred to Senate Health Committee"), ("second", "A5677", "Received in the Assembly, 2nd Reading on Concurrence"),
    ("first", "AB 46", "Read third time. Passed. Ordered to the Senate."), ("second", "SB 46", "Read third time. Passed. Ordered to the Senate."),
    ("first", "AB 46", "In Senate. Read first time. To Com. on RLS. for assignment."), ("first", "S64", "DELIVERED TO ASSEMBLY"), ("second", "S64", "returned to senate"),
    ("second", "A64", "RETURNED TO ASSEMBLY"), ("second", "H3073", "Read third time and returned to House with amendments"), ("first", "S.41", "Read third time and sent to House"),
    ("first", "HB 135", "Third Read and Passed (H)"), ("second", "SB 577", "Third Read and Passed (H)"), ("first", "HB 705", "Received from the House"),
    ("first", "HB 173", "Ought to Pass with Amendment 2026-0123h: Motion Adopted Regular Calendar 11-4 1/8/2026 House Journal 1"),
    ("vote", "HB 1055", "Third reading, passed; yeas, 58; nays, 38; absent, 0; excused, 2."), ("vote", "SB 2033", "Second reading, passed, yeas 47 nays 0"),
    ("vote", "HB 705", "Passed"), ("vote", "B26-0606", "Passed House"),
    (None, "A5677", "Introduced, Referred to Assembly Health Committee"), (None, "SB 1", "Passed on Second Consideration, refer to Senate Judiciary Committee"),
    (None, "HB 1055", "By resolution, returned to House Rules Committee for third reading."), (None, "HB 1", "Passed to 3rd reading"), (None, "SB 9", "Passed by for the day"),
    (None, "HB 173", "Committee Report: Ought to Pass 1/8/2026 (Vote 11-4; Consent Calendar)"),
    (None, "HB 173", "Ought to Pass: Motion Adopted, Voice Vote; Refer to Finance Rule 4-5; 2/5/2026; Senate Journal 3"),
    (None, "HB 135", "HCS Reported Do Pass (H) - AYES: 10 NOES: 3 PRESENT: 0"), (None, "A1", "Assembly Floor Amendment Passed (Voice) (Speight)"),
    (None, "HB 1", "Committee report sent to Calendars"), (None, "SB 5", "")])
def test_which_chamber_voted(step, number, text):
    assert chamber_step(text, number) == step


def os_row(**k):
    return {"billId": "NC-H1094", "status": "Died in Committee", "isActive": "No", "lastAction": "Failed", "lastActionDate": "2026-06-20", "sponsorships": [1], **k}


def test_a_later_action_reopens_a_bill_that_was_read_as_dead():
    b = os_row()
    apply_os_update(b, {"latest_action_date": "2026-07-02", "latest_action_description": "Pres. To Gov. 7/2/2026"}, "now")
    assert (b["status"], b["isActive"]) == ("Passed Both Chambers", "Yes")
    b = os_row()
    apply_os_update(b, {"latest_action_date": "2026-07-02", "latest_action_description": "Conf Com Appointed"}, "now")
    assert b["isActive"] == "Yes" and b["status"] == "Introduced"


def test_housekeeping_after_a_law_or_a_veto_does_not_reopen_it():
    for status in ("Signed into Law", "Vetoed"):
        b = os_row(status=status)
        apply_os_update(b, {"latest_action_date": "2026-07-02", "latest_action_description": "Referred to Committee on Printing"}, "now")
        assert (b["status"], b["isActive"]) == (status, "No")


def test_a_referral_does_not_undo_a_chamber_vote_from_open_states():
    b = os_row(status="Passed One Chamber", isActive="Yes")
    apply_os_update(b, {"latest_action_date": "2026-07-02", "latest_action_description": "Referred to Committee on Health"}, "now")
    assert (b["status"], b["isActive"], b["lastAction"]) == ("Passed One Chamber", "Yes", "Referred to Committee on Health")


@pytest.mark.parametrize("text", ["Published 5-26-2026. Enrolled Joint Resolution 10",
                                  "Assigned a chapter number, enactment subject to constitutional referendum - Chapter 878"])
def test_a_measure_that_goes_to_the_voters_is_not_law_yet(text):
    """Wisconsin AJR 10 was published in May 2026 and lost at the ballot that November."""
    assert status_from_action(text) == "Passed Both Chambers"
    assert _determine_status({"status": 4, "last_action": text}) == ("Passed Both Chambers", "Yes")
