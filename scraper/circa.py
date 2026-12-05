"""Circa Sports contest parsers: Circa Million (ATS) and Circa Survivor.

Circa Million: 5 picks/week vs Circa's own spread. Selections carry the line inline
  ("3. PACKERS -3½"), so each pick is self-contained — no separate scored card needed.
  Scoring: cover 1, push 0.5, loss 0 (matches the posted standings).

Circa Survivor: one team/week to win straight up (shown as "PK"). Loss eliminates.
  Tie handling is set by grade_tie_is_out (see survivor_grade) — confirm against Circa's rules.
"""
import re
from collections import Counter
from .teams import TEAMS, to_abbr

_ALT = "|".join(re.escape(n) for n in sorted(TEAMS, key=len, reverse=True))
_HALF = {"½": .5, "-½": -.5}


def _num(tok):
    tok = tok.replace("+", "")
    if tok in ("½", "-½"):
        return -0.5 if tok.startswith("-") else 0.5
    if tok.endswith("½"):
        tok = tok[:-1] + ".5"
    try:
        return float(tok)
    except ValueError:
        return None


# ---------------- Circa Million ----------------
# "3. PACKERS -3½"  /  "22. JAGUARS +2½"  /  "17. EAGLES -7"  /  "18. TITANS PK"
_MPICK = re.compile(rf"\d+\.\s+(?P<team>{_ALT})\s+(?P<line>PK|[+-]?(?:\d+(?:½|\.5)?|½|\.5))", re.I)


def parse_million_selections(text):
    """[{id, picks:[{abbr, line}]}] plus the count table. One row per entry; picks carry the spread."""
    entries, seen = [], set()
    table = Counter()
    body, _, tail = text.partition("Team Count") if "Team Count" in text else text.partition("TEAM COUNT")
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.upper().startswith(("ENTRY NAME", "CIRCA SPORTS", "WEEK ")):
            continue
        picks = [{"abbr": to_abbr(m["team"]), "line": 0.0 if m["line"].upper() == "PK" else _num(m["line"])}
                 for m in _MPICK.finditer(line)]
        picks = [p for p in picks if p["abbr"]]
        if not picks:
            continue
        m = re.match(r"^(.*?)\s+\d+\.\s", line)
        name = (m.group(1) if m else line).strip()
        eid = name.upper()
        if eid in seen:
            continue
        seen.add(eid)
        entries.append({"id": eid, "picks": picks})
        for p in picks:
            table[p["abbr"]] += 1
    return entries, dict(table)


def grade_million(pick, scores):
    """cover/push/loss for one {abbr,line} pick against a straight ESPN score map."""
    g = scores.get(pick["abbr"])
    if not g or g.get("home_score") is None or g.get("state") == "pre":
        return {"res": None, "final": False}
    mine = g["home_score"] if g["home"] == pick["abbr"] else g["away_score"]
    theirs = g["away_score"] if g["home"] == pick["abbr"] else g["home_score"]
    adj = mine + pick["line"] - theirs
    return {"res": "W" if adj > 0 else "L" if adj < 0 else "P", "final": g["state"] == "post",
            "live": g["state"] == "in", "mine": mine, "theirs": theirs}


# ---------------- Circa Survivor ----------------
# multi-column: "!!DNANA-10 12. BUCS PK  FOXY ODDS-2 30. CHIEFS PK  PATRICE PG-5 12. BUCS PK"
_SV = re.compile(rf"(?P<name>\S.*?)\s+\d+\.\s+(?P<team>{_ALT})\s+PK", re.I)


# Circa occasionally prints an entry's -N suffix glued to the next pick's game number:
#   "...GOLD-PANNING-GAMBLER-108. PATRIOTS PK..."  =>  entry "-10", pick "8. PATRIOTS".
# A pick game number is 1-2 digits; an entry suffix is 1-2 digits. When we see "-DDD." (3 digits)
# or "-DDDD." we split off the trailing 1-2 digits that begin a valid " N. TEAM PK".
_GLUE = re.compile(rf"(-\d{{1,2}})(\d{{1,2}})\.\s+({_ALT})\s+PK", re.I)


