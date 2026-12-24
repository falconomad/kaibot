"""Pre-registration of a rule before its first run (decision 15 sections 5 and 7, Gate A).

A rule's reasons and settings are written down and committed BEFORE any test of it runs, so the test cannot
shape them. The file is `docs/prereg/<rule>.md`, copied from `docs/prereg/TEMPLATE.md`: hypothesis, who is on
the other side of the trade, the published evidence, frozen settings, at most five neighbours for the plateau
check, fill model, pass marks, date.

`require(rule)` is the one call a walk-forward makes before it runs anything:

    prereg_sha = prereg.require(args.rule)     # raises PreregError with a plain message, or returns the sha256

and it logs that hash with the trial row and the report. It fails when the file is missing, still has template
placeholders (`<<...>>`), lacks a section, names more than five neighbours, or (in a git checkout) is not
committed exactly as it is on disk. The hash is of the committed file, so any later edit shows.

Two layouts are accepted. The template's (a `Rule`/`Status`/`Date` list, one heading per section) and the
long numbered layout of `docs/prereg/trend_momentum.md` (the rule in the title, "## 1. Hypothesis, and who is
on the other side", "## 2. Frozen construction", neighbours as a table, sources inside section 1, a date like
"12 November 2026"). A heading may cover several sections. A file without a `Status` line counts as
pre-registered.

Amendments (issue #161). A pre-registration may be amended only by APPENDING dated sections headed
"## Amendment <n> (...)", each committed. `load` reads the file's git history: `versions` holds the hash of every
committed version, oldest first, and whether today's file is that version plus amendments only;
`first_committed_at` is the first commit. `accepts(sha)` is true for today's hash and for every earlier version
that today's file only amends, so trial rows logged before an amendment stay attributable to the rule (gate v2
reports them as `amended_since_logged_runs`); any other edit of the text makes a logged hash unknown.

A pre-registration written AFTER the first run is marked `Status: retroactive`. `require` accepts it (the run
is logged with its hash) and `Prereg.retroactive` is true: gate v2 never lets such a rule pass Gate B.

Hindsight (gate v3.1, decision 18, #701). `amendment_log` holds, for every "## Amendment n" of today's file, the
time of the first commit that carried it. Gate v3.1 compares that time with the rule's first logged run and prints
"hindsight" in the verdict when any amendment was committed after it (`gate_v3.hindsight`). The test is the commit
time, not the amendment's wording: an amendment's own words can say "before any run" of one kind while results
of another kind were already in.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PREREG_DIR = Path("docs") / "prereg"
MAX_NEIGHBOURS = 5
SECTIONS = {  # key -> the name used in messages (the template's heading)
    "hypothesis": "hypothesis",
    "other_side": "who is on the other side",
    "evidence": "published evidence",
    "settings": "frozen settings",
    "neighbours": "neighbours",
    "fill_model": "fill model",
    "pass_marks": "pass marks",
}
_ALIASES = {  # key -> what a heading may contain (case-insensitive, after a leading "1." is dropped)
    "hypothesis": ("hypothesis",),
    "other_side": ("other side",),
    "evidence": ("published evidence", "evidence"),
    "settings": ("frozen settings", "frozen construction"),
    "neighbours": ("neighbours", "neighbors"),
    "fill_model": ("fill model",),
    "pass_marks": ("pass marks",),
}
_SOURCES = re.compile(r"^(?:Sources?:|Source of the construction:).*?(?=\n\s*\n|\Z)", re.M | re.S)
_TITLE_RULE = re.compile(r"^#\s+Pre-registration:\s*`?(?P<rule>[a-z][a-z0-9_]*)`?", re.M)
_TABLE_ROW = re.compile(r"^\s*\|(?P<cells>.+)\|\s*$", re.M)
_PLACEHOLDER = re.compile(r"<<.*?>>|<<|>>", re.S)
_FIELD = re.compile(r"^\s*[-*]\s*\*\*(?P<key>[^:*]+):\*\*\s*(?P<value>.*?)\s*$", re.M)
_AMENDMENT = re.compile(r"^##\s+Amendment\s+\d+\b.*$", re.M)
_ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(?P<item>.+?)\s*$", re.M)


class PreregError(RuntimeError):
    """The rule may not run: its pre-registration is missing, unfinished or not committed."""


@dataclass(frozen=True)
class Prereg:
    rule: str
    path: Path
    sha256: str  # of the file's bytes
    status: str  # "pre-registered" | "retroactive"
    date: date
    neighbours: tuple[str, ...]
    sections: dict[str, str]
    committed_at: datetime | None  # last commit that touched the file; None when git was not asked
    first_committed_at: datetime | None = None  # first commit of the file (the pre-registration itself)
    versions: tuple[tuple[str, datetime, bool], ...] = ()  # (sha256, committed_at, amended_only), oldest first
    amendments: tuple[str, ...] = ()  # the "## Amendment n" headings of today's file
    # #701: (heading, the first commit that carried it; None when git was not asked or no commit has it)
    amendment_log: tuple[tuple[str, datetime | None], ...] = ()
    # #705: did anything that shaped the design read the hold-out (2025-01-01 on)? None: not declared
    design_saw_holdout: bool | None = None
    # #1242 (decision 23 row 3): this rule is its family's ONE primary hypothesis, judged at N = 1 (None: not said)
    primary: bool | None = None
    # the first committed version that declared `primary: true` (None: git not asked, or no commit has it)
    primary_declared_at: datetime | None = None

    @property
    def retroactive(self) -> bool:
        return self.status == "retroactive"

    def accepts(self, sha: str) -> bool:
        """`sha` is today's file, or an earlier committed version that today's file only amends."""
        return sha == self.sha256 or any(v == sha and amended for v, _, amended in self.versions)

    def summary(self) -> dict:
        return {"rule": self.rule, "sha256": self.sha256, "status": self.status, "date": self.date.isoformat(),
                "neighbours": list(self.neighbours),
                "committed_at": self.committed_at.isoformat() if self.committed_at else None,
                "first_committed_at": self.first_committed_at.isoformat() if self.first_committed_at else None,
                "amendments": list(self.amendments), "design_saw_holdout": self.design_saw_holdout,
                "primary": self.primary,
                "primary_declared_at": self.primary_declared_at.isoformat() if self.primary_declared_at else None,
                "amendment_log": [{"amendment": h, "committed_at": t.isoformat() if t else None}
                                  for h, t in self.amendment_log],
                "versions": [{"sha256": v, "committed_at": t.isoformat(), "amended_only": a}
                             for v, t, a in self.versions]}


def path_for(rule: str, root: Path | str | None = None) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", rule or ""):
        raise PreregError(f"{rule!r} is not a rule name (lower-case letters, digits and underscores)")
    return Path(root or ROOT) / PREREG_DIR / f"{rule}.md"


def _sections(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    parts = re.split(r"^##\s+(.+?)\s*$", text, flags=re.M)
    for title, body in zip(parts[1::2], parts[2::2], strict=False):
        head = re.sub(r"^\d+[.)]?\s*", "", title.strip().lower())
        for key, aliases in _ALIASES.items():
            if key not in out and any(a in head for a in aliases):
                out[key] = body.strip()
    if not out.get("evidence"):  # long layout: the sources are a paragraph of the hypothesis section
        found = [m.group(0) for b in out.values() for m in _SOURCES.finditer(b) if "docs/research/" in m.group(0)]
        if found:
            out["evidence"] = "\n\n".join(found)
    return out


def _neighbour_names(body: str) -> tuple[str, ...]:
    names = []
    rows = [m.group("cells") for m in _TABLE_ROW.finditer(body)]
    for cells in rows[1:]:  # a table: the first row is the header; a row of dashes separates it
        first = cells.split("|")[0].strip()
        if not first or set(first) <= set("-: "):
            continue
        tick = re.match(r"`([^`]+)`", first)
        names.append(tick.group(1) if tick else first)
    for m in _ITEM.finditer(body):
        item = m.group("item")
        if item.lower().startswith("none"):  # "- none": the rule has no neighbours
            continue
        tick = re.match(r"`([^`]+)`", item)
        names.append(tick.group(1) if tick else item.split(":")[0].strip())
    return tuple(names)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20)


def _check_committed(path: Path, root: Path) -> datetime:
    rel = path.relative_to(root).as_posix()
    try:
        tracked = _git(root, "ls-files", "--error-unmatch", "--", rel)
        inside = _git(root, "rev-parse", "--is-inside-work-tree")
    except (OSError, subprocess.SubprocessError) as e:
        raise PreregError(f"cannot check that {rel} is committed (git did not run: {e})") from None
    if inside.returncode != 0:
        raise PreregError(f"cannot check that {rel} is committed: {root} is not a git checkout. Run the test "
                          "from a clone of the repository.")
    if tracked.returncode != 0:
        raise PreregError(f"{rel} exists but is not committed. Commit it before the first run: the hash that is "
                          "logged must be the hash of a committed file.")
    if _git(root, "status", "--porcelain", "--", rel).stdout.strip():
        raise PreregError(f"{rel} has changes that are not committed. Commit them (or undo them) before the run.")
    when = _git(root, "log", "-1", "--format=%cI", "--", rel).stdout.strip()
    if not when:
        raise PreregError(f"{rel} is staged but has never been committed. Commit it before the first run.")
    return datetime.fromisoformat(when)


def amended_only(old: str, new: str) -> bool:
    """`new` is `old` with dated "## Amendment n" sections appended and nothing else changed."""
    if old == new:
        return True
    if not new.startswith(old.rstrip()):
        return False
    tail = new[len(old.rstrip()):]
    if not tail.startswith("\n"):
        return False  # an amendment starts on a line of its own, never glued onto the last line
    rest = tail.strip()
    heads = [ln for ln in rest.splitlines() if ln.startswith("#")]
    return bool(rest) and rest.startswith("## Amendment") and all(_AMENDMENT.match(h) for h in heads)


def _history(path: Path, root: Path) -> list[tuple[datetime, bytes]]:
    """Every committed version of the file, oldest first: (commit time, the file's bytes at that commit)."""
    rel = path.relative_to(root).as_posix()
    log = _git(root, "log", "--format=%H %cI", "--", rel).stdout.split("\n")
    out = []
    for line in reversed([x for x in log if x.strip()]):
        commit, when = line.split(" ", 1)
        raw = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{rel}"], capture_output=True,
                             timeout=20).stdout
        out.append((datetime.fromisoformat(when.strip()), raw))
    return out


