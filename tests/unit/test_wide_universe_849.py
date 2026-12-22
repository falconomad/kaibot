"""#849 (audit 3, 10C.7; findings E-1, D-1, D-10): the live universe widened to the full S&P 500.

The owner decided on 4 Dec 2026 (#897) to go ahead with the widening. As coded on 27 Nov, 225 current members would
have been ordered under their daily-store key (`APP@2026-11-05`), which the broker rejects; #824 held them back
(tickers only) and put a guard at the broker. This is the widening itself, behind `multi_day.live_universe:
full_index` (config/profiles.yaml, read once at the engine's start, so it changes only with a release):

- tickers at the view's boundary: a stock column named by a store key is renamed to the ticker that denoted its
  company on the view's last session, with a ticker-to-key map for the reads that go to the store by key;
- a sector for every current member (the universe file's, else ingest/sp500/sectors.csv), so the 40% sector cap
  binds for the 225; a member without one is held back;
- only with the fetch-complete marker of 10C.6 (#848).

The ticket's done-when: an engine-level run with a member keyed `XYZ@2026-11-05` (the fixture's P29) sends its buy
as `XYZ`, no quote request holds an `@`, and the next session finds the held `XYZ` in the view; no current member is
"its own sector"; the switch refuses without the marker. Then the same on the committed membership (714 companies,
500 current members) read by the real loader, the nightly pit store check and the universe guard (#843).
"""

from __future__ import annotations

import json
import shutil
from datetime import date, time, timedelta

import numpy as np
import pit_store_helpers as h
import pytest
import yaml
from test_audit3_e1_plain_tickers import ASOF, Pit, _pit_store
from test_live_daily import I0, POL, _at, _stamped_store

from kaibot.broker.protocol import is_ticker
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.corp_guard import CorporateActionGuard
from kaibot.engine.daily import momentum_limits
from kaibot.ingest import daily_bars as db
from kaibot.ingest import pit_store_check as psc
from kaibot.ingest import sp500_pit as pit
from kaibot.risk import profiles
from kaibot.strategies import momentum as mom

ROOT = h.ROOT


# ---------------------------------------------------------------- the done-when, on the engine (fixture store)


class WidePit(Pit):
    """The E-1 harness (the live loader, a venue that knows plain tickers only and refuses anything else, every
    symbol that reaches the venue, the quote read and the corporate-action read recorded) on the WIDE loader."""

    sectors: dict = {}

    def build(self) -> None:
        from test_live_daily import SimAccount

        self.account = SimAccount(self.journal, self.broker)
        d = self.d
        self.live = ld.LiveDaily(
            self.broker, self.journal, self.clock, [ld.Rule(self.strategy, self.builder)],
            ld.StoreLoader(self.root, self.uni, wide=True, sectors=self.sectors), self.account,
            next_session=lambda k: d.day(d.index_of(k) + 1), prev_session=lambda k: d.day(d.index_of(k) - 1),
            event=lambda kind, body: self.events.append((kind, body)),
            ca=CorporateActionGuard(get=self.ca_get), quotes=self.quotes)
        self.live.startup()
        self.account.recon.check("startup")


def _run(tmp_path, monkeypatch, name, venue, stocks, outside, wide, sectors=None, marker=True):
    root = tmp_path / name
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, outside)
    if marker:
        db.write_complete(root / "daily", venue.day(len(venue.dates) - 1), _at(venue.day(len(venue.dates) - 1),
                                                                                time(21, 0)), len(stocks) + 1)
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    s = mom.VERSIONS["trend_momentum"]
    cls = WidePit if wide else Pit
    cls.sectors = dict(sectors or {})
    hh = cls(venue, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), root, root, uni)
    hh.run()
    return hh


@pytest.fixture
def fixture_world(tmp_path):
    (tmp_path / "venue").mkdir()
    _, venue = _stamped_store(tmp_path / "venue")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    return venue, stocks


