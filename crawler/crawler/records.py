"""Build data/records.json: every legislator's sponsorships of tracked bills.

This is a public, neutral legislative record. The one thing it must never do
is attribute a sponsorship to the wrong person, so matching is conservative:
a sponsorship is attached only when it resolves to exactly one legislator,
and everything else is written to the unmatched report for human review.

Match order (see resolve in build_records):
  1. bioguide_id: that member, or nobody. A former member is not on the roster.
  2. same last name, level and chamber, and the same seat
  3. same last name and first name (nicknames count), if exactly one member fits
Anything still ambiguous is skipped.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
ROLE_CHAMBER = {
    "rep": "House", "representative": "House", "del": "House", "delegate": "House",
    "asm": "House", "assemblymember": "House", "assemblyman": "House", "assemblywoman": "House",
    "sen": "Senate", "senator": "Senate",
}
PREFIX_RE = re.compile(r"^(rep\.?|sen\.?|del\.?|hon\.?|dr\.?|mr\.?|mrs\.?|ms\.?|resident commissioner|delegate|senator|representative)\s+", re.I)
BRACKET_RE = re.compile(r"\[([A-Z]{1,2})-([A-Z]{2})(?:-(\w+))?\]")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("'", "").replace("’", "").replace("\u2010", "-")
    s = re.sub(r"[^a-z0-9\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _last_name(name: str) -> str:
    """Last name from 'First Last', 'Last, First', or 'First M. Last Jr.'."""
    n = PREFIX_RE.sub("", (name or "").strip())
    n = re.sub(r"\[.*?\]", "", n).strip()
    if "," in n:
        n = n.split(",", 1)[0]
    toks = [t for t in _norm(n).split(" ") if t]
    while toks and toks[-1] in SUFFIXES:
        toks.pop()
    return toks[-1] if toks else ""


# Pairs a plain comparison misses. Short forms that begin the full name (Tim, Timothy) need no entry.
NICKNAMES = [set(g.split()) for g in (
    "robert bob bobby rob", "william bill billy will", "richard rick dick rich", "elizabeth liz beth betsy betty", "michael mike mickey",
    "thomas tom tommy", "james jim jimmy", "john jack johnny", "joseph joe joey", "charles chuck charlie", "edward ed eddie ted",
    "anthony tony", "andrew andy drew", "david dave", "stephen steven steve", "katherine kathleen catherine kathy cathy kate katie",
    "rebecca becky", "susan sue", "deborah debra debbie", "cynthia cindy", "henry hank harry", "lawrence larry", "gerald jerry gerry",
    "nicholas nick", "nathaniel nathan nate", "margaret peggy maggie meg", "theresa teresa terry", "patricia patty trish",
    "victoria vicki vicky", "jennifer jenny", "randall randy", "abigail abby", "francis frank", "eugene gene", "jacob jake",
    "martin marty", "sandra sandy", "ronald ron ronnie", "donald don donnie donny", "kenneth ken kenny", "timothy tim timmy",
    "bernard bernie", "judith judy", "zachary zack", "robert robb robby robbie", "daniel danny", "andrea andi")]


# Checked by hand: (state, LegiScan's name, our roster's name) for one and the same person.
ALIASES = {(st, " ".join(theirs.lower().split()), ours.lower())
           for st, pairs in json.loads((Path(__file__).parent / "member_aliases.json").read_text(encoding="utf-8")).items() if isinstance(pairs, dict)
           for theirs, ours in pairs.items()}


def _first_name(name: str, last: str = "") -> str:
    """First name as printed: "Rep. Bob Carter" gives bob, "S.J. Howell" gives sj, a bare surname gives nothing."""
    n = re.sub(r"\[.*?\]", "", PREFIX_RE.sub("", (name or "").strip())).strip()
    if "," in n and not re.search(r",\s*(jr|sr|ii|iii|iv)\b", n, re.I):
        n = n.split(",", 1)[1]
    elif not last and len(n.split()) < 2:
        return ""
    toks = _norm(n.replace(".", "" if re.match(r"\s*\w\.\w\.", n) else " ")).split(" ")
    return toks[0] if toks and toks[0] != last else ""


def _name_parts(name: str) -> set[str]:
    """The words after the first name, hyphens split. Short ones (de, dit, Ann) say too little about who it is."""
    return {p for p in re.split(r"[ \-]+", _norm(PREFIX_RE.sub("", (name or "").strip())))[1:] if len(p) > 3}


def _firsts(e: dict, last: str) -> set[str]:
    """Every first name a record gives: LegiScan files "Tony Exum" with first_name "Thomas"."""
    return {_norm((e.get("first_name") or "").replace(".", "")).split(" ")[0], _first_name(e.get("name", ""), last)} - {""}


def _chamber(role, district) -> str:
    """LegiScan calls some senators "Rep"; the seat (SD-010) is right when the two disagree."""
    m = re.match(r"\s*([HS])D\b", str(district or ""), re.I)
    if m:
        return "Senate" if m.group(1).upper() == "S" else "House"
    return ROLE_CHAMBER.get(str(role or "").lower().rstrip("."), "")


def _same_first(a: str, b: str) -> bool:
    if not a or not b:
        return False
    short, long = sorted((a, b), key=len)
    return a == b or (len(short) >= 3 and long.startswith(short)) or (len(short) == 1 and long[0] == short) \
        or any(a in g and b in g for g in NICKNAMES)


def _district(d) -> str:
    if d is None:
        return ""
    s = str(d).strip().upper()
    if not s or s in ("AT-LARGE", "AL", "STATEWIDE"):
        return ""
    s = re.sub(r"^(HD|SD|LD|AD|H|S)(?=[\- \d])[\- ]*", "", s)
    s = s.lstrip("0")
    return s


def _same_seat(a, b) -> bool:
    """True when two spellings name one district: "CHESHIRE 13" and "HD-13-CHE", "6" and "HD-006B"."""
    def key(d):
        d = _district(d)
        word, num = re.search(r"[A-Z]{3,}", d), re.search(r"\d+", d)
        return (word.group(0)[:3] if word else "", num.group(0).lstrip("0") if num else "")
    return key(a) == key(b) != ("", "")


def _chamber_from_bill(bill_number: str, state: str) -> str:
    if state == "NE":
        return "Legislature"
    m = re.match(r"([A-Za-z]+)", bill_number or "")
    p = (m.group(1) if m else "").upper()
    if p.startswith("S"):
        return "Senate"
    if p.startswith(("H", "A")):
        return "House"
    return ""  # LD (Maine), J (NY joint) etc.: chamber unknown, resolve across chambers


COMMITTEE_WORDS = {"committee", "rules", "judiciary", "appropriations", "finance", "budget",
                   "services", "resources", "ways", "means", "affairs", "education", "health",
                   "commerce", "agriculture", "transportation", "energy", "labor", "government"}


def _looks_like_committee(name: str) -> bool:
    toks = set(_norm(name).split(" "))
    return bool(toks & COMMITTEE_WORDS)


def _entries_for_bill(bill: dict) -> list[dict]:
    """Normalise whatever sponsor data a bill carries into entries."""
    out = []
    structured = bill.get("sponsorships")
    if isinstance(structured, list) and structured:
        for s in structured:
            if not isinstance(s, dict) or not (s.get("name") or s.get("last_name")):
                continue
            if not s.get("people_id") and not s.get("bioguide_id") and _looks_like_committee(s.get("name", "")):
                continue
            out.append({
                "name": s.get("name", ""),
                "first_name": s.get("first_name", ""),
                "last_name": s.get("last_name", ""),
                "party": s.get("party", ""),
                "state": (s.get("state") or bill.get("state") or "").upper(),
                "district": s.get("district", ""),
                "chamber": _chamber(s.get("role"), s.get("district")) or s.get("chamber", ""),
                "bioguide_id": s.get("bioguide_id", ""),
                "people_id": s.get("people_id"),
                "role": s.get("type", "primary"),
            })
        return out
    legacy = bill.get("sponsors")
    # Federal: the legacy list came from a descendant XPath that merged
    # amendment sponsors into the bill's sponsors. Never trust it; only the
    # structured sponsorships from the corrected GovInfo parser count.
    if (bill.get("state") or "").upper() == "US":
        return out
    if isinstance(legacy, list) and legacy:
        for idx, s in enumerate(legacy):
            if not isinstance(s, dict) or not s.get("name"):
                continue
            if _looks_like_committee(s["name"]):
                continue
            m = BRACKET_RE.search(s["name"])
            out.append({
                "name": s["name"], "first_name": "", "last_name": "",
                "party": s.get("party", ""),
                "state": (s.get("state") or (m.group(2) if m else "") or bill.get("state") or "").upper(),
                "district": (m.group(3) if m and m.group(3) else ""),
                "chamber": ROLE_CHAMBER.get(PREFIX_RE.match(s["name"]).group(1).lower().rstrip(".") if PREFIX_RE.match(s["name"]) else "", ""),
                "bioguide_id": s.get("bioguide_id", ""),
                "people_id": None,
                "role": s.get("type") or ("primary" if idx == 0 else "cosponsor"),
            })
        return out
    text = bill.get("sponsor")
    if isinstance(text, str) and text.strip() and text.strip() != "N/A" and not _looks_like_committee(text):
        m = re.match(r"^(.*?)\s*(?:\(([A-Za-z]+)\))?\s*$", text.strip())
        out.append({
            "name": m.group(1) if m else text, "first_name": "", "last_name": "",
            "party": (m.group(2) if m and m.group(2) else ""),
            "state": (bill.get("state") or "").upper(),
            "district": "",
            "chamber": _chamber_from_bill(bill.get("billNumber", ""), (bill.get("state") or "").upper()),
            "bioguide_id": "", "people_id": None, "role": "primary",
        })
    return out


FED_TYPE_PATH = {"HR": "house-bill", "S": "senate-bill", "HJRES": "house-joint-resolution",
                 "SJRES": "senate-joint-resolution", "HCONRES": "house-concurrent-resolution",
                 "SCONRES": "senate-concurrent-resolution", "HRES": "house-resolution", "SRES": "senate-resolution"}
ORDINAL = {1: "st", 2: "nd", 3: "rd"}


def _source_url(bill: dict) -> str:
    u = bill.get("sourceUrl") or bill.get("url") or ""
    if u:
        return u
    # Federal bills from GovInfo sometimes carry no URL; congress.gov has a
    # stable, predictable address we can derive from the bill id.
    m = re.match(r"^US-(\d+)-([A-Z]+)(\d+)$", bill.get("billId") or "")
    if m:
        congress, btype, num = int(m.group(1)), m.group(2), m.group(3)
        path = FED_TYPE_PATH.get(btype)
        if path:
            suffix = "th" if 10 <= congress % 100 <= 20 else ORDINAL.get(congress % 10, "th")
            return f"https://www.congress.gov/bill/{congress}{suffix}-congress/{path}/{num}"
    return ""


PARTY_NORMAL = {"d": "Democratic", "democrat": "Democratic", "democratic": "Democratic",
                "r": "Republican", "republican": "Republican",
                "i": "Independent", "independent": "Independent", "id": "Independent",
                "l": "Libertarian", "libertarian": "Libertarian", "g": "Green", "green": "Green",
                "np": "Nonpartisan", "nonpartisan": "Nonpartisan", "n": "Nonpartisan"}


def _party(p) -> str:
    key = (p or "").strip().lower()
    return PARTY_NORMAL.get(key, (p or "").strip())


def _slug(legislator_id: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", (legislator_id or "").lower())
    return re.sub(r"-+", "-", s).strip("-")


def build_records(bills: list[dict], legislators: list[dict], seats: list[dict] | None = None,
                  rollcalls: dict | None = None):
    """Return (records_json_dict, unmatched_list).

    rollcalls: {"rollcalls": {key: {...,"votes":[...]}}, "people": {people_id: {...}}}
    from data/rollcalls.json. Votes are joined with the same conservative
    resolve() used for sponsorships; unresolvable voters are counted, not guessed.
    """
    by_bioguide: dict[str, dict] = {}
    by_surname: dict[tuple, list] = defaultdict(list)   # state, level, last name
    by_part: dict[tuple, list] = defaultdict(list)      # state, level, chamber, one word of the surname
    recs: dict[str, dict] = {}

    for leg in legislators:
        if not isinstance(leg, dict):
            continue
        lid = leg.get("legislator_id") or ""
        if not lid:
            continue
        st = (leg.get("state") or "").upper()
        ch = leg.get("chamber") or ""
        ln = _last_name(leg.get("name", ""))
        rec = {
            "slug": _slug(lid), "legislator_id": lid,
            "name": leg.get("name", ""), "party": _party(leg.get("party", "")),
            "state": st, "chamber": ch, "district": _district(leg.get("district")),
            "level": leg.get("level", ""), "office": leg.get("office", ""),
            "bioguide_id": leg.get("bioguide_id", "") or "",
            "photo_url": leg.get("photo_url"),
            "counts": {"total": 0, "primary": 0, "cosponsor": 0, "anti": 0, "pro": 0, "monitor": 0,
                       "votes": 0, "votes_yea": 0, "votes_nay": 0},
            "sponsorships": [],
            "votes": [],
            "topics": [],
            "_seen": set(),
            "_seen_votes": set(),
        }
        recs[lid] = rec
        if rec["bioguide_id"]:
            by_bioguide[rec["bioguide_id"]] = rec
        if ln:
            by_surname[(st, leg.get("level", ""), ln)].append(rec)
        for part in _name_parts(leg.get("name", "")):
            by_part[(st, leg.get("level", ""), ch, part)].append(rec)

    # NOTE: no ballot/election flag is derived here. data/seats.json marks every
    # seat as up in 2026 (staggered state senates and Senate classes are wrong),
    # and identifying incumbents as candidates next to a ranking is the fact
    # pattern the voter-guide rulings treat as campaign intervention.

    unmatched = []

    def fits(firsts: set, rec: dict, ln: str) -> bool:
        mine = _first_name(rec["name"], ln)
        return any(_same_first(f, mine) for f in firsts)

    def only(found: list) -> dict | None:
        return found[0] if len(found) == 1 else None

    def resolve(e: dict, level: str):
        if e.get("bioguide_id"):
            return by_bioguide.get(e["bioguide_id"])   # not on the roster: a former member, so nobody
        st, ch = e["state"], e["chamber"]
        if st in ("NE", "DC") and level == "State":
            ch = "Legislature"  # one chamber; LegiScan still says "Sen" or "Rep"

        def member(ln: str) -> dict | None:
            named = by_surname.get((st, level, ln), []) if st and ln else []
            if not named:
                return None
            firsts = _firsts(e, ln)
            here = [r for r in named if not ch or r["chamber"] == ch]
            seated = [r for r in here if ch and _same_seat(e.get("district"), r["district"])]
            if len(seated) == 1:
                r = seated[0]
                # A seat and a surname are not enough: relatives follow each other into a seat, and the new
                # member must not inherit the old one's votes. The first name has to fit, or be on the checked list.
                known = (st, " ".join((e.get("name") or "").lower().split()), r["name"].lower()) in ALIASES
                return r if not firsts or known or fits(firsts, r, ln) else None
            pool = seated or here or named   # nobody by that name in the chamber: the member may have moved to the other one
            if firsts:
                return only([r for r in pool if fits(firsts, r, ln)])
            # Only a surname to go on: it must be the only one, with nothing on the record against it.
            return only(pool) if here and not _district(e.get("district")) else None

        # LegiScan files Christian Manuel of Texas under the last name Hayes, so try both spellings.
        return member(_last_name(e.get("last_name"))) or member(_last_name(e.get("name", ""))) or renamed(e, st, level, ch)

    def renamed(e: dict, st: str, level: str, ch: str) -> dict | None:
        """Tasha Boerner Horvath became Tasha Boerner. Same seat, same first name, and a word of the surname in common."""
        firsts = _firsts(e, "")
        found = {id(r): r for part in _name_parts(e.get("name", "")) for r in by_part.get((st, level, ch, part), [])
                 if _same_seat(e.get("district"), r["district"]) and fits(firsts, r, "")}
        return only(list(found.values()))

    for b in bills:
        if not isinstance(b, dict):
            continue
        entries = _entries_for_bill(b)
        if not entries:
            continue
        bill_chamber = ""
        if (b.get("state") or "").upper() == "US":
            bn = (b.get("billNumber") or "").upper().replace(" ", "")
            bill_chamber = "Senate" if bn.startswith("S") else ("House" if bn.startswith("H") else "")
        bt = b.get("billType", "monitor")
        level = b.get("level") or ("Federal" if (b.get("state") or "").upper() == "US" else "State")
        for e in entries:
            # A primary sponsor cannot sit in the other chamber; treat a
            # mismatch as unresolvable rather than attribute it.
            if bill_chamber and e["role"] == "primary" and e.get("chamber") and e["chamber"] != bill_chamber:
                rec = None
            else:
                rec = resolve(e, level)
            if rec is not None and bill_chamber and rec["level"] == "Federal" and rec["chamber"] != bill_chamber and e["role"] == "primary":
                rec = None
            if rec is None:
                unmatched.append({
                    "billId": b.get("billId"), "state": e["state"], "chamber": e["chamber"],
                    "district": e.get("district", ""), "name": e["name"], "role": e["role"],
                })
                continue
            key = b.get("billId")
            if key in rec["_seen"]:
                continue
            rec["_seen"].add(key)
            role = "primary" if e["role"] == "primary" else "cosponsor"
            rec["sponsorships"].append({
                "billId": key, "billNumber": b.get("billNumber", ""), "state": (b.get("state") or "").upper(),
                "level": b.get("level", ""), "title": b.get("title", ""), "billType": bt,
                "category": b.get("category", ""), "status": b.get("status", ""),
                "isActive": b.get("isActive", ""), "role": role,
                "sourceUrl": _source_url(b),
                "lastActionDate": b.get("lastActionDate", "") or "",
            })
            c = rec["counts"]
            c["total"] += 1
            c[role] += 1
            if bt in c:
                c[bt] += 1

    # ---- Votes ----
    bills_by_id = {b.get("billId"): b for b in bills if isinstance(b, dict) and b.get("billId")}
    people = (rollcalls or {}).get("people") or {}
    people_by_session = (rollcalls or {}).get("people_by_session") or {}
    rc_map = (rollcalls or {}).get("rollcalls") or {}
    votes_unmatched = 0
    votes_unmatched_detail = []
    for key, rc in rc_map.items():
        if not isinstance(rc, dict):
            continue
        b = bills_by_id.get(rc.get("billId"))
        if not b:
            continue  # roll call for a bill we no longer track
        level = b.get("level") or ("Federal" if (b.get("state") or "").upper() == "US" else "State")
        bt = b.get("billType", "monitor")
        chamber = rc.get("chamber") or ""
        matched = []
        for v in rc.get("votes", []) or []:
            if not isinstance(v, dict) or v.get("vote") not in ("Yea", "Nay", "NV", "Absent", "Present"):
                continue
            if v.get("people_id") is not None:
                pid = str(v["people_id"])
                # The session the roll call belongs to is authoritative for who
                # that people_id was (district/chamber can change between sessions).
                p = (people_by_session.get(str(rc.get("session_id") or "")) or {}).get(pid) or people.get(pid)
                if not p:
                    votes_unmatched += 1
                    if len(votes_unmatched_detail) < 500:
                        votes_unmatched_detail.append({"rollCallKey": key, "billId": rc.get("billId"),
                                                       "people_id": pid, "reason": "no person record"})
                    continue
                entry = {"name": p.get("name", ""), "first_name": p.get("first_name", ""),
                         "last_name": p.get("last_name", ""), "state": (p.get("state") or rc.get("state") or "").upper(),
                         "district": p.get("district", ""),
                         "chamber": _chamber(p.get("role"), p.get("district")) or chamber,
                         "bioguide_id": "", "role": "vote"}
            else:
                entry = {"name": v.get("name", ""), "first_name": v.get("first_name", ""),
                         "last_name": v.get("last_name", ""), "state": (v.get("state") or "").upper(),
                         "district": v.get("district", ""), "chamber": chamber,
                         "bioguide_id": v.get("bioguide_id", ""), "role": "vote"}
            matched.append((v, entry, resolve(entry, level)))
        # Two voters who come out as one member are two people: the one in that member's seat keeps the vote.
        claims = defaultdict(list)
        for v, entry, rec in matched:
            if rec:
                claims[id(rec)].append((v["vote"], _same_seat(entry.get("district"), rec["district"])))
        for v, entry, rec in matched:
            if rec and len({vote for vote, _ in claims[id(rec)]}) > 1:
                seats = [vote for vote, seat in claims[id(rec)] if seat]
                if len(seats) != 1 or not _same_seat(entry.get("district"), rec["district"]):
                    rec = None
            if rec is None or (rec["level"] == "Federal" and chamber and rec["chamber"] != chamber):
                votes_unmatched += 1
                if len(votes_unmatched_detail) < 500:
                    votes_unmatched_detail.append({"rollCallKey": key, "billId": rc.get("billId"),
                                                   "name": entry.get("name", ""), "state": entry.get("state", ""),
                                                   "chamber": entry.get("chamber", ""), "district": entry.get("district", ""),
                                                   "reason": "unresolved" if rec is None else "chamber mismatch"})
                continue
            vkey = (key, rec["legislator_id"])
            if vkey in rec["_seen_votes"]:
                continue
            rec["_seen_votes"].add(vkey)
            rec["votes"].append({
                "billId": b.get("billId"), "billNumber": b.get("billNumber", ""), "state": (b.get("state") or "").upper(),
                "level": level, "title": b.get("title", ""), "billType": bt, "category": b.get("category", ""),
                "rollCallKey": key, "date": rc.get("date", "") or "", "motion": rc.get("desc", "") or "",
                "chamber": chamber, "vote": v["vote"], "passed": rc.get("passed"),
                "yea": rc.get("yea", 0), "nay": rc.get("nay", 0), "sourceUrl": rc.get("sourceUrl", "") or "",
            })
            c = rec["counts"]
            c["votes"] += 1
            if v["vote"] == "Yea":
                c["votes_yea"] += 1
            elif v["vote"] == "Nay":
                c["votes_nay"] += 1

    legislators_out = []
    with_records = 0
    total_sp = 0
    total_votes = 0
    for rec in recs.values():
        rec.pop("_seen", None)
        rec.pop("_seen_votes", None)
        rec["votes"].sort(key=lambda s: s.get("date") or "", reverse=True)
        rec["topics"] = sorted({s.get("category") for s in rec["sponsorships"] if s.get("category")} |
                               {s.get("category") for s in rec["votes"] if s.get("category")})
        total_votes += rec["counts"]["votes"]
        rec["sponsorships"].sort(key=lambda s: s.get("lastActionDate") or "", reverse=True)
        if rec["counts"]["total"] or rec["counts"]["votes"]:
            with_records += 1
            total_sp += rec["counts"]["total"]
        legislators_out.append(rec)
    legislators_out.sort(key=lambda r: (-(r["counts"]["total"] + r["counts"]["votes"]), r["name"]))

    classified = [b for b in bills if isinstance(b, dict) and b.get("billType") in ("anti", "pro")]
    classified_with_sponsors = sum(1 for b in classified if b.get("sponsorships") or b.get("sponsor") or b.get("sponsors"))
    return ({
        "summary": {
            "legislators": len(legislators_out), "with_records": with_records,
            "sponsorships": total_sp, "votes": total_votes,
            "classified_bills": len(classified), "classified_bills_with_sponsor_data": classified_with_sponsors,
            "unmatched": len(unmatched), "votes_unmatched": votes_unmatched,
        },
        "legislators": legislators_out,
    }, unmatched + [dict(u, kind="vote") for u in votes_unmatched_detail])


# ---------------------------------------------------------------- scorecard
# Counts of official acts on bills SAFE Action classifies as pro- or
# anti-science. Deliberately arithmetic: no weights, no grades, every number
# traceable to rows on the legislator's record page. Legislators with no
# classified activity are still listed (zeros) so coverage is equal.

PASSAGE_RE = re.compile(r"on passage|passed|on agreeing|concur|final passage|bill passed|third reading", re.I)


def _one_vote_per_bill(votes: list[dict]) -> list[dict]:
    """Collapse a legislator's votes to at most one per bill.

    Bills can have many roll calls (HR 5371 had 21, mostly cloture and
    motions). Counting each would let one bill dominate a tally. The vote on
    final passage is used when there is one; otherwise the most recent
    recorded vote on that bill.
    """
    best: dict = {}
    for v in votes:
        key = v.get("billId")
        if not key or v.get("vote") not in ("Yea", "Nay"):
            continue
        is_passage = bool(PASSAGE_RE.search(v.get("motion") or ""))
        cur = best.get(key)
        if cur is None:
            best[key] = (is_passage, v.get("date") or "", v)
            continue
        cur_passage, cur_date, _ = cur
        if (is_passage and not cur_passage) or (is_passage == cur_passage and (v.get("date") or "") > cur_date):
            best[key] = (is_passage, v.get("date") or "", v)
    return [x[2] for x in best.values()]


def build_scorecard(records: dict) -> dict:
    rows = []
    sponsor_bill_ids = set()
    vote_bill_ids = set()
    for r in records.get("legislators", []):
        pro_s = anti_s = pro_primary = anti_primary = 0
        for s in r.get("sponsorships", []):
            if s.get("billType") == "pro":
                pro_s += 1
                if s.get("role") == "primary":
                    pro_primary += 1
            elif s.get("billType") == "anti":
                anti_s += 1
                if s.get("role") == "primary":
                    anti_primary += 1
            if s.get("billType") in ("pro", "anti") and s.get("billId"):
                sponsor_bill_ids.add(s["billId"])
        v_for_pro = v_against_pro = v_for_anti = v_against_anti = 0
        for v in _one_vote_per_bill(r.get("votes", [])):
            bt, vote = v.get("billType"), v.get("vote")
            if bt == "pro":
                if vote == "Yea":
                    v_for_pro += 1
                elif vote == "Nay":
                    v_against_pro += 1
            elif bt == "anti":
                if vote == "Yea":
                    v_for_anti += 1
                elif vote == "Nay":
                    v_against_anti += 1
            if bt in ("pro", "anti") and v.get("billId"):
                vote_bill_ids.add(v["billId"])
        by_topic = {}
        for s in r.get("sponsorships", []):
            if s.get("billType") in ("pro", "anti") and s.get("category"):
                t = by_topic.setdefault(s["category"], {"pro": 0, "anti": 0, "sponsored": 0, "primary": 0, "votes": 0})
                t[s["billType"]] += 1
                t["sponsored"] += 1
                if s.get("role") == "primary":
                    t["primary"] += 1
        for v in _one_vote_per_bill(r.get("votes", [])):
            bt, vote, cat = v.get("billType"), v.get("vote"), v.get("category")
            if bt not in ("pro", "anti") or not cat or vote not in ("Yea", "Nay"):
                continue
            t = by_topic.setdefault(cat, {"pro": 0, "anti": 0, "sponsored": 0, "primary": 0, "votes": 0})
            # a Yea on a pro bill or a Nay on an anti bill counts as a pro-science act, and vice versa
            if (bt == "pro") == (vote == "Yea"):
                t["pro"] += 1
            else:
                t["anti"] += 1
            t["votes"] += 1
        pro_acts = pro_s + v_for_pro + v_against_anti
        anti_acts = anti_s + v_for_anti + v_against_pro
        rows.append({
            "slug": r["slug"], "name": r["name"], "party": r.get("party", ""), "state": r.get("state", ""),
            "chamber": r.get("chamber", ""), "district": r.get("district", ""), "level": r.get("level", ""),
            "office": r.get("office", ""),
            "pro_sponsored": pro_s, "pro_primary": pro_primary,
            "anti_sponsored": anti_s, "anti_primary": anti_primary,
            "votes_for_pro": v_for_pro, "votes_against_pro": v_against_pro,
            "votes_for_anti": v_for_anti, "votes_against_anti": v_against_anti,
            "pro_acts": pro_acts, "anti_acts": anti_acts, "net": pro_acts - anti_acts,
            "by_topic": by_topic,
        })
    scored = [x for x in rows if x["pro_acts"] or x["anti_acts"]]
    total_sponsorships = sum(x["pro_sponsored"] + x["anti_sponsored"] for x in rows)
    total_primary = sum(x["pro_primary"] + x["anti_primary"] for x in rows)
    total_votes = sum(
        x["votes_for_pro"] + x["votes_against_pro"] + x["votes_for_anti"] + x["votes_against_anti"] for x in rows
    )
    return {
        "summary": {
            "legislators": len(rows), "with_classified_activity": len(scored),
            "classified_bills": (records.get("summary") or {}).get("classified_bills", 0),
            "classified_bills_with_sponsor_data": (records.get("summary") or {}).get("classified_bills_with_sponsor_data", 0),
            "pro_acts": sum(x["pro_acts"] for x in rows), "anti_acts": sum(x["anti_acts"] for x in rows),
            "sponsorships": total_sponsorships, "primary": total_primary,
            "cosponsor": total_sponsorships - total_primary, "votes": total_votes,
            "bills_with_sponsor_data": len(sponsor_bill_ids), "bills_with_roll_calls": len(vote_bill_ids),
        },
        "method": (
            "Each row counts official acts on bills SAFE Action has classified as pro-science or anti-science: "
            "sponsorships and cosponsorships, plus recorded roll-call votes. A pro-science act is sponsoring a "
            "pro-science bill, voting Yea on one, or voting Nay on an anti-science bill. An anti-science act is "
            "the reverse. Each bill counts at most once per legislator as a vote: the vote on final passage when "
            "there is one, otherwise the most recent recorded vote on that bill, so procedural roll calls cannot "
            "inflate a count. Sponsoring and cosponsoring count the same; primary sponsorships are shown "
            "separately. Counts are unweighted and every count links to the bills and votes behind it. "
            "Classifications apply to bills and are published with the bill list. Every legislator in the "
            "database is counted the same way, in every year, regardless of party or seat. A zero means no "
            "tracked act matched, not that the legislator was reviewed and found neutral; coverage of sponsor "
            "and vote data is still growing and is shown above. An act that cannot be attributed to exactly one "
            "legislator is left out and logged for review, never guessed. Counts start with the 119th Congress and "
            "the 2025-2026 state sessions, including bills that have since died; each act's date is on the "
            "record page. Bill classifications come from a keyword pass plus an independent review by Claude "
            "Sonnet with a 0.70 confidence threshold; each bill's classification evidence is published with the "
            "bill. Legislators with the same count share a rank; order within a tie is alphabetical and carries "
            "no meaning. The scorecard is refreshed nightly from LegiScan, GovInfo, and Open States."
        ),
        "legislators": rows,
    }