def _versions(path: Path, root: Path, text: str,
              history: list[tuple[datetime, bytes]] | None = None) -> tuple[tuple[str, datetime, bool], ...]:
    """Every committed version of the file, oldest first: (sha256, commit time, today's file only amends it)."""
    return tuple((hashlib.sha256(raw).hexdigest(), when, amended_only(raw.decode("utf-8", errors="replace"), text))
                 for when, raw in (history if history is not None else _history(path, root)))


def amendment_log(text: str, history: list[tuple[datetime, bytes]] | None = None,
                  ) -> tuple[tuple[str, datetime | None], ...]:
    """#701: per "## Amendment n" heading of today's file, the time of the first committed version (oldest first in
    `history`) that carries that heading on a line of its own; None when no committed version has it."""
    texts = [(t, raw.decode("utf-8", errors="replace").splitlines()) for t, raw in (history or [])]
    out = []
    for m in _AMENDMENT.finditer(text):
        head = m.group(0).rstrip()
        out.append((head.strip(), next((t for t, lines in texts if head in lines), None)))
    return tuple(out)


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        pass
    m = re.match(r"\s*(\d{1,2} [A-Za-z]+ \d{4})", value)
    try:
        return datetime.strptime(m.group(1), "%d %B %Y").date() if m else None
    except ValueError:
        return None


