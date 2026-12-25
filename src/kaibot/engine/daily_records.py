"""How the daily path journals a rule's target list, and the small changes a decision makes to one (`strategies/base.
TargetList`): pure functions between a target list, its journal shape and the names held. Moved out of
engine/live_daily.py unchanged, which imports and re-exports them; this module never imports live_daily."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date

from kaibot.strategies.base import TargetList


def target_to_json(tl: TargetList | None) -> dict | None:
    """A target list as the journal keeps it. Orders matter (the builder buys in `weights` order), so mappings are
    written as lists of pairs (the journal's JSON keeps lists in order)."""
    if tl is None:
        return None
    f = dict(tl.features)
    sell = f.pop("sell", {}) or {}
    return {"strategy": tl.strategy, "session": str(tl.session), "weights": [[s, float(w)] for s, w in
                                                                            tl.weights.items()],
            "sizing": tl.sizing, "reasons": list(tl.reasons), "index_filter": bool(tl.index_filter),
            "resize": bool(tl.resize), "features": f, "sell": [[s, r] for s, r in sell.items()]}


def last_evening(decisions: Sequence[Mapping], reenabled: Sequence[Mapping], rule: str, rid: int,
                 before: date) -> date | None:
    """Audit 8, round 6: the last close before `before` after which `rule` was deciding in run `rid`, however long ago:
    the start of a gap in which the engine was off. None: no such close (a new run, a new journal), or the rule itself
    was off since (re-enabled after that close, or another rule of the run has an on-time record this one lacks)."""
    run = [b for b in decisions if b.get("run_id") == rid]
    mine = {str(b["session"]) for b in run if b.get("strategy") == rule}
    last = max((s for s in mine if s < str(before)), default=None)
    if last is None or any(b.get("rule") == rule and str(b.get("ts"))[:10] > last for b in reenabled) or any(
            str(b["session"]) > last and str(b["session"]) not in mine and not b.get("late") for b in run):
        return None
    return date.fromisoformat(last)


def sold_outside(tl: TargetList | None, outside: Mapping[str, str]) -> TargetList | None:
    """Audit 3, E-2: the rule's target list with the held names outside the evening's view (`outside`: symbol -> why)
    as sales, after the rule's own: in its `sell` map and its reasons, never in `weights` (a held name missing
    from the weights is sold). The rule's own entries are untouched. No target list (the rule did not decide), or
    nothing outside: unchanged."""
    if tl is None or not outside:
        return tl
    sell = {**(tl.features.get("sell") or {}), **outside}
    return replace(tl, reasons=(*tl.reasons, *(f"sell {s}: {w}" for s, w in outside.items())),
                   features={**tl.features, "sell": sell})


def decided_sales(tl: TargetList, held: Collection[str]) -> dict[str, str]:
    """#2087: the held names the decision `tl` sells, each with its reason: every one that is neither in its weights nor
    kept as held (#1523), as the full plan sells them. Needs no price: for a send that cannot use the evening's view."""
    keep, why = {*tl.weights, *(tl.features.get("kept_as_is") or {})}, dict(tl.features.get("sell") or {})
    return {s: str(why.get(s) or "rank") for s in held if s not in keep}


def kept_held(tl: TargetList | None, kept: Mapping[str, str]) -> TargetList | None:
    """#1523 (audit 6, D6-2): the rule's target list with the held names the integrity gate dropped tonight (`kept`:
    symbol -> why) kept as they are: first in `weights` (a held name missing from the weights is sold), in `keep`,
    and listed in the feature `kept_as_is`, which the send reads to leave their positions unchanged (no resize on
    prices that failed the check). No target list or nothing kept: unchanged."""
    if tl is None or not kept:
        return tl
    weights = {**{s: 1.0 for s in kept}, **{s: w for s, w in tl.weights.items() if s not in kept}}
    keep = [*kept, *(s for s in tl.features.get("keep") or [] if s not in kept)]
    buy = [s for s in tl.features.get("buy") or [] if s not in kept]
    return replace(tl, weights=weights, features={**tl.features, "keep": keep, "buy": buy, "kept_as_is": dict(kept)})


def held_in_doubt(data, held: Collection[str]) -> dict[str, str]:
    """R1-QUANT-1: the held names whose split is in dispute (`data.notes["in_doubt"]`, symbol -> why), which the ranking
    leaves out: kept as they are (`kept_held`). Their prices are good, so the owner's own exits still judge them. One
    that failed the price check too is not here (`data.dropped`). The live path and the side runs both read this."""
    return {s: w for s, w in (data.notes.get("in_doubt") or {}).items() if s in held and s not in data.dropped}


def target_from_json(d: dict | None) -> TargetList | None:
    if d is None:
        return None
    features = {**(d.get("features") or {}), "sell": {s: r for s, r in d.get("sell") or []}}
    return TargetList(d["strategy"], date.fromisoformat(d["session"]), {s: float(w) for s, w in d["weights"]},
                      sizing=d.get("sizing", "atr_risk"), reasons=tuple(d.get("reasons") or ()), features=features,
                      index_filter=bool(d.get("index_filter")), resize=bool(d.get("resize", True)))
