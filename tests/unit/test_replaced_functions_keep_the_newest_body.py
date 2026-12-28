"""Audit 8 O8-1 (#2038): a migration that replaces a function starts from that function's NEWEST earlier body.

0109 replaced kaibot.deadman_tick from 0093's body and so took out what 0102 had added; its own test compared with 0093
too. Here every `create or replace function` from 0103 on is compared with the newest earlier definition of the same
signature: a code line that is gone must be listed in GONE with the reason."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

MIG = Path(__file__).resolve().parents[2] / "migrations"
FIRST = "0103"
GONE = {  # (migration, function): (code lines of the newest earlier body that it changes or drops, why)
    ("0112", "public.kb_health"): (1, "the event list goes on after its last name (#2090)"),
    ("0112", "kaibot.notify_safety_text"): (1, "the watchdog's words say what it sold (#2090)"),
    ("0113", "kaibot.deadman_wants_stop"): (1, "the rules without an own stop, with the owner's own rule added"),
    ("0119", "kaibot.run_profile_check"): (2, "whole numbers may be off too; the list is copied in"),
    ("0111", "public.kb_profile_save"): (2, "the level change names its run (#1999)"),
    ("0121", "public.kb_profile_save"): (19, "compared with the run's level (R1-DATABASE-1, -2)"),
    ("0121", "kaibot.side_run_promotion_refused"): (2, "a failed promotion too (R1-DATABASE-4)"),
    # each of these lines is back with the broker's own time of the fill or the session that holds it (R1-DATABASE-3)
    ("0121", "public.kb_book_closed"): (11, "the day of a fill, and the session that holds it"),
    ("0121", "public.kb_statement"): (4, "the day of a fill"),
    ("0121", "public.kb_results"): (13, "the day of a fill, and the session that holds it"),
    ("0121", "public.kb_results_orders"): (1, "the day of a fill"),
    ("0121", "public.kb_tape"): (1, "the day of a fill"),
    ("0121", "public.kb_multiday_plan"): (1, "the day of a fill"),
    ("0121", "public.kb_notify_claim"): (1, "a message waits for the one that takes its place (R1-DATABASE-5)"),
    ("0121", "public.kb_deadman_state"): (9, "each job's own newest finished run (R2-OPS-2)"),
    ("0122", "public.kb_book_closed"): (16, "all sales of the holding, not only the last; splits (R7-APP-2, -3)"),
    ("0122", "public.kb_results"): (5, "a sold share's cost in the shares of its own day (R7-APP-3)"),
    # each of these lines is back with the run in the key and the address (R8-APP-1)
    ("0124", "kaibot.notify_handle"): (10, "the run of an event, in the keys and the address"),
    ("0124", "kaibot.notify_order_text"): (1, "the rule is read out of the key"),
    ("0124", "kaibot.notify_due"): (15, "the reminder in the run's state, its address; null is not 'all filled' (R9)"),
    ("0125", "public.kb_book_closed"): (1, "the dividend of the sale's day (R11-APP-3)"),
    ("0125", "public.kb_results"): (1, "the dividend of the sale's day (R11-APP-3)"),
    # each of these lines is back; the first two say it only where a difference was found
    ("0126", "kaibot.notify_buying_stopped"): (1, "a broker that could not be read is no difference (R15-APP-1)"),
    ("0126", "kaibot.notify_safety_text"): (1, "a broker that could not be read is no difference (R15-APP-1)"),
    ("0126", "kaibot.notify_due"): (1, "the summary says what the plan left out (R15-APP-4, -6)"),
    # each of these lines is back with other words or another number (R16-ENGINE-1, -2); nothing the body did is gone
    ("0127", "kaibot.notify_handle"): (5, "the run's own number of stocks; 'Nothing to sell or buy'"),
    ("0127", "kaibot.notify_due"): (2, "'no buys' when stocks are held; 'No planned orders' beside a stop's sale"),
    # each of these lines is back, reading its value so that a malformed one no longer stops the event (R17-APP-4)
    ("0128", "kaibot.notify_books_cause"): (1, "a difference that is no object is a cause of its own"),
    ("0128", "kaibot.notify_handle"): (13, "a number, a day or a side that cannot be read"),
    ("0128", "public.kb_health"): (1, "the event list goes on after its last name (R17-QA-3)"),
    ("0129", "public.kb_book"): (1, "the last comparison goes on with what is left of it (R18-APP-1)"),
    # each of these lines is back with the last check-in's time in the key and the tag, once for each outage (R19-APP-1)
    ("0130", "kaibot.notify_due"): (4, "'kaibo is not running' and 'Orders are due': the key and the tag of each"),
    # only added to: the plan's words while everything is to be sold, and a held buy's reason (R23-APP-1)
    ("0131", "kaibot.notify_handle"): (0, "every line of 0128's body is there"),
    ("0131", "kaibot.notify_held_words"): (0, "every line of 0124's body is there"),
    # each of these lines is back, reading `pos` and `ev` (the rows under the name a stock has now) in place of the
    # two tables (R28-APP-1); tests/test_audit_loop_28_0132_sql.py runs both bodies beside each other
    # and since round 29 which of two holdings of one name a row is of
    ("0132", "public.kb_book_closed"): (44, "a holding's rows and events under the name it has now"),
    ("0132", "public.kb_results"): (33, "a holding's rows and events under the name it has now"),
    ("0132", "public.kb_results_orders"): (3, "the stock under the name it has now"),
    ("0132", "public.kb_book"): (7, "the stock under the name it has now; what a spin-off moved"),
    ("0132", "public.kb_statement"): (2, "the event list goes on after its last name and value (R29-APP-1)"),
    # each of these lines is back: the buys that a limit holds back are taken out and said on their own (R30-APP-1)
    ("0133", "kaibot.notify_due"): (9, "the buys that no limit holds back; what size changes make room for"),
    ("0133", "kaibot.notify_handle"): (3, "size changes; the title and the life of a late plan (R37-APP-2)"),
    ("0133", "kaibot.plan_left_out"): (1, "the statement goes on after its last sentence"),
    ("0133", "public.kb_multiday_plan"): (1, "the event's id is read too"),
    # each of these lines is back around the same cost, less what a spin-off took of it (the review of 0132)
    ("0133", "public.kb_book_closed"): (5, "a share's cost after a spin-off; what is why it closed (R31-APP-2)"),
    ("0133", "public.kb_results"): (2, "a share's cost after a spin-off booked before the sale"),
    ("0133", "public.kb_tape"): (1, "the event's id is read too (R31-APP-2)"),
    # each of these lines is back around the same cost, with the shares bought earlier in the session (R47-WEB-1)
    ("0135", "public.kb_results"): (3, "a share's cost with what was bought earlier in the session"),
    # each of these lines is back with one more thing it counts (R48-WEB-1 and the review of 0135)
    ("0136", "public.kb_results"): (1, "shares bought before a split of the same day, in the shares of the sale"),
    ("0136", "kaibot.notify_order_text"): (2, "a fill that names no run"),
    # the line is back behind the sentence for a weak market (R50-WEB-1)
    ("0137", "kaibot.limit_words"): (1, "a week without buys because the market is weak"),
    # the line is back with the day's plan asked too (R52-PHONE-1)
    ("0139", "kaibot.notify_handle"): (2, "a held trim is a sale; the rule's own pause leaves the sizes"),
    ("0139", "kaibot.notify_order_text"): (2, "the sale of a part of a holding (R52-PHONE-2)"),
    ("0139", "kaibot.plan_limits"): (1, "all places taken, said in the evening (R54-WEB-2)"),
    ("0139", "kaibot.notify_places"): (1, "a Custom rule may hold more than the levels' 30 stocks"),
    ("0139", "public.kb_multiday_plan"): (1, "the evening's sales by the rule's own lines"),
    ("0140", "public.kb_book_closed"): (1, "the price of the last part, from its fills (R57-WEB-2)"),
    ("0141", "public.kb_book"): (3, "the decision, also asked under the name before (R63-WEB-1)"),
    ("0141", "kaibot.notify_order_text"): (1, "the cost of a new share on a split's day"),
    ("0142", "kaibot.notify_due"): (3, "the summary of 'Sell everything' waits for all of it (R67-WEB-1)"),
    ("0142", "kaibot.plan_limits"): (1, "a late decision has no plan of its own yet (R71-PHONE-1)"),
    ("0143", "kaibot.plan_known"): (2, "the week of the size changes stays the decision's own (R72-WEB-1); cash aside limits the stocks too (R73-WEB-1)"),
}


def _args(sig: str) -> str:
    """The argument types: names and defaults dropped, so an overload is its own function."""
    out = []
    for a in filter(None, (x.strip() for x in re.split(r",(?![^(]*\))", sig))):
        out.append(re.split(r"\s+default\s+|\s*=\s*", a.lower())[0].split()[-1])
    return ",".join(out)


def definitions(path: Path):
    s = path.read_text()
    for m in re.finditer(r"create\s+(?:or\s+replace\s+)?function\s+([\w.]+)\s*\(((?:[^()]|\([^()]*\))*)\)", s, re.I):
        q = re.search(r"\bas\s+(\$\w*\$)", s[m.end():], re.I)
        if q:
            a = m.end() + q.end()
            yield m.group(1).lower(), _args(m.group(2)), s[a:s.index(q.group(1), a)]


def _code(body: str) -> Counter:
    lines = (re.sub(r"\s*--.*", "", ln).strip() for ln in body.splitlines())
    return Counter(ln for ln in lines if ln)


def lost(files) -> dict:
    newest, out = {}, {}
    for p in files:
        n = p.name[:4]
        for name, args, body in definitions(p):
            before = newest.get((name, args))
            if n >= FIRST and before is not None:
                gone = _code(before[1]) - _code(body)
                if gone:
                    out[(n, name)] = (before[0], sorted(gone.elements()))
            newest[(name, args)] = (n, body)
    return out


def test_no_replaced_function_drops_a_line_of_its_newest_earlier_body():
    for key, (since, lines) in lost(sorted(MIG.glob("0*.sql"))).items():
        assert len(lines) <= GONE.get(key, (0, ""))[0], f"{key} drops code of {since}'s body: {lines}"


def test_the_check_sees_a_body_built_from_an_older_one(tmp_path):
    fn = "create or replace function kaibot.f(p_now timestamptz default null) returns text as $$\nbegin\n{}end $$;\n"
    for n, body in (("0093", "a;\n"), ("0102", "a;\nalarm;\n"), ("0109", "a;\nnet off;\n")):
        (tmp_path / f"{n}_x.sql").write_text(fn.format(body))
    assert lost(sorted(tmp_path.glob("*.sql"))) == {("0109", "kaibot.f"): ("0102", ["alarm;"])}