def load(rule: str, root: Path | str | None = None, *, committed: bool = True) -> Prereg:
    """Read and check `docs/prereg/<rule>.md`. Raises PreregError with what is wrong and how to fix it."""
    root = Path(root or ROOT)
    path = path_for(rule, root)
    if not path.is_file():
        raise PreregError(
            f"no pre-registration for rule '{rule}': {path.relative_to(root)} does not exist. Copy "
            f"{PREREG_DIR / 'TEMPLATE.md'}, fill in every section, commit it, then run the test "
            "(decision 15: a rule needs a pre-registration before its first run).")
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    rel = path.relative_to(root)
    left = _PLACEHOLDER.findall(text)
    if left:
        shown = ", ".join(repr(" ".join(x.split())[:50]) for x in left[:3])
        raise PreregError(f"{rel} still has {len(left)} template placeholder(s), e.g. {shown}. Replace every "
                          "<<...>> with the rule's own text before the first run.")
    fields = {m.group("key").strip().lower(): m.group("value").strip().strip("`") for m in _FIELD.finditer(text)}
    if "rule" not in fields and (title := _TITLE_RULE.search(text)):
        fields["rule"] = title.group("rule")
    if "status" not in fields:  # the long layout has no Status line: it is written before the first run
        fields["status"] = "pre-registered"
    if fields.get("rule") != rule:
        raise PreregError(f"{rel}: the 'Rule' line says {fields.get('rule')!r}, the file is for '{rule}'.")
    status = (fields.get("status") or "").lower()
    if status.startswith("retroactive"):
        status = "retroactive"
    elif status.startswith("pre-registered"):
        status = "pre-registered"
    else:
        raise PreregError(f"{rel}: 'Status' must be 'pre-registered' or 'retroactive', not "
                          f"{fields.get('status')!r}.")
    when = _date(fields.get("date") or "")
    if when is None:
        raise PreregError(f"{rel}: 'Date' must start with a date like 2026-11-12 or 12 November 2026, not "
                          f"{fields.get('date')!r}.")
    sections = _sections(text)
    missing = [start for key, start in SECTIONS.items() if not sections.get(key)]
    if missing:
        raise PreregError(f"{rel}: these sections are missing or empty: {', '.join(missing)}.")
    neighbours = _neighbour_names(sections["neighbours"])
    if len(neighbours) > MAX_NEIGHBOURS and status != "retroactive":
        raise PreregError(f"{rel} names {len(neighbours)} neighbours; at most {MAX_NEIGHBOURS} are allowed for "
                          "the plateau check (decision 15, Gate A).")
    committed_at = _check_committed(path, root) if committed else None
    saw = _design_saw_holdout(fields, rel)
    history = _history(path, root) if committed else []
    versions = _versions(path, root, text, history) if committed else ()
    primary = primary_of(text)
    declared = next((t for t, old in history if primary_of(old.decode("utf-8", errors="replace"))), None) \
        if primary else None
    return Prereg(rule, path, hashlib.sha256(raw).hexdigest(), status, when, neighbours, sections, committed_at,
                  versions[0][1] if versions else None, versions,
                  tuple(m.group(0).strip() for m in _AMENDMENT.finditer(text)), amendment_log(text, history), saw,
                  primary, declared)


