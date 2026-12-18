"""The masked arm of the shadow pre-open review (M12 3.9, #471).

A model that recognises a company can answer from what it remembers about it rather than from the headline in
front of it (Lopez-Lira, Tang and Zhu: anonymised earnings calls named more than 85% of the time for large
technology firms; docs/research/engine_audit/report.md). The shadow therefore sends each session's buys twice: as
they are (the raw arm, the one a veto would use) and masked, with the ticker and the company's name replaced by an
alias (STOCK_A, STOCK_B, ...) in the candidate's id, symbol and every headline. The pre-registration judges the
raw arm and reads the masked arm beside it: a veto whose value disappears once names are hidden is labelled
identity-driven (docs/prereg/preopen_negative_news_veto.md).

Names come from the committed ticker -> issuer list (`ingest/sp500/ivv_names.csv`, IVV holdings), with legal
suffixes dropped; a ticker that is not in it is masked by ticker only (the record says so). Masking errs towards
hiding too much (a one-word name is masked wherever it appears as a word). It changes only what is shown, never the
features (scores, ranks, earnings dates) and never the plan.

mask-v2 (A6-6, #1516): names alone left brands, products and people in the headline ("Google", "YouTube",
"iPhone", "Tim Cook", "BRKB"). Now also masked, per ticker:
- the hand-kept aliases of `preopen_aliases.yaml` (brands, products, subsidiaries, executives, other share classes);
- the company's former tickers and their issuer names (`ingest/sp500/ticker_map.csv` renames: FB and "Facebook"
  for META);
- the ticker in any case for tickers of 3+ letters that are not English words ("aapl.com", "$aapl"), and a share
  class without its separator ("BRKB", "BRK B");
- the headline's `source` field, with the same patterns.
A one-word name or alias that is also a common word (`COMMON_WORDS`: "Target", "Visa", "Apple") is masked only as
written or in capitals, so "price target" or "visa rules" stay readable. `Masker.alias_hits` records, per headline
id, whether an alias beyond the issuer name and ticker matched. The leak rate before and after is measured on
`evalset/mask_leak_v1.jsonl` (`python -m kaibot.agents.evalset.mask_leak`).
"""

from __future__ import annotations

import csv
import dataclasses
import re
import string
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

import yaml

from kaibot.agents.preopen import ReviewCandidate, candidate_id

MASK_VERSION = "mask-v2"
SP500 = Path(__file__).resolve().parents[1] / "ingest" / "sp500"
NAMES_CSV = SP500 / "ivv_names.csv"
TICKER_MAP_CSV = SP500 / "ticker_map.csv"
ALIASES_YAML = Path(__file__).resolve().parent / "preopen_aliases.yaml"
_DROP = {"INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "PLC", "NV", "THE", "HOLDINGS", "HOLDING", "GROUP",
         "CLASS", "CL", "SA", "LP", "LLC", "TRUST", "INCORPORATED", "LIMITED", "AG", "SE", "NEW", "DE", "A", "B",
         "C", "AND", "COS", "INTL", "INTERNATIONAL"}
# first words too common to mask alone ("General" Motors, "American" Airlines): only the whole name is masked
_GENERIC = {"GENERAL", "AMERICAN", "FIRST", "UNITED", "NATIONAL", "INTERNATIONAL", "GLOBAL", "DIGITAL", "SOUTHERN",
            "NORTHERN", "EASTERN", "WESTERN", "PUBLIC", "CONSOLIDATED", "ADVANCED", "APPLIED", "ROYAL", "STATE",
            "CENTRAL", "PACIFIC", "ATLANTIC", "TECHNOLOGIES", "SYSTEMS", "ENERGY", "HEALTH", "BANK", "CAPITAL",
            "REALTY", "PROPERTIES", "DATA", "LIFE", "WASTE", "BEST", "UNIVERSAL", "MARATHON", "DOMINION", "CITIZENS"}


def name_words(name: str) -> list[str]:
    w = re.sub(r"[^A-Za-z0-9& ]", " ", name).replace("&", " ").split()
    return [x for x in w if x.upper() not in _DROP]


