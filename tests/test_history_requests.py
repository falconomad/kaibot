"""#1015: custom-list tickers get the index names' 10-year daily history (migration 0062, the night job's drain).

The queue (`ingest/history_requests.drain`) against an in-memory `kaibot.history_request`, and the fetch path
(scripts/fetch_custom_history.run) end to end on a temporary daily store with a fake Alpaca: bars with their
availability times, the manifest, hand_picked.csv, the corporate actions, the statuses and the plain-words reasons.
No network, no Supabase, no broker."""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from kaibot.common.http import HttpError
from kaibot.ingest import daily_bars as db
from kaibot.ingest import history_requests as hr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_custom_history as fch  # noqa: E402

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)  # Saturday: Friday 4 Dec is the last complete session
THROUGH = db.complete_through(NOW)


class FakeStore:
    """kaibot.history_request through the PostgREST calls the drain makes (select with status=in.(...), update)."""

    def __init__(self, rows):
        self.rows = {r["symbol"]: {"attempts": 0, "requested_at": f"2026-12-0{i + 1}T00:00:00Z", **r}
                     for i, r in enumerate(rows)}
        self.missing = False

    def select(self, table, params):
        assert table == "history_request"
        if self.missing:
            raise RuntimeError("GET history_request -> 404: {\"code\":\"PGRST205\"}")
        want = params.get("status", "")
        keep = want[len("in.("):-1].split(",") if want.startswith("in.(") else None
        out = [dict(r) for r in sorted(self.rows.values(), key=lambda r: r["requested_at"])
               if keep is None or r["status"] in keep]
        return out[: int(params.get("limit", 10_000))]

    def update(self, table, match, values):
        assert table == "history_request"
        self.rows[match["symbol"]].update(values)


def bars(first: date, last: date, px: float = 20.0):
    d, out = first, []
    while d <= last:
        if d.weekday() < 5:
            out.append({"t": f"{d.isoformat()}T05:00:00Z", "o": px, "h": px + 1, "l": px - 1, "c": px,
                        "v": 3_000_000, "n": 100, "vw": px})
        d += timedelta(days=1)
    return out


class FakeAlpaca:
    """GET /v2/stocks/<sym>/bars and the corporate actions; unknown tickers 404, `down` answers 503."""

    def __init__(self, known: dict[str, tuple[date, date]], down=False):
        self.known, self.down, self.paths = known, down, []

    def get(self, path, params):
        self.paths.append(path)
        if self.down:
            raise HttpError(503, path)
        if path.startswith("/v1/corporate-actions"):
            return {"corporate_actions": {}, "next_page_token": None}
        sym = path.split("/")[3]
        if sym not in self.known:
            raise HttpError(404, path, "not found")
        return {"bars": bars(*self.known[sym]), "next_page_token": None}


def store_with_index(tmp_path: Path) -> Path:
    """A daily store that already holds the index names: SPY (plain) and a current member under SYMBOL@ASOF."""
    root = tmp_path / "data" / db.STORE
    api = FakeAlpaca({"SPY": (date(2016, 1, 4), THROUGH), "SKYD": (date(2020, 1, 2), THROUGH)})
    db.fetch_key(api, db.Request("SPY"), root, db.START, NOW)
    db.fetch_key(api, db.Request("SKYD", date(2026, 11, 5)), root, db.START, NOW)
    return root


def test_plan_index_key_or_plain_ticker(tmp_path):
    root = store_with_index(tmp_path)
    meta = fch.meta_of(root)
    keys = db.store_keys(root)
    assert hr.plan("AAPL", keys, {"AAPL"}, meta, THROUGH) == hr.Plan("AAPL", "AAPL", "covered")
    assert hr.plan("SKYD", keys, set(), meta, THROUGH) == hr.Plan("SKYD", "SKYD@2026-11-05", "covered")
    assert hr.plan("NBIS", keys, set(), meta, THROUGH) == hr.Plan("NBIS", "NBIS", "fetch")