def test_done_when_the_keyed_member_is_bought_as_its_ticker_and_found_again_the_next_session(
        tmp_path, monkeypatch, fixture_world):
    """The ticket's engine-level check. First the store with every member under its plain ticker (what the engine
    traded until 27 Nov): the best-ranked buy of the first decision is the victim. Then the victim is held as
    VICTIM@2026-11-05 (as 225 members are) and read by the wide loader: the run is the plain run, name for name."""
    venue, stocks = fixture_world
    plain = _run(tmp_path, monkeypatch, "plain", venue, stocks, (), wide=False)
    victim = plain.decisions()[0]["buy"][0]
    key = f"{victim}@{ASOF}"
    h_ = _run(tmp_path, monkeypatch, "wide", venue, stocks, (victim,), wide=True, sectors={victim: "XLK"})
    # 1. the buy reached the venue as the ticker, never as the key; and the whole run is the plain one
    assert victim in h_.bought() and h_.bought() == plain.bought()
    assert h_.to_venue and not [s for s, _ in h_.to_venue if not is_ticker(s)]
    assert [(d["session"], d["buy"]) for d in h_.decisions()] == [(d["session"], d["buy"]) for d in plain.decisions()]
    # 2. no quote request, corporate-action read, decision, plan, order intent or fill names the key
    assert h_.quoted and not [s for call in h_.quoted for s in call if "@" in s]
    assert victim in {s for call in h_.quoted for s in call}  # it had its live-quote check, by its ticker
    assert h_.ca_asked and not [s for s in h_.ca_asked if "@" in s] and victim in h_.ca_asked
    for kind in ("md_decision", "md_send", "om_intent", "fill"):
        assert "@" not in json.dumps([b for *_, b in h_.journal.entries(kinds=(kind,))], default=str), kind
    # 3. the next session (and every later one) finds the held ticker in the view: never "not in the daily view"
    held = h_.account.held(h_.strategy.name)
    assert victim in held or any(s == victim and side == "sell" for s, side in h_.to_venue)
    later = h_.live.load(h_.d.day(I0 + 3), _at(h_.d.day(I0 + 3), time(20, 30)))
    assert victim in later.symbols and key not in later.symbols and later.notes["ticker_key"] == {victim: key}
    assert h_.live.load.key_of(victim) == key and h_.live.load.key_of("P01") == "P01"
    sends = [b for *_, b in h_.journal.entries(kinds=("md_send",))]
    assert not [t for b in sends for t in b["targets"] if (t[3] if len(t) > 3 else None) == ld.NOT_IN_VIEW]
    assert not [b for k, b in h_.events if k in ("multi_day_not_tradable", "multi_day_not_a_ticker",
                                                 "multi_day_error")]
    # 4. the decisions say they ranked the full index
    decided = [b for *_, b in h_.journal.entries(kinds=("md_decision",)) if b.get("universe")]
    assert decided and all(b["universe"]["universe"] == ld.FULL_INDEX for b in decided)
    assert all("universe" not in b["universe"] for *_, b in plain.journal.entries(kinds=("md_decision",))
               if b.get("universe"))


def test_done_when_the_switch_refuses_without_the_marker_of_10c6(tmp_path, monkeypatch, fixture_world):
    """No fetch-complete marker (#848): the wide view is not ready, so the evening does not decide (fail closed);
    the narrow view of the same store reads as before."""
    venue, stocks = fixture_world
    root = tmp_path / "nomark"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, ("P29",))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    last = venue.day(len(venue.dates) - 1)
    now = _at(last, time(20, 30))
    wide = ld.StoreLoader(root, uni, wide=True, sectors={"P29": "XLK"})
    why = wide.available(last, now)
    assert why and "fetch-complete marker" not in why and "completion marker" in why and "#848" in why
    with pytest.raises(ld.DataNotReady, match="#849"):
        wide(last, now)
    assert ld.StoreLoader(root, uni).available(last, now) is None  # the narrow view: as before #849
    db.write_complete(root / "daily", last, now, 31)
    assert wide.available(last, now) is None and "P29" in wide(last, now).symbols
    with pytest.raises(ValueError, match="point-in-time"):
        ld.StoreLoader(root, uni, mode="today", wide=True)


