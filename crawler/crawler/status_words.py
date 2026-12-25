"""What a bill's last action says about where it stands. Standard library only: the crawler and the
chapter feed (scripts/build_chapter_feed.py) both read final actions with this one function."""
from __future__ import annotations

import re

# What the last action says about a bill's end, in the wording 50 states really use. Every phrase
# here comes from a row in data/bills.json; crawler/tests/test_final_status.py holds the list.
DEAD_STATUSES = {"Vetoed", "Died in Committee", "Failed", "Tabled", "Withdrawn", "Replaced by Another Bill", "Signed into Law"}
PASSED_STATUSES = ("Passed One Chamber", "Passed Both Chambers")
_OVERRIDDEN = re.compile(r"overrid\w* .*(prevailed|passed|adopted)|passed over veto|veto(es)? overrid(den|e successful)", re.I)
_ITEM_VETO = re.compile(r"\b(line[- ]?)?item veto|partial veto|item/reduction veto|\bline veto", re.I)
_LAW = re.compile(
    r"\b(signed|approved) by (the )?(governor|mayor)|^signed into law|^file no\. \d|governor'?s? (has )?(signed|approved)|approval from the governor"
    r"|\bapproved\W+(p\.\s?l|chap)|bec[ao]mes? law|became pub|without (the )?(governor|mayor)'?s'? signature"
    r"|\bchaptered\b|\bsigned chap|chapter number assigned|assigned (a )?(chapter|pa\b)|\bchapter (no\. )?\d|acts of assembly chapter|\bacts ch\."
    r"|public law\b|public act\b(?! \d+-\d+$)|\bpub\. ch|\bp\.\s?l\.\s?\d|\bact no\.|^act \d|is now act \d|^law (number )?l\d"
    r"|^\W*(i+\. remainder )?effective\b(?!.*same as passage)|^enacted\b|became pr\. ch|^pr\. ch|see remarks for effective date"
    r"|^ch\. sl \d|^published \d+-\d+-\d|approval memo|w/out governor'?s signature|^act a\d+-\d|^transmitted to congress"
    # North Dakota, Montana and Missouri file a measure with the secretary of state once it is law.
    r"|^(\([hs]\) )?filed with secretary of state|^delivered to secretary of state \(g\)", re.I)
# Adopted by the legislature, but the voters decide: it can still lose, as Wisconsin AJR 10 did in November 2026.
TO_THE_VOTERS = re.compile(r"enrolled joint resolution|subject to (a |constitutional )*referendum", re.I)
_REPLACED = re.compile(r"^withdrawn because approved|\bbill combined w/|\bsubstituted by [ahs]b?\W?\d|^laid on table, refer to|new draft substituted, see|title of substitute read and adopted; becomes"
                       r"|renumbered as [hs]f \d|^accompanied (a new draft, see )?[hs]\d|^incorporated by .*\([hs][bjr]+\d", re.I)
_KILLED = re.compile(
    r"inexpedient to legislate\W+(regular calendar[^,]*, )?motion adopted|bill (is )?kill|final action\W+not passed|^(?!.*motion to).*indefinitely postponed"
    r"|(?<!motion to be )postponed indefinitely|\bpostpone indefinitely|^indefinitely postpone\b.*motion adopted|^refer (for|to) interim study\b.*motion adopted"
    r"|legislative files\.? \(dead\)|file for bills not passed|^left in (?!abeyance)"
    r"|passed by indefinitely|\bdied\b|\btabled\b(?! for the calendar| until)|^(?!.*(motion\b(?! in:)|amendment|\bha's|\bsa's).*\bfailed)(?!failed for lack of motion to).*\bfailed\b"
    r"|\bupon adjournment\b|adjourned sine die|\brules \"x\" file|pursuant to joint rule (56|62)|without further action"
    r"|deferred to the (36|38|4[01])(st|th) legislative day|no further (consideration|action (allowed|taken))|read and defeated|refused passage|stricken from calendar by rule|^reconsider interim study\b.*motion failed|failed to (pass|concur|adopt)\b.*pursuant to senate joint resolution"
    r"|^accompanied a study order|did not consider for introduction|(third|3rd) reading lost", re.I)
_DROPPED = re.compile(r"withdrawn|enacting clause stricken|^stricken (in (the )?(house|senate)|at (the )?request)", re.I)
# Said about something other than the bill, or undone in the same breath. A bill read as dead by
# mistake disappears while it is still moving, so these win over every phrase above. Tabling ("laid on
# the table", "Lay HB1 on Table") is left out on purpose: most chambers can take the bill up again.
_NOT_THE_BILL = re.compile(
    r"motion to reconsider (was |be )?tabled|work session held: tabled|failed (to )?concur\b(?!.*pursuant to senate joint resolution)|reconsideration (was )?granted"
    r"|sponsors?(\(s\))? withdrawn|name withdrawn|withdrawn as (a )?(co|author|sponsor)|committee action: withdrawn"
    r"|(amendment|objection|point of order|motion)s? withdrawn", re.I)