# Other glue order seen (Grandissimo Week 1): "SPORTSCARDSPLUSMYRTL22-1. CHARGERS PK"
#   => entry "SPORTSCARDSPLUSMYRTL-1", pick "22. CHARGERS". Name ends in a letter, then game number, then -N.
_GLUE2 = re.compile(rf"([A-Za-z])(\d{{1,2}})(-\d{{1,2}})\.\s+({_ALT})\s+PK", re.I)


def _deglue(line):
    line = _GLUE2.sub(lambda m: f"{m.group(1)}{m.group(3)} {m.group(2)}. {m.group(4)} PK", line)
    return _GLUE.sub(lambda m: f"{m.group(1)} {m.group(2)}. {m.group(3)} PK", line)


def parse_survivor_selections(text):
    """[{id, pick}] + count table. Splits the 3-column layout by matching name+team+PK repeatedly."""
    entries, seen = [], set()
    table = Counter()
    for raw in text.splitlines():
        raw = _deglue(raw)
        line = raw.strip()
        if not line or line.upper().startswith(("ENTRY NAME", "CIRCA SURVIVOR", "CIRCA GRANDISSIMO", "WEEK ")):
            continue
        for m in _SV.finditer(line):
            ab = to_abbr(m["team"])
            if not ab:
                continue
            eid = m["name"].strip().upper()
            if eid in seen:
                continue
            seen.add(eid)
            entries.append({"id": eid, "pick": ab})
            table[ab] += 1
    return entries, dict(table)


def parse_survivor_availability(pdf, anon=None):
    """Circa's availability grid -> {entry id: [teams used]} by reading X marks against column x-positions.

    Rows whose ENTRY NAME cell is blank (Circa left the names off the week 7 Grandissimo sheet) can't be
    keyed by name; their used-team lists are appended to `anon` when a list is passed, so the caller can
    work out whose they are (see resolve_anonymous)."""
    fix = {"WAS": "WSH", "LA": "LAR", "AZ": "ARI"}
    out = {}
    for page in pdf.pages:
        words = page.extract_words(use_text_flow=False)
        hdrs = [w for w in words if w["text"] == "ENTRY"]
        if not hdrs:
            continue
        top = hdrs[0]["top"]
        cols = [(fix.get(w["text"], w["text"]), (w["x0"] + w["x1"]) / 2)
                for w in words if abs(w["top"] - top) < 3 and w["text"] not in ("ENTRY", "NAME")]
        if not cols:
            continue
        name_right = min(c[1] for c in cols) - 14
        rows = {}
        for w in words:
            if w["top"] <= top + 3:
                continue
            rows.setdefault(round(w["top"]), []).append(w)
        for _, ws in sorted(rows.items()):
            name = " ".join(w["text"] for w in sorted(ws, key=lambda w: w["x0"]) if w["x0"] < name_right).strip()
            used = []
            for w in ws:
                if w["x0"] >= name_right and w["text"].upper() == "X":
                    c = (w["x0"] + w["x1"]) / 2
                    used.append(min(cols, key=lambda col: abs(col[1] - c))[0])
            if not name:
                if used and anon is not None:
                    anon.append(used)
                continue
            out[name.upper()] = used
    return out