def test_a_wide_member_without_a_sector_is_held_back_and_said(tmp_path, monkeypatch, fixture_world):
    """D-10: a member without a sector would be its own sector, so the 40% cap would not bind for it. The wide view
    holds it back by name rather than trade it uncapped."""
    venue, stocks = fixture_world
    root = tmp_path / "nosector"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, ("P29",))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    last = venue.day(len(venue.dates) - 1)
    db.write_complete(root / "daily", last, _at(last, time(21)), 31)
    data = ld.StoreLoader(root, uni, wide=True, sectors={})(last, _at(last, time(21)))
    j = data.col("P29")
    assert not data.ok[:, j].any() and data.notes["live_universe"]["no_sector"] == ["P29"]
    u = ld.universe_counts(data)
    assert u["no_sector"] == ["P29"] and u["members"] == 30 and u["not_mapped"] == []
    with_sector = ld.StoreLoader(root, uni, wide=True, sectors={"P29": "XLK"})(last, _at(last, time(21)))
    assert bool(with_sector.ok[-1, with_sector.col("P29")]) and with_sector.sector["P29"] == "XLK"
    # the check's verdict says it
    db.write_complete(root / "daily", last, _at(last, time(21)), 31)
    rep = psc.check(root, uni, wide=True, now=_at(last, time(21)))
    assert rep["live"]["no_sector"] == ["P29"]
    assert "  1 member not tradable: no sector (add to src/kaibot/ingest/sp500/sectors.csv): P29" in psc.render(rep)
    ok, verdict = psc.verdict({**rep, "stale_current": []})  # (the fixture's P28 stops: its own FAIL, #845)
    assert ok and verdict == "OK: live path would trade 28 stocks; 1 member not tradable: no sector"


# ---------------------------------------------------------------- the committed membership: sectors and the config


def test_done_when_no_current_member_is_its_own_sector():
    """Every current member of the committed membership has a sector: the universe file's (by its universe ticker:
    BNY reads BK's) or ingest/sp500/sectors.csv's. An index addition without its row here fails this test."""
    ms = pit.Membership.load()
    cfg = yaml.safe_load(pit.UNIVERSE.read_text())
    uni = {s: e for e, syms in cfg["sectors"].items() for s in syms}
    sec = pit.read_sectors()
    etfs = set(cfg["sectors"])
    missing = [c for c in sorted(ms.current()) if not (uni.get(ms.universe_ticker(c) or "") or sec.get(c))]
    assert missing == [] and len(ms.current()) == 500
    assert set(sec.values()) <= etfs and len(sec) == 229  # 225 on 4 Dec 2026, + SN, RKT, LNG, ROIV (Dec 2026 changes)
    assert not set(sec) & {c for c in ms.current() if ms.universe_ticker(c)}  # one source per company


def test_the_live_universe_is_a_release_setting_read_once_at_start(tmp_path, monkeypatch):
    assert profiles.live_universe() in profiles.LIVE_UNIVERSES
    p = tmp_path / "profiles.yaml"
    cfg = yaml.safe_load(profiles.DEFAULT_PATH.read_text())
    for v, want in (("tickers", "tickers"), ("full_index", "full_index")):
        cfg["multi_day"]["live_universe"] = v
        p.write_text(yaml.safe_dump(cfg))
        assert profiles.live_universe(p) == want
    cfg["multi_day"].pop("live_universe")
    p.write_text(yaml.safe_dump(cfg))
    assert profiles.live_universe(p) == "tickers"  # absent: the narrow view
    cfg["multi_day"]["live_universe"] = "everything"
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(ValueError, match="live_universe"):
        profiles.live_universe(p)
    # the engine's start reads it once and gives the loader a fixed mode
    from kaibot.engine import __main__ as main

    seen = []
    monkeypatch.setattr(profiles, "live_universe", lambda path=None: seen.append(1) or "full_index")
    monkeypatch.setattr("kaibot.strategies.registry.multi_day_enabled", lambda: True)
    monkeypatch.setattr(profiles, "enabled_multi_day", lambda path=None: ["trend_momentum"])
    monkeypatch.setattr(main, "daily_entry_checks", lambda root: None)
    made = main.daily_path()
    assert made is not None and seen == [1]
    captured = {}
    monkeypatch.setattr(ld, "for_engine", lambda eng, load, **k: captured.setdefault("load", load))
    made(object())
    assert captured["load"].wide is True and seen == [1]


