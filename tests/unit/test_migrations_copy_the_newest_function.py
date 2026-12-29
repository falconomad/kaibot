"""A migration that replaces a function starts from the newest version of it (audit 8: O8-1, and #2000).

`create or replace function` puts a whole body in place, so a copy made from an older version silently takes back what
came after it: 0109's `deadman_tick` was copied from 0093 and dropped 0102's push alarm; 0111's `kb_profile_save` was
copied from 0103 before 0103 got the market filter's check. Each file that replaces an earlier function therefore says
here what it was copied from: the file, and a fingerprint of that version (comments and spacing do not count).

Red? Another file changed or replaced the function since. Take over what changed, then write the values the message
gives. Never only the values."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

MIG = Path(__file__).resolve().parents[2] / "migrations"
FIRST = "0103"  # the older ones are applied and never change again

# file -> function -> (the file it was copied from, the fingerprint of that version)
COPIED = {
    "0108": {"public.kb_profile_capabilities()": ("0103", "89921998baf4")},
    "0109": {"kaibot.deadman_check(boolean, boolean, timestamptz)": ("0080", "124afae262a8"),
             "kaibot.deadman_tick(timestamptz)": ("0102", "dd5a5d83fbca")},
    "0110": {"public.kb_command(text, text, jsonb)": ("0099", "8161d03676ed")},
    "0111": {"public.kb_profile_save(bigint, text, text, jsonb, text, integer, text)":
             ("0103", "d8440fa36266")},
    "0112": {"kaibot.notify_handle(bigint, timestamptz)": ("0074", "78551309a661"),
             "kaibot.notify_safety_text(text, jsonb, title text, body text)": ("0074", "e4232cdf9a6d"),
             "public.kb_health()": ("0088", "b9986dcd99a5")},
    "0113": {"kaibot.deadman_wants_stop(text)": ("0094", "675f1423546d")},
    "0115": {"kaibot.run_profile_own_rule()": ("0113", "1b135d3e44fa")},
    "0116": {"kaibot.run_profile_own_rule()": ("0115", "56682a317509")},
    "0119": {"kaibot.run_profile_check(text, jsonb, uuid)": ("0103", "7ad34631cb73")},
    "0120": {"kaibot.notify_tick(timestamptz)": ("0074", "2594c395a0e2"),
             "public.kb_helper_profile_trial_finish(bigint, text, jsonb, jsonb)": ("0107", "12b679185b06"),
             "public.kb_profile_trials(bigint)": ("0107", "c4a57ceea115")},
    "0121": {"public.kb_profile_save(bigint, text, text, jsonb, text, integer, text)":
             ("0111", "c5117e7e8354"),
             "public.kb_book_closed(bigint, int)": ("0067", "f57af4bd5367"),
             "public.kb_statement(bigint, date)": ("0078", "f2a86e0fa990"),
             "public.kb_results(bigint, date, date)": ("0070", "6ac819fffc0d"),
             "public.kb_results_orders(bigint)": ("0100", "727c25786219"),
             "public.kb_tape(bigint, int, timestamptz)": ("0056", "ff3aeaad2d5a"),
             "public.kb_multiday_plan(bigint)": ("0020", "f1ea87d19c11"),
             "kaibot.side_run_promotion_refused()": ("0111", "e2378274d96d"),
             "public.kb_notify_claim(integer)": ("0081", "7d251a2c4d83"),
             "public.kb_deadman_state()": ("0093", "04a72b683b75")},
    "0122": {"public.kb_book_closed(bigint, int)": ("0121", "1ad02dc81058"),
             "public.kb_results(bigint, date, date)": ("0121", "54bf138ea155")},
    "0123": {"kaibot.invite_admit()": ("0048", "32cb7e931ba6"),
             "kaibot.invite_redeem()": ("0048", "dbdb7203ca1c")},
    "0124": {"kaibot.notify_handle(bigint, timestamptz)": ("0112", "3454785a791f"),
             "kaibot.notify_order_text(kaibot.notify_order, text, title text, body text)": ("0074", "fc0f9cad6302"),
             "kaibot.notify_due(timestamptz)": ("0074", "081d68080064"),
             "public.kb_multiday_plan(bigint)": ("0121", "ce46546663b5")},
    "0125": {"public.kb_book_closed(bigint, int)": ("0122", "1fcb199870ee"),
             "public.kb_results(bigint, date, date)": ("0122", "26d87e57be77")},
    "0126": {"kaibot.notify_buying_stopped(timestamptz)": ("0124", "25ed03eef41d"),
             "kaibot.notify_safety_text(text, jsonb, title text, body text)": ("0112", "2a03e1f25e9f"),
             "kaibot.notify_due(timestamptz)": ("0124", "c7b283b59824"),
             "public.kb_multiday_plan(bigint)": ("0124", "ed8e2bc59e45")},
    "0127": {"kaibot.notify_due(timestamptz)": ("0126", "7be62f3c75ea"),
             "kaibot.notify_handle(bigint, timestamptz)": ("0124", "e2fa51d05bca"),
             "kaibot.plan_left_out(bigint, text, date)": ("0126", "9a0a942450b2"),
             "public.kb_multiday_plan(bigint)": ("0126", "139caed7cc01")},
    "0128": {"kaibot.notify_books_cause(jsonb)": ("0127", "3e77fe2c88e7"),
             "kaibot.notify_safety_text(text, jsonb, title text, body text)": ("0126", "55765da929bc"),
             "kaibot.notify_handle(bigint, timestamptz)": ("0127", "81d904619f13"),
             "public.kb_health()": ("0112", "008700d130e2")},
    "0129": {"public.kb_book(bigint, date)": ("0028", "b8569e39aab5")},
    "0130": {"kaibot.notify_due(timestamptz)": ("0127", "779fea44e709")},
    "0131": {"kaibot.notify_handle(bigint, timestamptz)": ("0128", "cf8f9a824774"),
             "kaibot.notify_held_words(text, text)": ("0124", "54e0f3322c1e")},
    "0132": {"public.kb_book(bigint, date)": ("0129", "ad24dc9f56d3"),
             "public.kb_book_closed(bigint, int)": ("0125", "338551eafc46"),
             "public.kb_results(bigint, date, date)": ("0125", "b9b01309a837"),
             "public.kb_results_orders(bigint)": ("0121", "dfdc91f2aeda"),
             "public.kb_statement(bigint, date)": ("0121", "dd3fd2b98712"),
             "public.kb_tape(bigint, int, timestamptz)": ("0121", "66d785516362")},
    "0133": {"kaibot.notify_due(timestamptz)": ("0130", "bfc0a285a11c"),
             "kaibot.notify_handle(bigint, timestamptz)": ("0131", "66def89e589b"),
             "kaibot.plan_left_out(bigint, text, date)": ("0127", "c5f9ef541f51"),
             "public.kb_book_closed(bigint, int)": ("0132", "afce22cc72fb"),
             "public.kb_multiday_plan(bigint)": ("0127", "ca625fa6d270"),
             "public.kb_results(bigint, date, date)": ("0132", "7ecbbd1d6e86"),
             "public.kb_results_orders(bigint)": ("0132", "4687d36f8d4f"),
             "public.kb_tape(bigint, int, timestamptz)": ("0132", "d594fe186b91")},
    "0134": {"kaibot.notify_run_state(bigint, run_id bigint, state text)": ("0124", "87647522eeb0")},
    "0135": {"kaibot.notify_order_text(kaibot.notify_order, text, title text, body text)": ("0124", "a3031bbe0ca2"),
             "public.kb_results(bigint, date, date)": ("0133", "58c4704da2a4")},
    "0136": {"kaibot.notify_order_text(kaibot.notify_order, text, title text, body text)": ("0135", "692378c94072"),
             "public.kb_book_closed(bigint, int)": ("0133", "f200ad7adfc9"),
             "public.kb_results(bigint, date, date)": ("0135", "7c6d1848444a")},
    "0137": {"kaibot.limit_words(jsonb, boolean)": ("0133", "8d41e7754fba"),
             "kaibot.plan_known(bigint, open text[], waits jsonb)": ("0133", "1f01ee7239a0"),
             "kaibot.plan_limits(bigint, jsonb, boolean)": ("0133", "5a801e132bb9")},
    "0138": {"kaibot.notify_handle(bigint, timestamptz)": ("0133", "ad095e88649d")},
    "0139": {"kaibot.notify_handle(bigint, timestamptz)": ("0138", "675de1481525"),
             "kaibot.notify_order_text(kaibot.notify_order, text, title text, body text)": ("0136", "95bb34f48717"),
             "kaibot.plan_known(bigint, open text[], waits jsonb)": ("0137", "15fcc8d7017f"),
             "kaibot.limit_words(jsonb, boolean)": ("0137", "434dd6e9158e"),
             "kaibot.notify_places(bigint, timestamptz)": ("0127", "58418ada42e1"),
             "kaibot.plan_limits(bigint, jsonb, boolean)": ("0137", "8555fc1a6bbf"),
             "public.kb_multiday_plan(bigint)": ("0133", "f0295c915c0d")},
    "0140": {"public.kb_book_closed(bigint, int)": ("0136", "3204d17a7427")},
    "0141": {"kaibot.notify_order_text(kaibot.notify_order, text, title text, body text)": ("0139", "7bc3b4c82690"),
             "public.kb_book(bigint, date)": ("0132", "01b215c9f71e")},
    "0142": {"kaibot.notify_tick(timestamptz)": ("0120", "6a9f0d8b5cea"),
             "kaibot.notify_due(timestamptz)": ("0133", "edbb99925911"),
             "kaibot.plan_known(bigint, open text[], waits jsonb)": ("0139", "4d0008c8371b"),
             "kaibot.plan_limits(bigint, jsonb, boolean)": ("0139", "35c223d96f32")},
    "0143": {"kaibot.plan_known(bigint, open text[], waits jsonb)": ("0142", "3ce4cb4ee576"),
             "kaibot.plan_left_out(bigint, text, date)": ("0133", "ae976d242fc4")},
}


def functions(sql: str) -> dict[str, str]:
    """name(argument types) -> the whole definition, without comments and with single spaces."""
    sql = re.sub(r"--[^\n]*", "", sql)
    out = {}
    for m in re.finditer(r"create (?:or replace )?function ([\w.]+)\s*\(", sql, re.I):
        i, depth = m.end(), 1
        while depth:
            depth += {"(": 1, ")": -1}.get(sql[i], 0)
            i += 1
        plain = re.sub(r"(?i)\s(?:default|=)\s[^,]*", "", sql[m.end():i - 1])
        args = [a.split() for a in re.split(r",(?![^()]*\))", plain) if a.strip()]
        tag = re.search(r"\bas\s+(\$\w*\$)", sql[i:], re.I)
        end = sql.index(tag[1], i + tag.end()) + len(tag[1])
        name = m[1].lower() if "." in m[1] else f"public.{m[1].lower()}"
        out[f"{name}({', '.join(' '.join(a[1:]).lower() for a in args)})"] = " ".join(sql[m.start():end].split())
    return out


def fingerprint(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def copies(files: dict[str, str]) -> dict[str, dict[str, tuple[str, str]]]:
    """What `COPIED` must say: for each file from FIRST on, the newest earlier version of each function it replaces."""
    newest: dict[str, tuple[str, str]] = {}
    out: dict[str, dict[str, tuple[str, str]]] = {}
    for nr, sql in sorted(files.items()):
        for f, body in functions(sql).items():
            if f in newest and nr >= FIRST:
                out.setdefault(nr, {})[f] = newest[f]
            newest[f] = (nr, fingerprint(body))
    return out


def test_every_replaced_function_was_copied_from_its_newest_version():
    want = copies({p.name[:4]: p.read_text() for p in MIG.glob("[0-9]*.sql")})
    assert want == COPIED, "a file replaces a function from another version than it says; see the top of this file"


def test_a_change_of_the_source_and_a_version_in_between_are_seen():
    def f(body, args="a bigint, b text default 'x'"):
        return f"create or replace function public.f({args}) returns int language sql as $$ {body} $$;\n"

    base = {"0050": f("select 1"), "0103": f("select 2")}
    said = copies(base)
    assert list(said["0103"]) == ["public.f(bigint, text)"] and said["0103"]["public.f(bigint, text)"][0] == "0050"
    assert copies({**base, "0050": f("select  1  -- a word\n")}) == said  # comments and spacing do not count
    assert copies({**base, "0050": f("select 3")}) != said  # the source changed after the copy
    assert copies({**base, "0060": f("select 1")}) != said  # a newer version was passed over
    assert copies({**base, "0103": f("select 9")}) == said  # what the file itself does with it is its own business
    assert "0103" not in copies({"0050": f("select 1"), "0103": f("select 2", "a bigint")})  # another overload