def _expected_total(words):
    """Total entries on an availability sheet, from its own header: the TEAM AVAILABILITY row gives, per
    team, how many entries have not used it, and the next row gives the same as a percentage, so
    count / percentage is the field size. None unless every team agrees (so nothing is ever guessed)."""
    anchors = [w for w in words if w["text"] == "AVAILABILITY"]
    if not anchors:
        return None
    top = anchors[0]["top"]
    nums = sorted((w for w in words if abs(w["top"] - top) < 3 and re.fullmatch(r"\d+", w["text"])),
                  key=lambda w: w["x0"])
    pcts = sorted((w for w in words if re.fullmatch(r"\d+(?:\.\d+)?%", w["text"]) and 0 < w["top"] - top < 20),
                  key=lambda w: w["x0"])
    if not nums or len(nums) != len(pcts):
        return None
    totals = {round(int(n["text"]) / (float(p["text"][:-1]) / 100)) for n, p in zip(nums, pcts)
              if int(n["text"]) > 0 and float(p["text"][:-1]) > 0}
    return totals.pop() if len(totals) == 1 else None


def expected_total(pdf):
    return _expected_total(pdf.pages[0].extract_words(use_text_flow=False)) if pdf.pages else None


def _tol(n):
    return max(3, int(n * 0.03))


def plausible_survivors(used_ids, prev_ids, expected_ids):
    """Can a short availability list be trusted? Everyone on it must have been alive last week, and its
    size must be close to the entries whose last pick actually won (a few entries that missed a pick
    stay alive, so not exact). Both come from data we already hold, independent of this PDF."""
    used, prev, exp = set(used_ids), set(prev_ids or ()), set(expected_ids or ())
    if not used or not exp:
        return False
    if prev and not used <= prev:
        return False
    return abs(len(used) - len(exp)) <= _tol(len(exp))


def plausible_picks(pick_ids, used_ids):
    """A short selections list is trusted when it is made of this week's availability entries and nearly
    all of them picked (a few can miss the deadline)."""
    picks, used = set(pick_ids), set(used_ids or ())
    if not picks or not used:
        return False
    # a couple of names ending in a digit come out of the selections sheet with an extra digit
    # (RTOWNSPORTSSYNDICATE-2 -> -22), so allow a few ids that are not on the list
    if len(picks - used) > _tol(len(picks)):
        return False
    return len(picks & used) >= len(used) - _tol(len(used))


def resolve_anonymous(rows, prev_used, prev_picks):
    """Name the blank-name rows of an availability sheet. A surviving entry's used teams are exactly
    last week's used teams plus the pick it just won with, so each row is matched to the entry whose
    expected set equals it. Returns {entry id: [teams]} or None unless every row matches exactly one
    still-unclaimed entry (an ambiguous or missing match is never guessed)."""
    cand = {e["id"]: set(prev_used[e["id"]]) | {e["pick"]}
            for e in prev_picks if e["id"] in prev_used}
    out = {}
    for used in rows:
        hits = [k for k, v in cand.items() if v == set(used) and k not in out]
        if len(hits) != 1:
            return None
        out[hits[0]] = used
    return out


# ---------------- Circa Million standings ----------------
# "1T  3Whiffsand6-2  5  5-0-0-0  5.00"  (place, entry(may have spaces), #picks, W-L-T-P, points)
# quarter-winner PDFs add a trailing prize column on the top rows: "1  WILD TERPS-1  20  17-2-1-0  17.50  $150,000.00"
# place can carry a thousands comma once the field passes 1,000 entries: "1,931T", "5,787T"
_MSTAND = re.compile(r"^(?P<place>[\d,]+T?)\s+(?P<id>.+?)\s+(?P<np>\d+)\s+(?P<w>\d+)-(?P<l>\d+)-(?P<t>\d+)-(?P<p>\d+)\s+(?P<pts>\d+(?:\.\d+)?)(?:\s+\$[\d,]+(?:\.\d+)?)?$")


def parse_million_standings(text):
    rows = []
    for raw in text.splitlines():
        m = _MSTAND.match(raw.strip())
        if m:
            rows.append({"place": m["place"], "id": m["id"].strip().upper(),
                         "w": int(m["w"]), "l": int(m["l"]), "t": int(m["t"]), "c": int(m["p"]),
                         "pts": float(m["pts"])})
    return rows