def test_widen_on_the_committed_membership_renamed_delisted_and_removed_names():
    """The mapping, column by column, on the real change log and ticker map: a renamed member whose key predates the
    rename (PSKY's, after 6 Oct 2026: SKYD), BNY, VMRK, MRSH under their dated keys, a member that merged away (WBD,
    no bar after 5 Oct 2026: keeps its key, never tradable), one removed from the index but still trading (CTVA:
    its ticker, for a held name's sale; never a member), a long-gone member (SIVB) and a key whose ticker is taken."""
    from kaibot.engine.daily import DailyData

    ms = pit.Membership.load(today=date(2026, 11, 30))
    cols = ["AAPL", "PSKY@2026-09-28", "BNY@2026-11-05", "VMRK@2026-11-05", "MRSH@2026-11-05", "WBD@2026-09-28",
            "CTVA@2026-09-28", "SIVB@2023-03-02", "ACGL@2026-11-05", "AAPL@2026-11-05", "SPY"]
    n, k = 30, len(cols)
    dates = np.array([np.datetime64(date(2026, 11, 27) - timedelta(days=n - 1 - i), "D") for i in range(n)])
    c = np.full((n, k), 50.0)
    c[-30:, cols.index("SIVB@2023-03-02")] = np.nan
    c[-1, cols.index("WBD@2026-09-28")] = np.nan
    member = ms.mask(dates, cols)
    data = DailyData(dates=dates, symbols=list(cols), sig_c=c.copy(), sig_h=c * 1.01, sig_l=c * 0.99, raw_o=c.copy(),
                     raw_c=c.copy(), raw_h=c * 1.01, raw_l=c * 0.99, v_first=c, v_last=c, raw_v=c * 1e6,
                     stocks=np.arange(k - 1), spy=k - 1, member=member, sig_unfilled_c=c.copy(),
                     sector={"AAPL": "XLK"})
    cfg = yaml.safe_load(pit.UNIVERSE.read_text())
    from kaibot.replay import multiday_core as mc

    got = ld.widen(data, ms, pit.read_sectors(), mc.universe_sectors(cfg))
    assert got["ticker_key"] == {"SKYD": "PSKY@2026-09-28", "BNY": "BNY@2026-11-05", "VMRK": "VMRK@2026-11-05",
                                 "MRSH": "MRSH@2026-11-05", "CTVA": "CTVA@2026-09-28", "ACGL": "ACGL@2026-11-05"}
    assert got["kept"] == {"AAPL@2026-11-05": "AAPL names another column"}
    assert data.symbols[:9] == ["AAPL", "SKYD", "BNY", "VMRK", "MRSH", "WBD@2026-09-28", "CTVA", "SIVB@2023-03-02",
                                "ACGL"]
    assert data.col("SKYD") == 1 and "PSKY@2026-09-28" not in data._col
    # sectors: the universe file's through the company's universe ticker (BK, EQR, MMC), else sectors.csv
    assert (data.sector["BNY"], data.sector["VMRK"], data.sector["MRSH"]) == ("XLF", "XLRE", "XLF")
    assert data.sector["SKYD"] == pit.read_sectors()["SKYD"] and data.sector["ACGL"] == "XLF"
    assert got["no_sector"] == []
    info = ld.tickers_only(data, got["no_sector"])
    assert info["not_mapped"] == []  # AAPL@'s company reads the AAPL column: the key left is no member's column
    tradable = {data.symbols[j] for j in data.stocks if data.ok[-1, j]}
    assert tradable == {"AAPL", "SKYD", "BNY", "VMRK", "MRSH", "ACGL"}  # CTVA left the index: never bought


# ---------------------------------------------------------------- the full committed universe, the nightly check, #843


