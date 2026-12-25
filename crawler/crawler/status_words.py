"""What a bill's last action says about where it stands. Standard library only: the crawler and the
chapter feed (scripts/build_chapter_feed.py) both read final actions with this one function."""
from __future__ import annotations

import re

# What the last action says about a bill's end, in the wording 50 states really use. Every phrase
# here comes from a row in data/bills.json; crawler/tests/test_final_status.py holds the list.
DEAD_STATUSES = {"Vetoed", "Died in Committee", "Failed", "Tabled", "Withdrawn", "Replaced by Another Bill", "Signed into Law"}
_OVERRIDDEN = re.compile(r"overrid\w* .*(prevailed|passed|adopted)|passed over veto|veto(es)? overrid(den|e successful)", re.I)
_ITEM_VETO = re.compile(r"\b(line[- ]?)?item veto", re.I)
_LAW = re.compile(
    r"\b(signed|approved) by (the )?(governor|mayor)|governor'?s? (has )?(signed|approved)|approval from the governor"
    r"|\bapproved\W+(p\.\s?l|chap)|bec[ao]mes? law|became pub|without (the )?(governor|mayor)'?s'? signature"
    r"|\bchaptered\b|\bsigned chap|chapter number assigned|assigned (a )?(chapter|pa\b)|\bchapter (no\. )?\d|acts of assembly chapter|\bacts ch\."
    r"|public (law|act)\b|\bpub\. ch|\bp\.\s?l\.\s?\d|\bact no\.|^act \d|is now act \d|^law (number )?l\d"
    r"|^\W*(i+\. remainder )?effective\b|^enacted\b|became pr\. ch|^pr\. ch"
    # North Dakota, Montana and Missouri file a measure with the secretary of state once it is law.
    r"|^(\([hs]\) )?filed with secretary of state|^delivered to secretary of state \(g\)", re.I)
_REPLACED = re.compile(r"\bsubstituted by [ahs]b?\W?\d|^laid on table, refer to|new draft substituted, see", re.I)
_KILLED = re.compile(
    r"inexpedient to legislate\W+(regular calendar[^,]*, )?motion adopted|bill (is )?kill|final action\W+not passed|^(?!.*motion to).*indefinitely postponed"
    r"|(?<!motion to be )postponed indefinitely|legislative files\.? \(dead\)|file for bills not passed|^left in committee"
    r"|passed by indefinitely|\bdied\b|\btabled\b(?! for the calendar| until)|^(?!.*(motion\b(?! in:)|amendment|\bha's|\bsa's).*\bfailed)(?!failed for lack of motion to).*\bfailed\b"
    r"|\bupon adjournment\b|adjourned sine die|\brules \"x\" file|pursuant to joint rule (56|62)|without further action", re.I)
_BOTH_CHAMBERS = re.compile(
    r"passed to be enacted|passed both (houses|chambers)|\benrolled\b|\bsigned by (the )?(h\. |s\. )?(speaker|president)|president/speaker signed"
    r"|signed by one or both|(delivered|presented|sent|(?<!memo )transmitted) to (the )?(governor|mayor)|held by the governor|laid before the governor", re.I)
# "Passed" on second reading or consideration is a step inside one chamber, not a chamber vote.
NOT_A_CHAMBER_VOTE = re.compile(r"(first|second) (reading|consideration)|not passed|passed over|passed by for", re.I)


def status_from_action(text: str) -> str | None:
    """The status the last action proves on its own, or None when it proves nothing."""
    t = (text or "").strip()
    if _OVERRIDDEN.search(t):
        return "Signed into Law"
    if re.search(r"\bveto", t, re.I) and not (_ITEM_VETO.search(t) and re.search(r"signed|chapter|line[- ]item", t, re.I)):
        return "Vetoed"
    if _LAW.search(t) or _ITEM_VETO.search(t):
        return "Signed into Law"
    if _REPLACED.search(t):
        return "Replaced by Another Bill"
    if _KILLED.search(t):
        return "Died in Committee"
    if re.search(r"withdrawn", t, re.I) and not re.search(r"refer|recommit", t, re.I):   # moved to another committee, not dropped
        return "Withdrawn"
    if _BOTH_CHAMBERS.search(t):
        return "Passed Both Chambers"
    return None