def test_drain_and_fetch_path_end_to_end(tmp_path):
    root = store_with_index(tmp_path)
    store = FakeStore([{"symbol": "NBIS", "status": "queued", "source": "backfill"},
                       {"symbol": "ZZZQ", "status": "queued"},
                       {"symbol": "SKYD", "status": "queued"},
                       {"symbol": "NEWCO", "status": "queued"},
                       {"symbol": "OLDCO", "status": "downloading"},
                       {"symbol": "DONE", "status": "failed", "reason": "earlier"}])
    api = FakeAlpaca({"SPY": (date(2016, 1, 4), THROUGH), "NBIS": (date(2016, 1, 4), THROUGH),
                      "NEWCO": (date(2026, 10, 1), THROUGH), "OLDCO": (date(2016, 1, 4), date(2025, 3, 3))})
    checked = []
    rc = fch.run(store, api, tmp_path / "data", {"SPY"}, NOW, log=lambda s: None,
                 check=lambda data, log: checked.append(data) or 0)
    assert rc == 0
    rows = store.rows
    # a ticker Alpaca does not know: failed, in plain words
    assert rows["ZZZQ"]["status"] == "failed"
    assert "Alpaca does not know ZZZQ" in rows["ZZZQ"]["reason"] and "delisted" in rows["ZZZQ"]["reason"]
    # ten years of bars under the plain ticker, with the index's fetch: availability time 20:15 ET of each session
    nb = rows["NBIS"]
    assert (nb["status"], nb["store_key"], nb["first_bar"], nb["last_bar"]) == \
        ("ready", "NBIS", "2016-01-04", str(THROUGH))
    assert nb["reason"] is None and nb["sessions"] > 2500
    t = pq.read_table(db.bars_path(root, "NBIS")).to_pandas()
    avail = t["available_ts"].dt.tz_convert("America/New_York")
    assert (avail.dt.date == t["date"]).all() and (avail.dt.strftime("%H:%M") == "20:15").all()
    assert db.ref_path(root, "NBIS").exists()  # the adjusted reference, as for the index names
    # a current index member the store holds already: ready under the index's key, never fetched twice
    assert (rows["SKYD"]["status"], rows["SKYD"]["store_key"]) == ("ready", "SKYD@2026-11-05")
    assert "/v2/stocks/SKYD/bars" not in api.paths
    # a short history and a delisted one are ready, with a note
    assert rows["NEWCO"]["status"] == "ready" and "too short" in rows["NEWCO"]["reason"]
    assert rows["OLDCO"]["status"] == "ready" and "looks delisted" in rows["OLDCO"]["reason"]
    # a failed one waits until the owner asks again (kb_request_history re-queues it)
    assert rows["DONE"] == {**rows["DONE"], "status": "failed", "reason": "earlier"}
    # the manifest, hand_picked.csv (plain keys only), the corporate actions and the pit check
    listed = {r["key"] for r in db.read_manifest(root)}
    assert {"NBIS", "NEWCO", "OLDCO", "SKYD@2026-11-05", "SPY"} <= listed
    assert set(hr.read_hand_picked(root)) == {"NBIS", "NEWCO", "OLDCO"}
    assert hr.report_only_keys(root, {"SPY"}) == {"NBIS", "NEWCO", "OLDCO"}
    assert any(p.startswith("/v1/corporate-actions") for p in api.paths)
    assert db.actions_path(root).exists()
    assert checked == [tmp_path / "data"]


def test_alpaca_down_requeues_then_fails_after_three_nights(tmp_path):
    store_with_index(tmp_path)
    store = FakeStore([{"symbol": "NBIS", "status": "queued"}, {"symbol": "CRWV", "status": "queued"}])
    for night in (1, 2, 3):
        rc = fch.run(store, FakeAlpaca({}, down=True), tmp_path / "data", {"SPY"}, NOW, log=lambda s: None,
                     check=lambda d, log: 0)
        assert rc == 1
        assert store.rows["CRWV"]["status"] == "queued" and store.rows["CRWV"]["attempts"] == 0  # never tried
        if night < 3:
            assert (store.rows["NBIS"]["status"], store.rows["NBIS"]["attempts"]) == ("queued", night)
    assert store.rows["NBIS"]["status"] == "failed"
    assert "could not be reached on 3 nights (HTTP 503)" in store.rows["NBIS"]["reason"]