# #877 (audit 3 S-10): what a pre-registration that config/gate_v3.yaml marks `v3_declared: true` must declare
# (gate_a.must_declare, decision 16 s.8), and the control its S3 or B7 needs. The last line of a field wins, so an
# amendment appended before the first run can declare it.
DECLARED_FIELDS = ("role", "kind", "family", "candidate pool")
SCORABLE_CONTROLS = ("candidate_pool", "random_timing")  # S3 can be scored (config/gate_v3.yaml `existing_control`)
_CONTROL = re.compile(r"^\s*[-*]\s*\*\*Control[^*]*\*\*|^\s*\|[^|\n]*\|\s*Control\s*\||\bcontrol book\b", re.M | re.I)


def declaration_problems(text: str, entry: dict, *, book_sleeves: dict | None = None) -> list[str]:
    """Why a pre-registration marked `v3_declared: true` in config/gate_v3.yaml is not fully declared; [] when it
    is. `entry` is the rule's (or book's) entry there; `book_sleeves` the book's return sleeves (books only).

    - every field of gate_a.must_declare: Role, Kind, Family, Candidate pool, as `- **Field:** value` lines;
    - a sleeve declares its control (a `**Control**` line or a `| Control |` row) and that control is scorable:
      `existing_control` is the candidate pool or random timing, never `universe` or `none` (S3 unknown);
    - a book with return sleeves declares its control book (B7)."""
    if not entry.get("v3_declared"):
        return []
    fields: dict[str, str] = {}
    for m in _FIELD.finditer(text):
        fields[m.group("key").strip().lower()] = m.group("value").strip().strip("`")
    out = [f"no '{k.capitalize()}' line" for k in DECLARED_FIELDS if not fields.get(k)]
    role = (fields.get("role") or "").split()[0].lower() if fields.get("role") else None
    is_book = book_sleeves is not None or role == "book"
    if is_book:
        if book_sleeves and not _CONTROL.search(text):
            out.append("a book with return sleeves declares no control book (B7)")
    else:
        if not _CONTROL.search(text):
            out.append("no control declared (S3)")
        ctl = entry.get("existing_control")
        if ctl not in SCORABLE_CONTROLS:
            out.append(f"its control draws from {ctl!r}, not its candidate pool: S3 cannot be scored")
    return out