@lru_cache(maxsize=1)
def _names_from_csv() -> dict[str, tuple[str, ...]]:
    out: dict[str, list[str]] = {}
    try:
        with NAMES_CSV.open() as f:
            rows = [r for r in csv.reader(line for line in f if not line.startswith("#"))]
    except OSError:
        return {}
    for r in rows[1:]:
        if len(r) >= 2 and r[0] and r[1]:
            out.setdefault(r[0].strip().upper(), []).append(r[1].strip())
    return {k: tuple(dict.fromkeys(v)) for k, v in out.items()}


def names_for(symbol: str, extra: Mapping[str, Iterable[str]] | None = None) -> tuple[str, ...]:
    """The issuer names of `symbol` (IVV holdings), and of its former tickers (mask-v2), plus `extra`."""
    got = list(_names_from_csv().get(symbol.upper(), ()))
    for old in former_tickers(symbol):
        got += list(_names_from_csv().get(old, ()))
    if extra and symbol in extra:
        got += list(extra[symbol])
    return tuple(dict.fromkeys(got))


@lru_cache(maxsize=1)
def _renames() -> dict[str, tuple[str, ...]]:
    """company -> its former tickers (`kind: rename` rows of ticker_map.csv: FB -> META)."""
    out: dict[str, list[str]] = {}
    try:
        with TICKER_MAP_CSV.open() as f:
            rows = list(csv.DictReader(line for line in f if not line.startswith("#")))
    except OSError:
        return {}
    for r in rows:
        if (r.get("kind") or "").strip() == "rename" and r.get("ticker") and r.get("company"):
            old, new = r["ticker"].strip().upper(), r["company"].strip().upper()
            if old != new:
                out.setdefault(new, []).append(old)
    return {k: tuple(dict.fromkeys(v)) for k, v in out.items()}


def former_tickers(symbol: str) -> tuple[str, ...]:
    return _renames().get(symbol.upper(), ())


@lru_cache(maxsize=1)
def _alias_table() -> dict[str, dict]:
    try:
        raw = yaml.safe_load(ALIASES_YAML.read_text()) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {str(k).upper(): v for k, v in raw.items() if isinstance(v, dict)}


def aliases_for(symbol: str) -> tuple[str, ...]:
    """Brands, products, people and former names of `symbol` (preopen_aliases.yaml), not its issuer names."""
    return tuple(str(x) for x in (_alias_table().get(symbol.upper(), {}).get("aliases") or ()))


def tickers_for(symbol: str) -> tuple[str, ...]:
    """Every ticker of the company: the symbol, its other share classes (aliases file) and former tickers."""
    other = tuple(str(x).upper() for x in (_alias_table().get(symbol.upper(), {}).get("tickers") or ()))
    return tuple(dict.fromkeys((symbol.upper(), *other, *former_tickers(symbol))))


# One-word names and aliases that are also ordinary words: masked only as written ("Target") or in capitals, never
# in lower case ("price target", "an apple", "visa rules"). Lower-case tickers that are words stay too ("now", "all").
COMMON_WORDS = frozenset("""
apple target visa oracle chase ford mac cook windows teams threads quest ring max sky delta lincoln cruise marcus
falcon foundry gotham boots merrill fink hood wiz instinct core shell gap ball block match progressive best southwest
carnival hilton marriott pixel chrome bounty crest tide quaker converse kraft mustang bronco optimus hess slack
sprite costa ritz amon culp barra karp kurtz moynihan schultz hastings iger ellison huang musk bezos jassy tan su
lilly merck intel coke rubin hopper omaha harris discovery copilot marvel cupertino redmond zyn juul peacock kayak
sprint watson llama autopilot pixel gemini messenger rockstar battlefield mobil hill jordan
""".split())  # noqa: SIM905
WORD_TICKERS = frozenset("""
all amp app are ball ben bio cat coin cost day dash deck dish doc dow echo fang fast fix flex fox gen gild has hog hood
hum ice info key keys kim leg len lite low luv mac mar mas mat met mon mos nee now pep peak pool reg rig see sig tap
tech tel trip ups var wat well yum zion axon carr erie otis xray cop gps usb arm
""".split())  # noqa: SIM905
# between the words of a name: spaces, a hyphen or an ampersand ("Coca-Cola", "AT&T", "Brown-Forman"; QA on #581)
_JOIN = r"(?:\s*[-&]\s*|\s+)"
_POSS = r"(?:'s|’s)?"