def test_ready_rows_are_kept_current_and_never_lose_their_bars(tmp_path):
    root = store_with_index(tmp_path)
    store = FakeStore([{"symbol": "NBIS", "status": "queued"}])
    known = {"NBIS": (date(2016, 1, 4), THROUGH - timedelta(days=7))}
    fch.run(store, FakeAlpaca(known), tmp_path / "data", {"SPY"}, NOW - timedelta(days=7), log=lambda s: None,
            check=lambda d, log: 0)
    assert store.rows["NBIS"]["status"] == "ready"
    first_last = store.rows["NBIS"]["last_bar"]
    fch.run(store, FakeAlpaca({"NBIS": (date(2016, 1, 4), THROUGH)}), tmp_path / "data", {"SPY"}, NOW,
            log=lambda s: None, check=lambda d, log: 0)
    assert store.rows["NBIS"]["status"] == "ready" and store.rows["NBIS"]["last_bar"] == str(THROUGH) != first_last
    # Alpaca forgets the ticker later: the stored bars stay, and so does `ready`
    fch.run(store, FakeAlpaca({}), tmp_path / "data", {"SPY"}, NOW + timedelta(days=3), log=lambda s: None,
            check=lambda d, log: 0)
    assert store.rows["NBIS"]["status"] == "ready" and db.bars_path(root, "NBIS").exists()


def test_migration_not_applied_is_a_warning_and_nothing_is_asked(tmp_path):
    store_with_index(tmp_path)
    store = FakeStore([])
    store.missing = True
    api = FakeAlpaca({})
    said = []
    assert fch.run(store, api, tmp_path / "data", {"SPY"}, NOW, log=said.append) == 3
    assert api.paths == [] and "migration 0062" in said[-1]


def test_hand_picked_errors_never_fail_the_night(tmp_path):
    """fetch_daily.py --check: a hand-picked key's bad bar is listed, not counted (the live path never reads it)."""
    from kaibot.ingest.daily_integrity import run_integrity

    root = store_with_index(tmp_path)
    good = bars(date(2016, 1, 4), THROUGH)
    bad = [dict(b) for b in good]
    bad[-3]["h"] = bad[-3]["l"] - 5  # high below low, inside the live window: a hard error
    api = FakeAlpaca({})
    api.get = lambda path, params: {"bars": bad, "next_page_token": None}
    db.fetch_key(api, db.Request("NBIS"), root, db.START, NOW, reference=False)
    hr.write_hand_picked(root, [{"symbol": "NBIS", "key": "NBIS"}], {"SPY"})
    said: list[str] = []
    counted = run_integrity(tmp_path / "data", log=said.append)
    listed = run_integrity(tmp_path / "data", log=said.append, report_only=hr.report_only_keys(root, {"SPY"}))
    without = run_integrity(tmp_path / "data", keys=["SPY", "SKYD@2026-11-05"], log=lambda s: None)
    assert counted["errors"] > listed["errors"] == without["errors"]
    assert any("Hand-picked keys" in s and "NBIS" in s for s in said)


def test_resolve_and_bias_label():
    meta = {"SKYD@2026-11-05": {"last": "2026-12-04"}, "SKYD@2019-01-02": {"last": "2020-01-02"}}
    got, missing = hr.resolve(["NBIS", "SKYD", "ZZZQ"], ["NBIS", "SKYD@2019-01-02", "SKYD@2026-11-05"],
                              lambda k: meta.get(k, {}))
    assert got == {"NBIS": "NBIS", "SKYD": "SKYD@2026-11-05"} and missing == ["ZZZQ"]
    assert hr.BIAS_LABEL == "hand-picked list: hindsight and survivorship bias"