@pytest.fixture(scope="module")
def mac_wide(tmp_path_factory):
    """The Mac's store for the committed membership (#846's helper): every key, a series that stops where the
    company left the index or was renamed away (BK, MMC, EQR: the dead plain files of #845; WBD's merger), except
    a few removed members that still trade; and the fetch-complete marker of a full run."""
    root = tmp_path_factory.mktemp("wide849")
    m = pit.Membership.load(universe=h.UNIVERSE, today=pit.STORE_DAY)
    keys = h.store_keys_as_fetched(m)
    ends: dict[str, date | None] = dict.fromkeys(keys)
    still_trading = {"CTVA", "TAP", "TTD", "BLDR", "KVUE"}
    for k in keys:
        c = m.company_of_store_key(k, h.LAST if "@" not in k else None)
        if c is None or c in still_trading:
            continue
        last = m.spells[c][-1].last_day
        if last is not None and last < h.LAST:
            ends[k] = last
    first = h.LAST - timedelta(days=h.SESSIONS * 2)  # a company gone before the helper's window has no file at all
    ends = {k: e for k, e in ends.items() if e is None or e > first + timedelta(days=30)}
    ends.update({"BK": date(2026, 5, 20), "MMC": date(2026, 1, 13), "EQR": date(2026, 8, 15),
                 "WBD": date(2026, 10, 5), "WBD@2026-09-28": date(2026, 10, 5)})
    store = h.build_store(root, ends)
    db.write_complete(store, h.LAST, h.NOW, len(keys))
    return root


@pytest.fixture
def committed(monkeypatch):
    real = pit.Membership.load.__func__

    def load(cls, *a, today=None, **k):
        return real(cls, *a, today=today or h.LAST, **k)

    monkeypatch.setattr(pit.Membership, "load", classmethod(load))


def test_the_full_index_view_trades_every_current_member_under_a_ticker(mac_wide, committed):
    """The real loader on the committed universe: 500 members, every one tradable by a plain ticker the change log
    names for that session, none of them its own sector; the narrow view of the same store holds back the 225."""
    narrow = ld.StoreLoader(mac_wide, h.UNIVERSE)(h.LAST, h.NOW)
    wide = ld.StoreLoader(mac_wide, h.UNIVERSE, wide=True)(h.LAST, h.NOW)
    nu, wu = ld.universe_counts(narrow), ld.universe_counts(wide)
    assert nu["members"] == wu["members"] == 500 and len(nu["not_mapped"]) == 228  # 225 + BNY, MRSH, VMRK (#845)
    assert wu["not_mapped"] == [] and wu["no_sector"] == [] and wu["tradable"] == 500 > nu["tradable"]
    ms = pit.Membership.load(universe=h.UNIVERSE)
    want = {ms.ticker_on(c, h.LAST) for c in ms.current()}  # independent: the change log's ticker of each member
    members = {wide.symbols[j] for j in wide.stocks if wide.member[-1, j]}
    assert members == want and all(is_ticker(s) for s in members)
    assert {"BNY", "VMRK", "MRSH", "SKYD", "ACGL", "APP"} <= members and not {"BK", "MMC", "EQR"} & members
    assert all(wide.sector.get(s) for s in members)  # no current member is its own sector (D-10)
    # the ticker-to-key map names each renamed column's store key, and nothing else
    tk = wide.notes["ticker_key"]
    assert len(tk) >= 225 and all("@" in v and "@" not in t for t, v in tk.items())
    assert tk["BNY"] == "BNY@2026-11-05"
    # a name that merged away (WBD, last bar 5 Oct 2026) is in the view under one of its keys, never tradable
    (j,) = [j for j, s in enumerate(wide.symbols) if s in ("WBD", "WBD@2026-09-28")]
    assert not wide.ok[-1, j] and not wide.member[-1, j] and not np.isfinite(wide.raw_c[-1, j])
    # held-name sales: a removed member that still trades has its ticker in the view (never a member)
    assert "CTVA" in wide.symbols and not wide.member[-1, wide.col("CTVA")]