_BOTH_CHAMBERS = re.compile(
    r"passed to be enacted|^finally passed|and finally passed|^passed final passage|ordered to engrossing and enrolling|^public act \d+-\d+$|^pres\. to gov"
    r"|passed both (houses|chambers)|\benrolled\b|\bsigned by (the )?(h\. |s\. )?(speaker|president)|president/speaker signed"
    r"|signed by one or both|(delivered|presented|sent|(?<!memo )transmitted) to (the )?(governor|mayor)|held by the governor|laid before the governor", re.I)

_LOWER, _UPPER = re.compile(r"house|assembly|\bh\b", re.I), re.compile(r"senate|\bs\b", re.I)
_CH = r"(senate|house|assembly)"
# "Passed" is also said of readings, amendments, motions and committees. North Dakota's vote on final
# passage is its second reading; everywhere else a second reading is a step inside one chamber.
_PASSED = re.compile(r"\bpassed\b|^ought to pass\b.*motion adopted|3rd reading concurred|read third time and (returned|sent) to", re.I)
_NOT_PASSED = re.compile(
    r"^(?!second reading, passed).*\b((first|second|1st|2nd) (reading|consideration))|not passed|passed over|passed by (for|indefinitely|temporarily)"
    r"|passed to |^(?!.*(third|3rd) reading).*passed .*\bcommittee|amendments? (no\. \S+ )?passed|motion\b(?! adopted).*passed|committee.*passed|as passed|refer to finance", re.I)
_VOTED_IN = re.compile(rf"passed (by )?(the )?{_CH}|{_CH} passed|passed \(([hs])\)|passed ([hs])\.|^\(([hs])\)|{_CH} journal", re.I)
_SENT_TO = re.compile(rf"(ordered|delivered|returned|sent|transmitted|messaged)( back)? to (the )?{_CH}\b(?!.*\bcommittee)|\. to {_CH}\.|^received in (the )?{_CH}\b|^in {_CH}\.", re.I)
_SENT_FROM = re.compile(rf"^received from (the )?{_CH}\b", re.I)


def chamber_step(text: str, number: str = "") -> str | None:
    """Which chamber the last action shows has passed the bill: "first" is the one it started in, "second"
    the other one, "vote" when the words do not say. None when the action is not a chamber vote.

    A bill that reaches the other chamber, or comes back, has passed the one it left."""
    t = (text or "").strip()
    passed = bool(_PASSED.search(t)) and not _NOT_PASSED.search(t)
    from_other = False
    m = _VOTED_IN.search(t) if passed else None
    if not m:
        m, from_other = _SENT_TO.search(t), True
    if not m:
        m, from_other = _SENT_FROM.search(t), False
    if not m:
        return "vote" if passed else None
    word = next(g for g in reversed(m.groups()) if g and g.lower() in ("senate", "house", "assembly", "h", "s"))
    lower = bool(_LOWER.fullmatch(word)) != from_other
    n = (number or "").strip().upper()
    if not n.startswith(("H", "A", "S")):
        return "vote"
    return "first" if lower == n.startswith(("H", "A")) else "second"


def status_from_action(text: str) -> str | None:
    """The status the last action proves on its own, or None when it proves nothing."""
    t = (text or "").strip()
    if _OVERRIDDEN.search(t):
        return "Signed into Law"
    if re.search(r"\bveto", t, re.I) and not (_ITEM_VETO.search(t) and re.search(r"signed|chapter|line[- ](item|veto)|partial|stands", t, re.I)):
        return "Vetoed"
    if _REPLACED.search(t):
        return "Replaced by Another Bill"
    if TO_THE_VOTERS.search(t):
        return "Passed Both Chambers"
    if _LAW.search(t) or _ITEM_VETO.search(t):
        return "Signed into Law"
    if not _NOT_THE_BILL.search(t):
        if _KILLED.search(t):
            return "Died in Committee"
        if _DROPPED.search(t) and not re.search(r"refer|recommit", t, re.I):   # moved to another committee, not dropped
            return "Withdrawn"
    if _BOTH_CHAMBERS.search(t):
        return "Passed Both Chambers"
    return None


# A committee room on the first floor is not a floor vote.
_FLOOR = re.compile(r"(?<!\dst )(?<!\dnd )(?<!\drd )(?<!\dth )\bfloor\b|(third|3rd) reading", re.I)
_TO_COMMITTEE = re.compile(r"\brecommit|\bre-?referred\b|\brefer(red)? to (?!(the )?(governor|secretary of state|calendar|second reading))|(assigned|referred)\b.*committee|committee.*(assigned|referred)|returned to .*\bcommittee", re.I)


def stage_from_action(text: str) -> str | None:
    """Where a live bill stands, from its last action alone, or None when the words do not say."""
    t = (text or "").strip()
    if chamber_step(t):
        return "Passed One Chamber"
    if re.search(r"\brecommit|returned to .*\bcommittee(?!.*third reading)", t, re.I):
        return "In Committee"
    if _FLOOR.search(t):
        return "Floor Vote Scheduled"
    if _TO_COMMITTEE.search(t):
        return "In Committee"
    if re.search(r"filed|introduced", t, re.I):
        return "Introduced"
    return None