DESIGN_SAW_HOLDOUT = ("design_saw_holdout", "design saw hold-out", "design saw holdout")
PRIMARY = ("primary hypothesis", "primary")


def primary_of(text: str) -> bool | None:
    """#1242 (audit 4 R-3, decision 23 row 3): the `- **Primary hypothesis:** true` line (or `**Primary:**`), the
    last one in the file wins: True or False, None when the file does not say or says something else. A family
    names ONE primary hypothesis before its run; gate v3 judges that rule's S4 at N = 1 (gate_v3.primary_status)."""
    fields = {m.group("key").strip().lower(): m.group("value").strip().strip("`") for m in _FIELD.finditer(text)}
    value = next((fields[k] for k in PRIMARY if k in fields), None)
    word = re.match(r"\W*(\w+)", (value or "").lower())
    if not word:
        return None
    return True if word.group(1) in ("true", "yes") else False if word.group(1) in ("false", "no") else None


def _design_saw_holdout(fields: dict[str, str], rel: Path) -> bool | None:
    """#705 (gate v3.1, decision 18 s.9): the `design_saw_holdout` field, `true` or `false` (a reason may follow).
    The last one in the file wins, so an appended amendment can declare it. None when the file does not say, or
    says something other than true or false: gate v3.1 reads None as "saw it", the safe reading."""
    value = next((fields[k] for k in DESIGN_SAW_HOLDOUT if k in fields), None)
    if value is None:
        return None
    word = re.match(r"\W*(\w+)", value.lower())
    if word and word.group(1) in ("true", "yes"):
        return True
    if word and word.group(1) in ("false", "no"):
        return False
    return None


# #1475 (owner decision #1273 option C, decision 24 section 8.2): a rule pre-registered after the 31 Jan 2027 review
# must say whether it is its family's one primary hypothesis, before its run; rules registered on or before it are
# unchanged (no retroactive refusal).
PRIMARY_REQUIRED_AFTER = date(2027, 1, 31)


def registered_on(p: Prereg) -> date:
    """The day a rule was pre-registered: its first commit when git was asked (a Date line cannot backdate it),
    otherwise the file's Date line."""
    return p.first_committed_at.date() if p.first_committed_at is not None else p.date


def primary_required(p: Prereg) -> bool:
    """#1475: the `Primary hypothesis` line is required (true or false) for a rule registered after the review."""
    return registered_on(p) > PRIMARY_REQUIRED_AFTER


def _primary_problem(p: Prereg, root: Path, committed: bool) -> str | None:
    rel = p.path.relative_to(root)
    if primary_required(p) and p.primary is None:
        return (f"{rel}: a rule pre-registered after the 31 Jan 2027 review (registered "
                f"{registered_on(p).isoformat()}) must name whether it is its family's one primary hypothesis: add "
                "the line `- **Primary hypothesis:** true` or `- **Primary hypothesis:** false` and commit it before "
                "the run (decision 24 section 8.2, #1475).")
    if not p.primary or not primary_required(p):
        return None
    cfg = root / "config" / "gate_v3.yaml"
    if not cfg.is_file():
        return None
    from kaibot.evaluation import gate_v3 as gate_v3_mod  # gate_v3 reads this module; import late

    gate = gate_v3_mod.GateV3.load(root)
    fam = gate.family_of(p.rule)
    if fam is None:
        return None
    earlier = []
    for other in gate_v3_mod.family_primaries(gate, fam, root):
        if other == p.rule:
            continue
        try:
            o = load(other, root, committed=committed)
        except PreregError:
            continue
        if registered_on(o) <= registered_on(p):
            earlier.append(other)
    if earlier:
        return (f"{rel}: family {fam} already names its one primary hypothesis ({', '.join(sorted(earlier))}); a "
                "family has at most one `true` (decision 23 row 3, decision 24 section 8.2, #1475). Say `false` "
                "here, before the run.")
    return None


