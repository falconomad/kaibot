"""#888 (audit 3 O-14, W-16): scripts/migration_record_check.py compares migrations/, docs/ops/migrations_pending.md
and production's migration history, and prints every difference.

No database and no network: the history comes from a list_migrations answer in a file, or from a stand-in `psql`
on PATH that prints rows and records its own argv and environment (so the test can see no password is passed)."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("migration_record_check", ROOT / "scripts" / "migration_record_check.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# production's history as list_migrations answered on 29 Nov 2026: it ends at 0047 (O-14)
PRODUCTION_0047 = [
    ("20261110132648", "kaibot_v2_init"), ("20261110150840", "lock_legacy_public_tables"),
    ("20261110150953", "dashboard_access"), ("20261110153210", "revoke_legacy_public_grants"),
    ("20261110154702", "engine_service_role_access"), ("20261110161115", "dashboard_controls"),
    ("20261110182626", "failsafe"), ("20261111100738", "m2_dashboard"), ("20261111100811", "m2_dashboard_numeric_fix"),
    ("20261111135614", "m3_room"), ("20261111142332", "0009_m3_dashboard"), ("20261111160036", "0010_m4_gate"),
    ("20261111163203", "0011_m5_config"), ("20261111165628", "0012_m5_exclude_limit"),
    ("20261111224645", "0013_engine_lease"), ("20261111231348", "0014_m5_custom_tickers_tables"),
    ("20261111231429", "0014_m5_custom_tickers_validation"), ("20261111231532", "0014_m5_custom_tickers_rpcs_a"),
    ("20261113090434", "m5_custom_tickers_remainder"), ("20261113090531", "m7_trial_registry"),
    ("20261113090610", "m7_strategy_registry"), ("20261113090630", "deadman_early_close"),
    ("20261113090705", "m7_ledger"), ("20261113174846", "deadman_overnight"),
    ("20261117124851", "m7_multiday_dashboard"), ("20261117125316", "kb_health_multiday_events"),
    ("20261117211612", "0022_deadman_exdate"), ("20261118144321", "0023_stock_summary"),
    ("20261118153259", "0024_kb_ticker_check_answer"), ("20261118211645", "0025_llm_budget_caps"),
    ("20261118211713", "0026_ai_lifetime_cap"), ("20261118223923", "0027_summary_over_reservation"),
    ("20261119002957", "0028_stop_none_by_design"), ("20261119091555", "0029_kb_health_engine_followup_events"),
    ("20261119092058", "0030_deadman_planned_row_not_gone"), ("20261119211239", "0031_kb_health_news_feed_events"),
    ("20261120164547", "0032_price_stream_channel"), ("20261120235816", "0033_kb_health_engine_health_events"),
    ("20261121004420", "0034_ledger_multi_day"), ("20261121005121", "0035_market_notices"),
    ("20261121014146", "0036_kb_health_dynamic_events"), ("20261122090708", "0037_accept_reconcile_command"),
    ("20261122090726", "0038_helper_role"), ("20261122090745", "0039_kb_health_m9_events"),
    ("20261123210716", "0040_accept_unbooked"), ("20261123211000", "0041_engine_lease_machine"),
    ("20261123211030", "0042_engine_lease_epoch"), ("20261124212900", "0043_headline_feed"),
    ("20261124212930", "0044_deadman_idempotency_key"), ("20261124213000", "0045_invites"),
    ("20261125194200", "0046_auth_followups"), ("20261125194230", "0047_helper_shadow_results"),
]
# the eight rows the backfill adds (scripts/backfill_migration_history.sql, timestamp form)
BACKFILL = [
    ("20261126154527", "0048_invite_hardening"), ("20261126154528", "0049_overview_engine_heartbeat"),
    ("20261126154529", "0050_tape_multiday_fills"), ("20261126154530", "0051_deadman_alerts"),
    ("20261126154531", "0052_stock_summary_licence"), ("20261126173926", "0053_helper_held_symbols"),
    ("20261126212250", "0054_earnings_calendar"), ("20261126235013", "0055_kb_health_unregistered_event_alert"),
]
FILES_0055 = [f"{n:04d}" for n in range(1, 56)]
RECORD_0055 = {n: "applied" for n in FILES_0055}
# Production today: the backfill, then 0056 applied by Product on 30 Nov 2026 through the Supabase connection.
APPLIED_0056 = [("20261130084337", "0056_tape_every_sale_broker_time"),
                ("20261130105806", "0057_alarms_off_the_mac"),  # and 0057 and 0058, applied by Product the same day
                ("20261130112549", "0058_narrow_calendar_writer"),  # (#852, #838)
                ("20261130124447", "0059_default_rights_closed"),  # and 0059 (#892)
                ("20261205171702", "0061_mfa_aal2_owner_helper"),  # 0061 on 5 Dec (#998); 0060 still pending
                ("20261205194432", "0062_custom_list_history"),  # 0062 on 5 Dec (#1015)
                ("20261205202705", "0063_upcoming_earnings_latest_fetch"),  # 0063 on 5 Dec (#877); 0060 pending
                # 12-14 Dec 2026: production's rows as Product read them on 14 Dec (several out of number order:
                # 0070-0071 after 0072, 0060/0065/0069 on 14 Dec, 0076 before 0075; the record dates each of them)
                ("20261212123342", "0064_watchdog_silent_alarm"), ("20261212123417", "0066_schema_level"),
                ("20261212150355", "0067_book_closed_intraday_sale"), ("20261212174102", "0068_trial_registry_mirror"),
                ("20261212194303", "0072_price_history"), ("20261212194349", "0070_results_and_level_limits"),
                ("20261212194406", "0071_rule_card"), ("20261214080549", "0060_drop_dead_owner_policies"),
                ("20261214080926", "0065_bound_database_size"), ("20261214081005", "0069_schema_level_no_gap"),
                ("20261214170006", "0073_rule_builder_store"), ("20261214170119", "0074_push_notifications"),
                ("20261214171038", "0081_notify_claim_where"),  # 0081 before 0075-0080 (#1465)
                ("20261214190805", "0076_daily_close"), ("20261214201639", "0075_calendar_source_per_row"),
                ("20261214201728", "0077_change_log"), ("20261214211721", "0078_tracking_and_statement"),
                ("20261214211737", "0079_tracking_report_2026_12_04"),
                # 15-16 Dec 2026: 0080 (owner), 0082-0083 (Product) on 15 Dec, 0084 (Product) on 16 Dec
                ("20261215112755", "0080_deadman_split_ghost_hold"), ("20261215113409", "0082_rule_test_runner"),
                ("20261215120342", "0083_rule_experiment_passed_only"),
                ("20261216164946", "0084_kb_health_halt_events"), ("20261216174525", "0085_rule_drafter"),
                ("20261217154720", "0086_rule_preview"),
                ("20261218020852", "0087_rule_test_full_gate"), ("20261218025116", "0088_kb_health_new_events"),
                ("20261218033400", "0089_rule_builder_count_and_freeze"),
                ("20261218050516", "0090_service_role_narrow"),
                ("20261218055755", "0091_notify_poke_where"), ("20261218055757", "0092_mfa_factor_change_log"),
                ("20261218071234", "0093_deadman_key_probe"),
                ("20261221213422", "0094_deadman_rule_stops_no_book_sale"),
                ("20261221231625", "0095_ai_audit6_p3"),
                ("20261222065331", "0096_plain_line_texts"),
                ("20261222065355", "0097_event_writer_chain"),
                ("20261222065435", "0098_notify_push_hosts"),
                ("20261222065437", "0099_accept_foreign_fills_shown"),
                ("20261222065712", "0100_results_orders"),
                ("20261222082211", "0101_rule_test_push"),
                ("20261222092927", "0102_notify_path_alarm"),
                ("20261223233201", "0103_run_profiles"),
                ("20261223233202", "0104_run_profile_book_live"),
                ("20261223233203", "0105_run_profile_market_filter_live"),
                ("20261223233204", "0106_run_profile_net_switches_live"),
                ("20261223233205", "0107_run_profile_custom_rule"),
                ("20261223233206", "0108_side_runs"),
                ("20261223233207", "0109_main_run_nets"),
                ("20261225074647", "0110_command_expected_run"),
                ("20261225074804", "0111_new_run_names_what_it_replaces"),
                ("20261225074956", "0112_owner_alarms_push"),
                ("20261225075055", "0113_run_profile_own_rule"),
                ("20261225075146", "0114_run_profile_price_exits"),
                ("20261225075148", "0115_run_profile_own_signals"),
                ("20261225075150", "0116_run_profile_more_exits"),
                ("20261225075152", "0117_run_profile_market_weak"),
                ("20261225075153", "0118_run_profile_sell_parts_limits"),
                ("20261225075327", "0119_run_profile_sizes_lists"),
                ("20261225154317", "0121_levels_fills_promotions"),  # before 0120, which waited for the owner
                ("20261225235000", "0120_run_profile_test_options"),
                ("20261225235859", "0122_sales_in_parts_and_splits"),
                ("20261226051932", "0124_notifications_know_their_run"),  # before 0123, which waited for the owner
                ("20261226051957", "0125_dividend_of_the_sale_day"),
                ("20261226081800", "0123_agreements"),
                ("20261226171132", "0126_why_nothing_was_bought"),
                ("20261226171227", "0127_what_the_owner_is_told"),
                ("20261226223811", "0128_said_once_and_never_empty"),
                ("20261227005706", "0129_what_is_left_of_a_close"),
                ("20261227031122", "0130_every_outage_is_said"),
                ("20261227093132", "0131_the_plan_knows_what_you_asked"),
                ("20261227150419", "0132_a_new_ticker_is_no_sale"),
                ("20261227220801", "0133_a_limit_that_holds_a_buy_is_said"),
                ("20261228034825", "0134_no_reminder_after_the_end_line"),
                ("20261228034905", "0135_bought_and_sold_the_same_day"),
                ("20261228044741", "0136_the_closed_list_keeps_its_sales"),
                ("20261228070814", "0137_a_weak_market_is_said"),
                ("20261228080452", "0138_a_weak_market_may_still_change_sizes"),
                ("20261228130220", "0139_a_held_trim_is_a_sale"),
                ("20261228140124", "0140_two_sales_in_one_session"),
                ("20261228211157", "0141_a_new_ticker_keeps_its_sector"),
                ("20261228211300", "0142_a_held_plan_says_what_holds"),
                ("20261228222221", "0143_a_late_plan_knows_its_day")]


def test_every_production_row_has_a_number():
    assert all(mod.number_of(name) for _, name in PRODUCTION_0047 + BACKFILL)


def test_production_as_the_audit_found_it_shows_the_eight_missing_rows():
    """O-14 as it stood: 0048-0055 live and in the files, absent from the history."""
    diffs = mod.compare(FILES_0055, PRODUCTION_0047, RECORD_0055)
    assert diffs == [f"history: {n:04d} has no row in supabase_migrations.schema_migrations" for n in range(48, 56)] + [
        f"record: {n:04d} is applied in migrations_pending.md but has no history row" for n in range(48, 56)]


def test_the_backfill_brings_it_to_zero_differences():
    assert mod.compare(FILES_0055, PRODUCTION_0047 + BACKFILL, RECORD_0055) == []


def test_the_versions_the_backfill_script_writes_are_the_ones_tested_here():
    sql = (ROOT / "scripts" / "backfill_migration_history.sql").read_text()
    for version, name in BACKFILL:
        num, slug = name[:4], name[5:]
        t = f"{version[:4]}-{version[4:6]}-{version[6:8]} {version[8:10]}:{version[10:12]}:{version[12:]}+00"
        assert f"('{num}', " in sql and f"'{slug}'," in sql and f"timestamptz '{t}'" in sql, name


def test_the_old_record_saying_pending_is_a_difference_against_a_full_history():
    record = {**RECORD_0055, "0055": "pending"}
    assert mod.compare(FILES_0055, PRODUCTION_0047 + BACKFILL, record) == [
        "record: 0055 is pending in migrations_pending.md but the history has it"]


@pytest.mark.parametrize(("history", "files", "expect"), [
    pytest.param([("1", "0001_a"), ("2", "mystery")], ["0001"], "history: row 2 mystery names no migration number",
                 id="unplaceable-row"),
    pytest.param([("1", "0001_a"), ("2", "0002_b")], ["0001"], "history: 0002 has a row (2) but no file",
                 id="row-without-file"),
    pytest.param([("1", "0002_b"), ("2", "0001_a")], ["0001", "0002"], "history: row 2 0001_a (0001) comes after 1",
                 id="out-of-order"),
    pytest.param([("1", "0001_a")], ["0001", "0002"], "history: 0002 has no row", id="gap"),
])
def test_it_catches(history, files, expect):
    record = {n: "applied" for n in files}
    diffs = mod.compare(files, history, record)
    assert any(d.startswith(expect) for d in diffs), diffs


# 14 Dec 2026 (Product): 0060 was applied on 14 Dec, after 0072 (12 Dec). Rows in version order: 0001, 0072, 0060.
LATE = [("20261110000000", "0001_a"), ("20261212194303", "0072_b"), ("20261214080549", "0060_c")]
LATE_FILES = ["0001", "0060", "0072"]


def test_a_late_apply_that_the_record_dates_is_a_note_not_a_difference():
    record = {n: "applied" for n in LATE_FILES}
    notes: list[str] = []
    assert mod.compare(LATE_FILES, LATE, record, {"0060": {"20261214"}}, notes) == []
    assert notes == ["applied out of order: 0060 after 0072 (row 20261214080549 0060_c comes after 20261212194303; "
                     "the record says applied on that date)"]


@pytest.mark.parametrize(("record", "dates"), [
    pytest.param({"0001": "applied", "0060": "applied", "0072": "applied"}, {}, id="applied-without-a-date"),
    pytest.param({"0001": "applied", "0060": "applied", "0072": "applied"}, {"0060": {"20261213"}},
                 id="applied-on-another-date"),
    pytest.param({"0001": "applied", "0060": "pending", "0072": "applied"}, {"0060": {"20261214"}},
                 id="record-says-pending"),
    pytest.param({"0001": "applied", "0072": "applied"}, {"0060": {"20261214"}}, id="no-record-entry"),
])
def test_a_late_apply_the_record_does_not_date_as_applied_is_still_out_of_order(record, dates):
    notes: list[str] = []
    diffs = mod.compare(LATE_FILES, LATE, record, dates, notes)
    assert ("history: row 20261214080549 0060_c (0060) comes after 20261212194303 (0072): out of order") in diffs
    assert notes == []


def test_the_record_dates_reader_reads_applied_entries_only():
    text = ("x\n\n## What production has now\n\n- 0001-0002: **applied by Product on 5 Dec 2026, 17:17 UTC**.\n"
            "- 0003: **applied by the owner on 14 Dec 2026 morning** (12 Dec 2026's file).\n"
            "- 0004: **pending** (14 Dec 2026).\n- 0005: **applied in production**.\n\n## Apply in this order\n"
            "- 0006: applied on 1 Jan 2027.\n")
    assert mod.record_dates(text) == {"0001": {"20261205"}, "0002": {"20261205"}, "0003": {"20261214", "20261212"},
                                      "0005": set()}


def test_a_pending_migration_without_a_history_row_is_no_difference():
    """#884: a new migration the record calls pending has no history row yet; that is the record working, not a drift.
    Once applied (a history row) while the record still says pending, it is a difference again (the test above)."""
    files = FILES_0055 + ["0056"]
    record = {**RECORD_0055, "0056": "pending"}
    assert mod.compare(files, PRODUCTION_0047 + BACKFILL, record) == []
    assert mod.compare(files, PRODUCTION_0047 + BACKFILL, {**record, "0056": "applied"}) == [
        "history: 0056 has no row in supabase_migrations.schema_migrations",
        "record: 0056 is applied in migrations_pending.md but has no history row"]


def test_a_file_missing_from_the_record_is_a_difference():
    diffs = mod.compare(["0001"], [("1", "0001_a")], {})
    assert diffs == ["record: 0001 has no entry in docs/ops/migrations_pending.md"]


def test_the_record_reader_reads_the_list_and_ranges():
    text = ("x\n\n## What production has now\n\n- 0001-0003: applied.\n- 0004: **applied by Product**.\n"
            "- 0005: **pending** (step 1 below).\n- 0006: not applied.\n\n## Apply in this order\n- 0007: applied.\n")
    assert mod.record_status(text) == {"0001": "applied", "0002": "applied", "0003": "applied", "0004": "applied",
                                       "0005": "pending", "0006": "pending"}


def test_the_repo_record_and_files_agree_with_a_backfilled_production():
    """The repository side of the ticket's done-when: with the backfill's rows, the comparison prints 0 differences."""
    text = mod.RECORD.read_text()
    diffs = mod.compare(mod.repo_numbers(), PRODUCTION_0047 + BACKFILL + APPLIED_0056, mod.record_status(text),
                        mod.record_dates(text), bodies=mod.record_bodies(text))
    assert diffs == []


# ---------------------------------------------------------------- main(): the two sources


def test_main_reads_a_list_migrations_answer(tmp_path, capsys):
    f = tmp_path / "h.json"
    f.write_text(json.dumps({"migrations": [{"version": v, "name": n} for v, n in PRODUCTION_0047]}))
    assert mod.main(["--json", str(f)]) == 1
    out = capsys.readouterr().out
    # 34 as before, plus two each for 0060, 0065, 0067-0143 (applied in the record since 14-28 Dec 2026)
    assert out.rstrip().splitlines()[-1].startswith("migration record: 192 differences")
    f.write_text(json.dumps([{"version": v, "name": n} for v, n in PRODUCTION_0047 + BACKFILL + APPLIED_0056]))
    assert mod.main(["--json", str(f)]) == 0
    assert "migration record: 0 differences" in capsys.readouterr().out


def test_main_says_failed_when_the_history_cannot_be_read(tmp_path, capsys):
    assert mod.main(["--json", str(tmp_path / "none.json")]) == 2
    assert "FAILED to read the history" in capsys.readouterr().out


def _fake_psql(tmp_path: Path, rows: list[tuple[str, str]], code: int = 0, net: str = "f\tf\tf",
               net_code: int = 0) -> Path:
    """A stand-in psql: the history rows for the history query; `net` (anon's USAGE on `net`, anon's and
    authenticated's EXECUTE on net.http_post) for the B6-9 query (#1588)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    data = tmp_path / "rows.tsv"
    data.write_text("".join(f"{v}\t{n}\n" for v, n in rows))
    (tmp_path / "net.tsv").write_text(net + "\n")
    psql = bindir / "psql"
    psql.write_text(f"""#!/bin/sh
printf '%s\\n' "$@" > "{tmp_path}/argv"
printf '%s|%s\\n' "${{PGOPTIONS:-}}" "${{PGPASSWORD:-unset}}" > "{tmp_path}/env"
[ {code} -eq 0 ] || {{ echo 'psql: connection refused' >&2; exit {code}; }}
case "$*" in
  *has_schema_privilege*)
    printf '%s\\n' "$*" > "{tmp_path}/net_argv"
    [ {net_code} -eq 0 ] || {{ echo 'psql: permission denied for schema net' >&2; exit {net_code}; }}
    cat "{tmp_path}/net.tsv"; exit 0 ;;
esac
cat "{data}"
""")
    psql.chmod(psql.stat().st_mode | stat.S_IXUSR)
    return bindir


def test_main_through_a_libpq_service_is_read_only_and_puts_no_password_in_argv(tmp_path, monkeypatch, capsys):
    bindir = _fake_psql(tmp_path, PRODUCTION_0047 + BACKFILL + APPLIED_0056)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("PGPASSWORD", "must-not-be-used")
    assert mod.main(["--service", "kaibot-prod"]) == 0
    argv = (tmp_path / "argv").read_text().splitlines()
    assert argv[0] == "service=kaibot-prod" and not any("password" in a.lower() or "://" in a for a in argv)
    assert (tmp_path / "env").read_text().strip() == "-c default_transaction_read_only=on|unset"
    assert "0 differences" in capsys.readouterr().out


@pytest.mark.parametrize("service", ["postgresql://postgres:pw@db.example/postgres", "host=x password=y", ""])
def test_a_connection_string_is_refused_as_a_service(service, capsys):
    assert mod.main(["--service", service]) == 2
    assert "libpq service name" in capsys.readouterr().out


def test_a_psql_failure_is_reported_as_failed(tmp_path, monkeypatch, capsys):
    bindir = _fake_psql(tmp_path, [], code=2)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    assert mod.main(["--service", "kaibot-prod"]) == 2
    assert "connection refused" in capsys.readouterr().out


# ---------------------------------------------------------------- B6-9 (#1588): `net` closed to the API roles
@pytest.mark.parametrize(("answer", "found"), [
    ("f\tf\tf", []),
    ("t\tf\tf", ["net: anon has USAGE on schema net"]),
    ("f\tt\tf", ["net: anon may EXECUTE net.http_post"]),
    ("f\tf\tt", ["net: authenticated may EXECUTE net.http_post"]),
    ("t\tt\tt", ["net: anon has USAGE on schema net", "net: anon may EXECUTE net.http_post",
                 "net: authenticated may EXECUTE net.http_post"]),
])
def test_b6_9_each_open_door_to_net_is_a_difference(answer, found):
    got = mod.net_problems(answer)
    assert [g.split(" (")[0] for g in got] == found
    assert all("#892" in g for g in got)


@pytest.mark.parametrize("answer", ["", "0001\t0001_m", "f\tf", "x\ty\tz"])
def test_b6_9_an_answer_it_cannot_read_is_a_difference(answer):
    (got,) = mod.net_problems(answer)
    assert got.startswith("net: could not read")


def test_b6_9_the_query_asks_the_three_questions():
    q = mod.NET_SQL
    assert "has_schema_privilege('anon', 'net', 'usage')" in q
    assert "has_function_privilege('anon', p.oid, 'execute')" in q
    assert "has_function_privilege('authenticated', p.oid, 'execute')" in q
    assert "proname = 'http_post'" in q


def test_b6_9_main_fails_when_anon_can_use_net(tmp_path, monkeypatch, capsys):
    bindir = _fake_psql(tmp_path, PRODUCTION_0047 + BACKFILL + APPLIED_0056, net="t\tt\tf")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    assert mod.main(["--service", "kaibot-prod"]) == 1
    out = capsys.readouterr().out
    assert "net: anon has USAGE on schema net" in out and "net: anon may EXECUTE net.http_post" in out
    assert "migration record: 2 differences" in out
    assert "service=kaibot-prod" in (tmp_path / "net_argv").read_text()  # through the same libpq service


def test_b6_9_main_fails_when_the_net_check_cannot_run(tmp_path, monkeypatch, capsys):
    bindir = _fake_psql(tmp_path, PRODUCTION_0047 + BACKFILL + APPLIED_0056, net_code=1)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    assert mod.main(["--service", "kaibot-prod"]) == 1
    out = capsys.readouterr().out
    assert "net: could not read" in out and "permission denied for schema net" in out


def test_b6_9_a_list_migrations_file_has_no_database_to_ask(tmp_path, capsys):
    f = tmp_path / "h.json"
    f.write_text(json.dumps([{"version": v, "name": n} for v, n in PRODUCTION_0047 + BACKFILL + APPLIED_0056]))
    assert mod.main(["--json", str(f)]) == 0
    assert "net:" not in capsys.readouterr().out


# ---------------------------------------------------------------- gaps and the schema level (#1253, audit 4 O-4)
def _rows(numbers):
    return [(f"2026{n:010d}", f"{n:04d}_m") for n in numbers]


def test_the_level_stops_below_the_first_gap_as_0069_does():
    # production on 12 Dec 2026: 0060 and 0065 not applied, 0066 applied; 0066's function answered 66
    hist = PRODUCTION_0047 + _rows(n for n in range(48, 67) if n not in (60, 65))
    assert mod.schema_level(hist) == 59
    assert mod.gaps(hist) == ["0060", "0065"]
    assert mod.schema_level(hist + _rows([60])) == 64
    assert mod.schema_level(hist + _rows([60, 65])) == 66 and mod.gaps(hist + _rows([60, 65])) == []


def test_the_level_reads_a_bare_number_version_and_ignores_the_unnumbered_rows():
    assert mod.schema_level([("20261101000000", "kaibot_v2_init")]) is None
    assert mod.schema_level([("0040", "accept_unbooked"), *_rows(range(22, 40)), *_rows([41])]) == 41
    assert mod.schema_level(_rows([9, 12])) == 12  # nothing from 0022 on: the highest row, as 0069
    assert mod.schema_level(_rows([9, 23])) == 21


def test_main_prints_the_gaps_and_the_level(tmp_path, capsys):
    hist = PRODUCTION_0047 + _rows(n for n in range(48, 67) if n not in (60, 65))
    f = tmp_path / "m.json"
    f.write_text(json.dumps([{"version": v, "name": n} for v, n in hist]))
    mod.main(["--json", str(f)])
    out = capsys.readouterr().out
    assert "gaps: 0060, 0065 have no history row" in out and "kb_schema_level answers 0059" in out
    assert "schema level: 0059" in out