def test_service_runs_the_drain_after_the_refresh():
    sh = (ROOT / "scripts" / "service_run.sh").read_text()
    i, j = sh.index("./scripts/fetch_daily.sh </dev/null"), sh.index("scripts/fetch_custom_history.py --env")
    assert i < j and "KAIBOT_CUSTOM_HISTORY" in sh


@pytest.mark.parametrize("reason,words", [("http_404", "does not know"), ("no_bars", "no daily prices"),
                                          ("asof_not_covered", "no usable daily prices")])
def test_refusal_words(reason, words):
    assert words in hr.refusal("ZZZQ", reason)


def test_research_reads_a_hand_picked_list_from_the_store_and_labels_it(tmp_path):
    """`--universe list --tickers ...`: exactly those tickers under their store keys; a missing one is named."""
    import yaml

    from kaibot.engine import daily_report as dr

    root = tmp_path / "data" / db.STORE
    etfs = ["XLK", "XLF"]
    api = FakeAlpaca({s: (date(2016, 1, 4), THROUGH) for s in ["SPY", *etfs, "AAPL", "NBIS", "CRWV"]})
    for s in ["SPY", *etfs, "AAPL", "NBIS", "CRWV"]:
        db.fetch_key(api, db.Request(s), root, db.START, NOW, reference=False)
    db.sync_actions(api, root, db.START, NOW)
    uni = tmp_path / "universe.yaml"
    uni.write_text(yaml.safe_dump({"market": "SPY", "sectors": {"XLK": ["AAPL"], "XLF": []}}))
    m, info = dr.load_store(tmp_path / "data", uni, "list", "2016-01-01", str(THROUGH), tickers=["NBIS", "CRWV"])
    assert info["stocks"] == 2 and info["hand_picked"]["keys"] == ["NBIS", "CRWV"]
    assert info["hand_picked"]["bias"] == hr.BIAS_LABEL
    with pytest.raises(SystemExit, match="no history in the daily store .* for ZZZQ"):
        dr.load_store(tmp_path / "data", uni, "list", "2016-01-01", str(THROUGH), tickers=["NBIS", "ZZZQ"])
    assert dr.list_sha(["nbis", "CRWV"]) == dr.list_sha(["CRWV", "NBIS"]) != dr.list_sha(["NBIS"])


def test_hand_picked_report_summary_carries_the_label():
    from kaibot.engine import daily_report as dr

    rep = {"version": "trend_momentum", "universe": "list", "oos_window": ["2017-05-01", "2024-12-31"],
           "status": "research", "rows": [], "neighbours": {}, "benchmarks": {}, "gate_b": [], "all_marks_pass": False,
           "runtime_s": 1, "bias_label": hr.BIAS_LABEL, "hand_picked": {"tickers": ["NBIS", "CRWV"]}}
    assert f"**{hr.BIAS_LABEL}** (NBIS, CRWV)" in dr.summary(rep)


def test_rescore_never_scores_a_hand_picked_run(tmp_path):
    """The gate treats a hand-picked run as a trial of its own: listed with its label, never a rule's account."""
    import gate_v3_rescore as rs

    from kaibot.evaluation import results

    rep = {"set": "engine_core", "universe_mode": "hand_picked", "rule": "trend_momentum", "version": "trend_momentum",
           "rows": [{"label": "trend_momentum|base|1x|cap100|hold", "spec": "trend_momentum", "kind": "grid",
                     "fill": "base", "cost": 1.0, "exposure_pct": 100.0}]}
    f = tmp_path / "engine_balanced_trend_momentum_list-abcd1234_20261205T120000.json"
    rows = results.rows(f, rep)
    assert rows and all(r.meta["universe_mode"] == "hand_picked" for r in rows)
    src = (ROOT / "scripts" / "gate_v3_rescore.py").read_text()
    assert 'every = [r for r in every if r.meta.get("universe_mode") != "hand_picked"]' in src
    assert rs.render  # the section "Runs on hand-picked lists (#1015)" is rendered from res["hand_picked"]