def _ticker_patterns(symbol: str, any_case: bool = True) -> list[re.Pattern]:
    pats: list[re.Pattern] = []
    up = symbol.upper()
    # a share class may be written BRK.B, BRK-B, BRK/B, BRK B or BRKB (mask-v2)
    base, dot, cls = up.partition(".")
    sym = re.escape(base) + (rf"(?:[./\s-]?){re.escape(cls)}" if dot else "")
    if len(up) >= 2:  # QA on #581: two-letter tickers ("GE beats estimates") too, case-sensitive, as words
        pats.append(re.compile(rf"\$?\b{sym}\b"))
        if dot and len(base) >= 3:  # "Berkshire (BRK)"
            pats.append(re.compile(rf"\$?\b{re.escape(base)}\b"))
    else:  # one letter: only where it is plainly the ticker
        pats.append(re.compile(rf"\b{sym}\b(?=\s+(?:shares|stock)\b)"))
    pats.append(re.compile(rf"\${sym}\b|\({sym}\)|(?:NYSE|NASDAQ|Nasdaq|AMEX|NYSE American)\s*:\s*{sym}\b"))
    if any_case and len(base) >= 3:
        if base.lower() not in WORD_TICKERS:  # mask-v2: "aapl.com", "Aapl"
            pats.append(re.compile(rf"\$?\b{sym}\b", re.IGNORECASE))
        else:  # a word ticker in lower case only where it is plainly the ticker
            pats.append(re.compile(rf"\${sym}\b|\b{sym}(?=\.com\b)", re.IGNORECASE))
    return pats


def _phrase_pattern(phrase: str) -> re.Pattern:
    """A name or alias as whole words (a possessive allowed). One common word: as written or in capitals only."""
    words = re.split(r"\s+", phrase.strip())
    body = r"\s+".join(re.escape(w) for w in words)
    lead = r"(?<![\w])" if not phrase[:1].isalnum() else r"\b"
    tail = r"(?![\w])" if not phrase[-1:].isalnum() else r"\b"
    if len(words) == 1 and phrase.lower() in COMMON_WORDS:
        alts = "|".join(dict.fromkeys(re.escape(x) for x in (phrase, phrase.upper())))
        dom = re.escape(phrase.lower())
        # "Price Target" in a title-case headline is the analysts' word, not the company
        return re.compile(rf"(?<![Pp]rice )(?<!PRICE ){lead}(?:{alts}){_POSS}{tail}|\b{dom}(?=\.com\b)")
    return re.compile(rf"{lead}{body}{_POSS}{tail}", re.IGNORECASE)


def _name_phrases(names: Iterable[str]) -> set[str]:
    phrases: set[str] = set()
    for n in names:
        w = name_words(n)
        if not w:
            continue
        phrases.add(" ".join(w))
        if len(w[0]) >= 4 and w[0].upper() not in _GENERIC:
            phrases.add(w[0])
        if len(w) >= 3 and w[1][:1].isupper():  # mask-v2: "Royal Caribbean" of "Royal Caribbean Cruises"
            phrases.add(" ".join(w[:2]))
    return phrases


def _name_pattern(ph: str) -> re.Pattern:
    if " " in ph:
        body = _JOIN.join(re.escape(x) for x in ph.split())
        return re.compile(rf"\b{body}{_POSS}\b", re.IGNORECASE)
    return _phrase_pattern(ph)


def _patterns(symbol: str, names: Iterable[str]) -> list[re.Pattern]:
    """Names first (longest first), then the ticker, so "GE Aerospace" goes whole (QA on #581)."""
    return [_name_pattern(ph) for ph in sorted(_name_phrases(names), key=len, reverse=True)] + _ticker_patterns(symbol)


