"""#1224 (audit 4, W4-10): the upcoming-earnings calendar for the holdings Alpha Vantage's free calendar lacks.

Found on 12 Dec 2026 (read-only database query): the calendar had 221 rows, 10 of the 24 holdings among them, all
reporting after the card's 30 days (26 Jan - 3 Feb 2027), so the card was empty for that reason; the other 14
holdings (MA and TMO among them) had no row at all, and Alpha Vantage's calendar asked for MA alone answers only its
header. Now the symbols Alpha Vantage lacks are filled from Finnhub's free calendar with source "finnhub", in a
second write with the same fetched_at, and only once the database keeps a source per row (migration 0075)."""

from __future__ import annotations

import importlib.util
import re
from datetime import UTC, date, datetime
from pathlib import Path

from kaibot.ingest import alphavantage as av

ROOT = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 12)
UNI = ["MA", "TMO", "V", "BRK.B"]
AV_ROWS = [{"symbol": "V", "report_date": "2027-01-26", "fiscal_date_ending": "2026-12-31", "report_time": None,
            "estimate": 3.1, "currency": "USD"}]
FH = [{"symbol": "MA", "date": date(2027, 1, 28), "hour": "bmo", "year": 2026, "quarter": 4, "eps_estimate": 4.2},
      {"symbol": "V", "date": date(2027, 1, 27), "hour": "amc", "year": 2027, "quarter": 1, "eps_estimate": 3.0},
      {"symbol": "BRK.B", "date": date(2027, 2, 21), "hour": "", "year": 2026, "quarter": 4, "eps_estimate": None},
      {"symbol": "TMO", "date": date(2027, 6, 1), "hour": "amc", "year": 2027, "quarter": 1, "eps_estimate": 6.0},
      {"symbol": "ZZZ", "date": date(2027, 1, 5), "hour": "amc", "year": 2026, "quarter": 4, "eps_estimate": 1.0}]


def test_finnhub_fills_only_universe_symbols_alpha_vantage_lacks():
    rows = av.finnhub_fill(AV_ROWS, UNI, FH, TODAY)
    assert [(r["symbol"], r["report_date"], r["fiscal_date_ending"], r["report_time"], r["source"]) for r in rows] == [
        ("MA", "2027-01-28", "2026-12-31", "pre-market", "finnhub"),
        ("BRK.B", "2027-02-21", "2026-12-31", None, "finnhub")]  # V: Alpha Vantage has it; TMO: past 90 days
    assert rows[0]["estimate"] == 4.2 and rows[1]["estimate"] is None


def test_quarter_end():
    assert [av._quarter_end(2026, q).isoformat() for q in (1, 2, 3, 4)] == [
        "2026-03-31", "2026-06-30", "2026-09-30", "2026-12-31"]


def _script():
    spec = importlib.util.spec_from_file_location("fetch_av_earnings_fill", ROOT / "scripts" / "fetch_av_earnings.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Rec:
    def __init__(self, accepts=True):
        self.calls, self.accepts = [], accepts

    def rpc(self, fn, args):
        self.calls.append((fn, args))
        return {"upserted": len(args["p_rows"]), "accepts_source": True} if self.accepts else {"upserted": 1}


AT = datetime(2026, 12, 12, 2, 59, tzinfo=UTC)


def test_the_fill_is_written_with_the_same_fetched_at_once_the_database_keeps_the_source(capsys):
    mod, helper = _script(), Rec()
    asked = []

    def fh(missing, today, env):
        asked.append((missing, today))
        return FH, ""

    n = mod.fill_calendar(UNI, AV_ROWS, AT, None, fh, helper_factory=lambda: (helper, ""), accepts_source=True)
    assert n == 2 and asked == [(["BRK.B", "MA", "TMO"], date(2026, 12, 11))]  # 21:59 ET on 11 Dec
    [(fn, args)] = helper.calls
    assert fn == "kb_helper_calendar_refresh" and args["p_fetched_at"] == "2026-12-12T02:59:00+00:00"
    assert {r["source"] for r in args["p_rows"]} == {"finnhub"}


def test_no_finnhub_row_is_written_before_migration_0075(capsys):
    mod, helper = _script(), Rec(accepts=False)
    n = mod.fill_calendar(UNI, AV_ROWS, AT, None, lambda m, t, e: (FH, ""), helper_factory=lambda: (helper, ""),
                          accepts_source=False)
    assert n == 0 and helper.calls == [] and "migration 0075 pending" in capsys.readouterr().out


def test_run_calendar_reads_accepts_source_from_the_first_write(tmp_path, monkeypatch, capsys):
    mod = _script()
    monkeypatch.setattr(mod.av.time, "sleep", lambda s: None)
    csv = "symbol,name,reportDate,fiscalDateEnding,estimate,currency\nV,Visa,2027-01-26,2026-12-31,3.1,USD\n"

    def get(params):
        return csv

    helper = Rec()
    assert mod.run_calendar(UNI, tmp_path, get, 20, None, helper_factory=lambda: (helper, ""),
                            finnhub=lambda m, t, e: (FH, "")) == 0
    assert [len(a["p_rows"]) for _, a in helper.calls] == [1, 2]
    assert helper.calls[0][1]["p_fetched_at"] == helper.calls[1][1]["p_fetched_at"]
    old = Rec(accepts=False)
    assert mod.run_calendar(UNI, tmp_path / "b", get, 20, None, helper_factory=lambda: (old, ""),
                            finnhub=lambda m, t, e: (FH, "")) == 0
    assert len(old.calls) == 1


def test_without_a_finnhub_key_nothing_is_asked(monkeypatch, capsys):
    mod = _script()
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    assert mod.finnhub_rows(["MA"], TODAY, None) == (None, "no FINNHUB_API_KEY")


def test_0075_widens_the_source_and_keeps_the_rest():
    s = "\n".join(ln for ln in (ROOT / "migrations" / "0075_calendar_source_per_row.sql").read_text().splitlines()
                  if not ln.lstrip().startswith("--")).lower()
    assert "check (source in ('alphavantage', 'finnhub'))" in s
    assert re.findall(r"delete from (kaibot\.\w+)", s) == ["kaibot.earnings_calendar"]
    assert "where c.report_date < today" in s and "truncate" not in s
    assert "coalesce(nullif(r->>'source', ''), 'alphavantage')" in s and "'accepts_source', true" in s
    assert "c.fetched_at = v_latest" in s and "'source', c.source" in s
    for body in re.split(r"create or replace function ", s)[1:]:
        assert "security definer set search_path = ''" in body.split("as $$")[0]
    body = s.split("create or replace function public.kb_upcoming_earnings(")[1].split("end $$;")[0]
    assert body.index("if not kaibot.is_owner() then raise exception 'not authorised'") < body.index("from kaibot.run")
    assert "grant execute on function kaibot.earnings_calendar_refresh(jsonb, timestamptz) to service_role;" in s
    assert " to anon" not in s