def test_the_nightly_pit_store_check_and_the_universe_guard_pass_with_the_full_index(mac_wide, committed):
    """scripts/check_pit_store.sh on the full-index store: OK with 500 stocks, the universe guard allows buys (500 of
    500 members with a key); the narrow check of the same store says 272 and holds 228 back (the 225 of #824, and
    BNY, MRSH and VMRK, read from their dated keys since #845)."""
    rep = psc.check(mac_wide, h.UNIVERSE, now=h.NOW, wide=True)
    g = rep["universe_guard"]
    assert g["current"] == 500 and g["with_key"] == 500 and g["missing"] == [] and g["refusal"] is None
    assert rep["ok"] and rep["verdict"] == "OK: live path would trade 500 stocks", psc.render(rep)
    text = psc.render(rep)
    assert "Live universe: the full index (#849)" in text and "not tradable" not in text
    narrow = psc.check(mac_wide, h.UNIVERSE, now=h.NOW, wide=False)
    assert narrow["ok"] and narrow["verdict"].startswith("OK: live path would trade 272 stocks; 228 members")
    assert narrow["live"]["universe"] == "tickers" and rep["live"]["universe"] == "full_index"
    # the runner job before the switch (queue.yaml, pit-store-check-849-full-index-*) shows the marker by name
    assert rep["fetch_marker"]["state"] == "present" and rep["fetch_marker"]["through"] == str(h.LAST)
    assert f"Fetch marker (#848): {mac_wide / 'daily' / 'fetch_complete.json'} through {h.LAST}" in text


def test_the_store_check_names_the_fetch_marker_and_the_wide_check_fails_without_it(tmp_path, monkeypatch,
                                                                                     fixture_world):
    """#849's runner job proves `data/daily/fetch_complete.json` (#848) exists: the report prints the marker, or that
    there is none, and the full-index check FAILs by name without it; an unreadable marker is said too."""
    venue, stocks = fixture_world
    root = tmp_path / "marker"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, ("P29",))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    last = venue.day(len(venue.dates) - 1)
    now = _at(last, time(21))
    marker = root / "daily" / "fetch_complete.json"
    rep = psc.check(root, uni, wide=True, now=now)
    assert rep["fetch_marker"] == {"path": str(marker), "state": "missing"}
    assert f"Fetch marker (#848): none at {marker}" in psc.render(rep)
    assert not rep["ok"] and "completion marker" in rep["verdict"] and "#848" in rep["verdict"]
    marker.write_text("not json")
    rep = psc.check(root, uni, wide=True, now=now)
    assert rep["fetch_marker"]["state"] == "unreadable" and "cannot be read" in psc.render(rep) and not rep["ok"]
    db.write_complete(root / "daily", last, now, 31)
    rep = psc.check(root, uni, wide=True, now=now)
    m = rep["fetch_marker"]
    assert m["state"] == "present" and m["through"] == str(last) and m["keys"] == 31 and m["finished_at"]
    assert f"Fetch marker (#848): {marker} through {last}, 31 keys, finished " in psc.render(rep)
    assert rep["live"]["universe"] == "full_index" and "error" not in rep["live"]


def test_the_runner_may_run_the_full_index_check_and_it_is_queued(monkeypatch):
    """The production check before the switch runs as a read-only runner job (no hand run on the Mac): the allow-list
    takes `--universe tickers|full_index` and nothing new."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))  # T6-7 (#1688): passes when this file is run alone
    import research_runner as rr

    cfg = rr.load_allowed()
    jobs = {j["id"]: j for j in rr.load_queue()}
    job = jobs["pit-store-check-849-full-index-2026-12-05"]
    checked = rr.check_job(job, cfg)
    assert checked.id == job["id"] and job["args"] == ["--universe", "full_index"] and job["posts_to_issue"] == 849
    spec = cfg.specs["scripts/check_pit_store.py"]
    assert set(spec.flags) == {"--json", "--complete", "--manifest", "--universe"} and not spec.env
    for bad in (["--universe", "today"], ["--universe", "full_index;x"]):
        with pytest.raises(rr.JobError):
            rr.check_job({**job, "id": "x-bad", "args": bad}, cfg)


def test_the_daily_data_checks_read_a_widened_name_from_its_store_key(mac_wide, committed):
    """The stock checks of #473 read the store by key: a widened ticker has no file of its own, so without the map
    every one of the 225 would be blocked as "no daily bars in the store"."""
    from kaibot.ingest.entry_checks import DailyEntryChecks

    load = ld.StoreLoader(mac_wide, h.UNIVERSE, wide=True)
    load(h.LAST, h.NOW)
    ec = DailyEntryChecks(mac_wide / "daily", frozenset({"daily_bar_stale", "price_not_positive"}))
    assert [b.code for b in ec.stock_blocks("APP")] == ["daily_bar_stale"]  # by its ticker: no file
    assert ec.stock_blocks(load.key_of("APP")) == [] and load.key_of("APP").startswith("APP@")