def mask_text(text: str, symbol: str, alias: str, names: Iterable[str] = (), aliases: Iterable[str] | None = None
              ) -> str:
    """`text` with every name, alias and ticker of `symbol` replaced by `alias`. `aliases` None: the alias file."""
    return mask_hits(text, symbol, alias, names, aliases)[0]


def mask_hits(text: str, symbol: str, alias: str, names: Iterable[str] = (), aliases: Iterable[str] | None = None
              ) -> tuple[str, bool]:
    """(masked text, whether anything beyond the issuer name and ticker matched: an alias of the alias file or a
    former ticker). Names and aliases go first, longest first ("Berkshire Hathaway" before "Berkshire"), then the
    tickers."""
    al = {a.strip() for a in (aliases_for(symbol) if aliases is None else aliases) if a.strip()}
    nm = _name_phrases(names)
    hit = False
    for ph in sorted(al | nm, key=len, reverse=True):
        text, n = (_name_pattern(ph) if ph in nm else _phrase_pattern(ph)).subn(alias, text)
        hit = hit or (n > 0 and ph not in nm)
    olds = set(former_tickers(symbol))
    for t in tickers_for(symbol):
        for p in _ticker_patterns(t):
            text, n = p.subn(alias, text)
            hit = hit or (n > 0 and t in olds)
    return text, hit


def alias_for(i: int) -> str:
    letters = string.ascii_uppercase
    return "STOCK_" + (letters[i] if i < 26 else letters[i // 26 - 1] + letters[i % 26])


@dataclasses.dataclass
class Masker:
    """`transform` for `preopen.review`: masks the candidates and remembers the aliases to map verdicts back."""

    extra_names: Mapping[str, Iterable[str]] | None = None
    aliases: dict[str, str] = dataclasses.field(default_factory=dict)  # alias -> real symbol
    by_name: dict[str, bool] = dataclasses.field(default_factory=dict)  # real symbol -> a name was known
    # mask-v2: evidence id -> an alias beyond the issuer name and ticker matched in its headline or source
    alias_hits: dict[str, bool] = dataclasses.field(default_factory=dict)

    def __call__(self, cands: list[ReviewCandidate]) -> list[ReviewCandidate]:
        out = []
        syms = list(dict.fromkeys(c.symbol for c in cands))
        alias = {s: alias_for(i) for i, s in enumerate(syms)}
        self.aliases = {a: s for s, a in alias.items()}
        for c in cands:
            names = names_for(c.symbol, self.extra_names)
            self.by_name[c.symbol] = bool(names)
            a = alias[c.symbol]
            ev = []
            for e in c.evidence:
                e = dict(e)
                hit = False
                for k in ("headline", "source"):
                    if isinstance(e.get(k), str):
                        for s in syms:  # a headline may name another candidate too
                            e[k], h = mask_hits(e[k], s, alias[s], names_for(s, self.extra_names))
                            hit = hit or h
                if e.get("id") is not None:
                    self.alias_hits[str(e["id"])] = hit
                ev.append(e)
            reasons = tuple(mask_text(r, c.symbol, a, names) for r in c.reasons)
            out.append(dataclasses.replace(c, candidate_id=candidate_id((c.strategy, a)), symbol=a,
                                           evidence=tuple(ev), reasons=reasons))
        return out

    def real_id(self, cid: str) -> str:
        strat, _, sym = str(cid).partition(":")
        return candidate_id((strat, self.aliases.get(sym, sym)))

    def unmask_answer(self, answer: dict | None) -> dict | None:
        if not isinstance(answer, dict):
            return answer
        vs = [{**v, "candidate_id": self.real_id(v.get("candidate_id", ""))} for v in answer.get("verdicts") or []]
        return {**answer, "verdicts": vs}

    def unmask_verdicts(self, verdicts: Mapping[str, str]) -> dict[str, str]:
        return {self.real_id(k): v for k, v in verdicts.items()}