def require(rule: str, root: Path | str | None = None, *, committed: bool = True) -> str:
    """sha256 of the rule's committed pre-registration, or PreregError when the rule may not run yet.

    #1475: a rule pre-registered after the 31 Jan 2027 review must also say `Primary hypothesis: true` or `false`,
    and a family may name at most one `true` (a later `true` is refused).

    `committed=False` skips the git check (unit tests on a temporary folder); real runs leave it on."""
    root = Path(root or ROOT)
    p = load(rule, root, committed=committed)
    problem = _primary_problem(p, root, committed)
    if problem:
        raise PreregError(problem)
    return p.sha256


# ---------------------------------------------------------------- #1392: a user rule's frozen pre-registration

USER_RULE = re.compile(r"user_rule_[1-9][0-9]{0,17}")
_FROZEN_HEADINGS = ("## The rule", "## Hypothesis", "## How it is judged")


def require_addendum(name: str, root: Path | str | None = None) -> str:
    """The sha256 of the committed `docs/prereg/addenda/<name>.md`, or PreregError: what registers a Custom profile's
    own settings, which have no gate family and so no file of a rule's own (decision 31)."""
    base = Path(root) if root is not None else ROOT
    path = base / PREREG_DIR / "addenda" / f"{name}.md"
    if not path.is_file():
        raise PreregError(f"{path.relative_to(base).as_posix()} is missing: no run before it is committed")
    _check_committed(path, base)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require_frozen(rule: str, text: str | None, sha256: str | None) -> str:
    """The database variant of `require` for a user's rule card (decision 25 section 2 point 2): the frozen
    `prereg_text` of `kaibot.user_rule` IS the pre-registration, keyed by its `prereg_sha256`.

    Why the database and not a file under docs/prereg/: the freeze, the budget check and the queued request are one
    transaction in `kb_rule_freeze` (migration 0073), the row's text and hash cannot change afterwards (its guard
    trigger), and a user cannot open a pull request. A file written later by PR would be a copy made after the
    request, which is what a pre-registration must not be.

    Returns the sha256, or raises `PreregError`: not a user rule's name, no text, a hash that is not the text's, a
    text that is not this rule's (its `Rule` line), lacks a section of 0073's plan, still has a placeholder, or
    declares itself a primary hypothesis (decision 23: a user rule is exploratory, never its family's primary)."""
    if not USER_RULE.fullmatch(rule or ""):
        raise PreregError(f"{rule!r} is not a user rule (user_rule_<id>)")
    if not isinstance(text, str) or not text.strip():
        raise PreregError(f"{rule}: no frozen pre-registration")
    got = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if got != sha256:
        raise PreregError(f"{rule}: the frozen pre-registration's sha256 is {got}, the row says {sha256!r}")
    if f"- **Rule:** `{rule}`" not in text or not re.search(r"^#\s+Pre-registration: user rule ", text, re.M):
        raise PreregError(f"{rule}: the frozen text is the pre-registration of another rule")
    if "- **Status:** pre-registered (frozen)" not in text:
        raise PreregError(f"{rule}: the text is not marked frozen")
    missing = [h for h in _FROZEN_HEADINGS if not re.search(rf"^{re.escape(h)}\s*$", text, re.M)]
    if missing:
        raise PreregError(f"{rule}: the frozen text lacks {', '.join(missing)}")
    if _PLACEHOLDER.search(text) or "(not written yet)" in text:
        raise PreregError(f"{rule}: the frozen text is unfinished")
    if primary_of(text):
        raise PreregError(f"{rule}: a user rule is never a family's primary hypothesis (decision 23)")
    return got
