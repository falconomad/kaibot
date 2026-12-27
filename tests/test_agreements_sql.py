"""Migration 0123: the agreements accepted at sign-up (owner, 23 Dec 2026; docs/legal/README.md).

The promise that matters most first: with no terms published, sign-up and every existing account work exactly as before.
Then: no account without the current texts, a record nobody can edit, changed terms asked for and never assumed, an
account a member can delete, and the time limits of the privacy notice.

The file and script checks run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest
from test_invites_sql import HELPERX, MEMBER, NEWBIE, OWNER, STRANGER, _member, _reset, j, needs_pg, psql, signup

ROOT = Path(__file__).resolve().parents[1]
M123 = ROOT / "migrations" / "0123_agreements.sql"
_spec = importlib.util.spec_from_file_location("agreement_publish", ROOT / "scripts" / "agreement_publish.py")
pub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pub)
DETAILS = {"operator": "Test Person, O'Street 1, 10115 Berlin", "contact": "test@example.com"}
CALLS = ("kb_my_agreement()", "kb_agreement_accept('x', true, 'web')", "kb_agreement_decline('x', 'web')",
         "kb_account_delete()")


def _sql() -> str:
    return "\n".join(ln for ln in M123.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def _wipe() -> None:
    psql("""set session_replication_role = replica;
      delete from kaibot.agreement_record; delete from kaibot.agreement_text;""", role=None)
    _reset()


def _cap(n: int) -> None:
    psql(f"create or replace function kaibot.invite_cap() returns int language sql immutable set search_path = '' "
         f"as $$ select {n} $$;", role=None)


@pytest.fixture
def db():
    """The accounts other test files leave (tests/test_invites_sql.SHARED) hold seats too: how many depends on the order
    of the files, so the cap of 5 (tested in test_invites_sql.py) is lifted here."""
    _wipe()
    _cap(20)
    yield
    _cap(5)
    _wipe()


def text(doc: str) -> str:
    return pub.fill((pub.LEGAL / f"{doc}.md").read_text(), DETAILS)


def publish(doc: str, version: str = "1.0", body: str | None = None, changes: list | None = None) -> str:
    out = psql(pub.statement(doc, version, body or text(doc), changes or []), role=None)
    return out.split("|")[2]


def publish_all() -> dict[str, str]:
    return {d: publish(d) for d in pub.DOCS}


def invite(email: str = "new@example.com") -> str:
    return j(f"select public.kb_invite_create('{email}');")["code"]


def join(uid: str, email: str, code: str, agreement: dict | None, name: str = "Nia") -> None:
    """/register's sign-up with the texts that were on screen."""
    sent = {} if agreement is None else {"agreement": agreement}
    meta = json.dumps({"name": name, "invite_code": code, **sent})
    meta = meta.replace("'", "''")
    psql(f"insert into auth.users (id, email, raw_user_meta_data) values ('{uid}', '{email}', '{meta}');", role=None,
         direct=False)


def confirm(uid: str) -> None:
    psql(f"update auth.users set email_confirmed_at = now() where id = '{uid}';", role=None, direct=False)


def records(uid: str) -> list[list[str]]:
    out = psql(f"""select t.doc, t.version, r.action, r.occasion, r.app, coalesce(r.adult::text, '-'),
        r.confirmed_at is not null, r.account_deleted_at is not null
      from kaibot.agreement_record r join kaibot.agreement_text t on t.id = r.text_id
      where r.user_id = '{uid}' order by r.id;""", role=None)
    return [ln.split("|") for ln in out.splitlines()]


def agreed_member() -> dict[str, str]:
    shas = publish_all()
    join(NEWBIE, "new@example.com", invite(), {**shas, "adult": True, "app": "web"})
    confirm(NEWBIE)
    return shas


# ---------------------------------------------------------------- the file, the texts, the script


def test_every_function_has_an_empty_search_path_and_anon_gets_only_the_texts():
    s = _sql()
    for body in re.split(r"create or replace function ", s)[1:]:
        assert "set search_path = ''" in body.split("as $$")[0], body[:60]
    assert s.count(" to anon") == 1
    assert ("grant execute on function public.kb_agreement_for_invite(text), public.kb_legal() to anon, authenticated;"
            in s)
    assert "create policy" not in s and not re.search(r"grant [a-z, ]+ on (table )?kaibot\.", s)
    assert not re.search(r"\bdrop\b|\btruncate table\b", s)


def test_the_migration_publishes_nothing():
    assert "agreement_publish(p_doc" in _sql() and not re.search(r"select .*agreement_publish\('", _sql())


def test_the_texts_never_say_what_german_law_voids():
    everything = " ".join((pub.LEGAL / f"{d}.md").read_text().lower() for d in pub.DOCS)
    for never in ("not liable for anything", "read and understood", "by continuing", "at your own risk",
                  "continued use"):
        assert never not in everything
    terms = (pub.LEGAL / "terms.md").read_text()
    assert "on purpose or through gross negligence" in terms and "life, body or health" in terms


def test_no_operator_details_in_the_repository():
    assert not re.search(r"[\w.+-]+@[\w-]+\.\w+", "".join((pub.LEGAL / f"{d}.md").read_text() for d in pub.DOCS))


def test_the_script_stops_at_a_missing_detail_and_a_bad_change():
    with pytest.raises(SystemExit, match="contact, operator"):
        pub.fill("We are {{operator}}. Write to {{contact}}.", {"operator": " "})
    assert pub.fill("We are {{operator}}.\n\n", {"operator": " Test "}) == "We are Test.\n"
    with pytest.raises(SystemExit, match="title, before, after"):
        pub.statement("terms", "1.1", "x", [{"title": "x"}])
    with pytest.raises(SystemExit, match="two numbers"):
        pub.statement("terms", "1", "x", [])


# ---------------------------------------------------------------- nothing published: as before


@needs_pg
def test_with_no_terms_published_signup_works_as_before(db):
    """The old page (no agreement sent), an invite made and an account admitted before: all as 0048 left them."""
    assert psql("select count(*) from kaibot.agreement_text;", role=None) == "0"
    _member()
    me = j("select public.kb_me();", uid=MEMBER)
    assert me["member"] is True and me["name"] == "Mia"
    assert records(MEMBER) == []
    assert j("select public.kb_my_agreement();", uid=MEMBER) == {
        "required": False, "ask": False, "agreed": None, "privacy": None, "docs": None}
    code = invite()
    assert j(f"select public.kb_agreement_for_invite('{code}');", uid="", role="anon") == {
        "required": False, "ok": True, "docs": None}
    # the new page before the texts exist: what it sends is dropped, not stored
    join(NEWBIE, "new@example.com", code, {"terms": "x", "adult": True})
    assert psql(f"select raw_user_meta_data from auth.users where id = '{NEWBIE}';", role=None) == '{"name": "Nia"}'
    assert psql("select kaibot.agreement_purge();", role=None) == "no terms published"


@needs_pg
def test_the_statements_and_the_notice_alone_switch_nothing_on(db):
    publish("statements")
    publish("privacy")
    _member()
    assert records(MEMBER) == []


@needs_pg
def test_an_account_and_an_invite_from_before_survive_the_first_publication(db):
    _member()
    code = invite()
    signup(STRANGER, "new@example.com", "Ola", code=code)  # admitted before, confirms after
    shas = publish_all()
    confirm(STRANGER)
    assert j("select public.kb_me();", uid=STRANGER)["member"] is True
    for uid in (MEMBER, STRANGER):  # they get in, and are asked
        mine = j("select public.kb_my_agreement();", uid=uid)
        assert mine["ask"] is True and mine["agreed"] is None and mine["docs"]["terms"]["sha256"] == shas["terms"]


# ---------------------------------------------------------------- publishing


@needs_pg
def test_publishing_order_fingerprint_and_placeholders(db):
    with pytest.raises(AssertionError, match="publish the privacy notice and the statements first"):
        publish("terms")
    with pytest.raises(AssertionError, match="agreement_text_body_check"):
        publish("privacy", body="We are {{operator}}.")
    shas = publish_all()
    assert shas["terms"] == hashlib.sha256(text("terms").encode()).hexdigest()
    with pytest.raises(AssertionError, match="duplicate key"):
        publish("terms")
    for uid in (OWNER, MEMBER):
        with pytest.raises(AssertionError, match="permission denied"):
            psql("select kaibot.agreement_publish('terms', '9.9', 'x');", uid=uid)


@needs_pg
def test_a_published_text_and_a_record_cannot_be_changed_even_by_the_databases_role(db):
    agreed_member()
    for sql in ("update kaibot.agreement_text set body = 'x'", "delete from kaibot.agreement_text",
                "truncate kaibot.agreement_text cascade"):
        with pytest.raises(AssertionError, match="never changed"):
            psql(sql + ";", role=None)
    for sql in ("update kaibot.agreement_record set at = now() - interval '1 day'",
                "update kaibot.agreement_record set email = 'x@example.com'",
                "update kaibot.agreement_record set confirmed_at = null", "delete from kaibot.agreement_record",
                "truncate kaibot.agreement_record"):
        with pytest.raises(AssertionError, match="never changed"):
            psql(sql + ";", role=None)
    for role in ("authenticated", "service_role"):
        with pytest.raises(AssertionError, match="permission denied"):
            psql("select * from kaibot.agreement_record;", uid=OWNER, role=role)


# ---------------------------------------------------------------- signing up


@needs_pg
def test_the_texts_are_for_the_holder_of_an_open_invite_only(db):
    publish_all()
    code = invite()
    got = j(f"select public.kb_agreement_for_invite('{code}');", uid="", role="anon")
    assert got["required"] is True and got["ok"] is True and got["docs"]["terms"]["body"] == text("terms")
    for bad in ("0000-0000-0000-0000", ""):
        assert j(f"select public.kb_agreement_for_invite('{bad}');", uid="", role="anon") == {
            "required": True, "ok": False, "docs": None}


@needs_pg
def test_no_account_without_the_current_texts_and_the_age_box(db):
    shas = publish_all()
    code = invite()
    whole = {**shas, "adult": True, "app": "web"}
    bad = [None, {}, {**whole, "adult": False}, {**whole, "adult": None},
           {k: v for k, v in whole.items() if k != "privacy"},
           {**whole, "terms": "0" * 64}, {**whole, "statements": shas["terms"]}]
    for a in bad:
        with pytest.raises(AssertionError, match="agreement is missing or out of date"):
            join(NEWBIE, "new@example.com", code, a)
    assert psql("select count(*) from kaibot.agreement_record;", role=None) == "0"
    with pytest.raises(AssertionError, match="invite only"):  # agreeing is not an invite
        join(NEWBIE, "new@example.com", "0000-0000-0000-0000", whole)
    join(NEWBIE, "new@example.com", code, whole)


@needs_pg
def test_the_record_of_a_signup(db):
    shas = publish_all()
    code = invite()
    join(NEWBIE, "new@example.com", code, {**shas, "adult": True, "app": "something else"})
    row = ["signup", "unknown"]
    assert records(NEWBIE) == [["terms", "1.0", "agreed", *row, "true", "f", "f"],
                               ["privacy", "1.0", "shown", *row, "-", "f", "f"],
                               ["statements", "1.0", "shown", *row, "-", "f", "f"]]
    assert psql(f"select raw_user_meta_data from auth.users where id = '{NEWBIE}';", role=None) == '{"name": "Nia"}'
    confirm(NEWBIE)
    assert all(r[6] == "t" for r in records(NEWBIE))
    mine = j("select public.kb_my_agreement();", uid=NEWBIE)
    assert mine["ask"] is False and mine["agreed"]["body"] == text("terms") and mine["agreed"]["at"]
    assert mine["privacy"]["body"] == text("privacy")


# ---------------------------------------------------------------- later


@needs_pg
def test_changed_terms_are_asked_for_and_never_assumed(db):
    old = agreed_member()
    change = [{"title": "13. Ending it", "before": "14 days", "after": "30 days"}]
    new = publish("terms", "1.1", text("terms").replace("14 days", "30 days"), change)
    mine = j("select public.kb_my_agreement();", uid=NEWBIE)
    assert mine["ask"] is True and mine["agreed"]["version"] == "1.0"
    assert mine["docs"]["terms"]["changes"] == [{**change[0], "version": "1.1"}]
    for call in (f"kb_agreement_accept('{old['terms']}', null, 'web')",
                 f"kb_agreement_decline('{old['terms']}', 'web')"):
        with pytest.raises(AssertionError, match="read them again"):
            psql(f"select public.{call};", uid=NEWBIE)
    # no: the old version stays, and the question is not put again
    mine = j(f"select public.kb_agreement_decline('{new}', 'ios');", uid=NEWBIE)
    assert mine["ask"] is False and mine["agreed"]["version"] == "1.0"
    # yes later, twice tapped: one record
    for _ in range(2):
        mine = j(f"select public.kb_agreement_accept('{new}', null, 'ios');", uid=NEWBIE)
    assert mine["ask"] is False and mine["agreed"]["version"] == "1.1"
    assert [r[:5] for r in records(NEWBIE)[3:]] == [["terms", "1.1", "declined", "change", "ios"],
                                                    ["terms", "1.1", "agreed", "change", "ios"],
                                                    ["privacy", "1.0", "shown", "change", "ios"]]
    # someone still on 1.0 sees both steps; a version that lists no change means: read all of it
    psql(f"insert into auth.users (id, email) values ('{STRANGER}', 's@example.com'); insert into kaibot.profile "
         f"(user_id, name) values ('{STRANGER}', 'Ola'); insert into kaibot.agreement_record (user_id, email, text_id, "
         f"action, occasion, app) select '{STRANGER}', 's@example.com', id, 'agreed', 'change', 'web' from "
         "kaibot.agreement_text where doc = 'terms' and version = '1.0';", role=None)
    publish("terms", "1.2", "## 1. New\n\nText.\n", [{"title": "All", "before": "a", "after": "b"}])
    seen = j("select public.kb_my_agreement();", uid=STRANGER)["docs"]["terms"]["changes"]
    assert [(c["title"], c["version"]) for c in seen] == [("13. Ending it", "1.1"), ("All", "1.2")]
    publish("terms", "1.3", "## 1. Newer\n\nText.\n")
    assert j("select public.kb_my_agreement();", uid=STRANGER)["docs"]["terms"]["changes"] == []
    # the next version asks again
    assert j("select public.kb_my_agreement();", uid=NEWBIE)["ask"] is True


@needs_pg
def test_a_member_from_before_must_say_they_are_adult_and_cannot_keep_what_never_was(db):
    _member()
    sha = publish_all()["terms"]
    with pytest.raises(AssertionError, match="aged 18"):
        psql(f"select public.kb_agreement_accept('{sha}', false, 'web');", uid=MEMBER)
    with pytest.raises(AssertionError, match="no earlier version"):
        psql(f"select public.kb_agreement_decline('{sha}', 'web');", uid=MEMBER)
    assert j(f"select public.kb_agreement_accept('{sha}', true, 'web');", uid=MEMBER)["ask"] is False


@needs_pg
def test_only_a_member_is_asked_answers_or_deletes(db):
    publish_all()
    psql(f"""insert into auth.users (id, email) values ('{HELPERX}', 'helper-x@example.com'),
        ('{STRANGER}', 's@example.com');
      insert into kaibot.helper (user_id, name) values ('{HELPERX}', 'test helper');
      insert into kaibot.profile (user_id, name) values ('{HELPERX}', 'helper'), ('{OWNER}', 'owner');""", role=None)
    for uid in (OWNER, HELPERX, STRANGER, ""):
        for call in CALLS:
            with pytest.raises(AssertionError, match="not authorised"):
                psql(f"select public.{call};", uid=uid)
    for call in CALLS:
        with pytest.raises(AssertionError, match="permission denied"):
            psql(f"select public.{call};", uid="", role="anon")


@needs_pg
def test_a_member_with_an_authenticator_app_needs_its_code_to_delete(db):
    agreed_member()
    psql(f"insert into auth.mfa_factors (user_id, status) values ('{NEWBIE}', 'verified');", role=None)
    try:
        with pytest.raises(AssertionError, match="not authorised"):
            psql("select public.kb_account_delete();", uid=NEWBIE)
    finally:
        psql(f"delete from auth.mfa_factors where user_id = '{NEWBIE}';", role=None)


@needs_pg
def test_deleting_an_account_keeps_only_the_record(db):
    _member()
    agreed_member()
    assert psql("select public.kb_account_delete();", uid=NEWBIE) == "t"
    left = psql(f"""select (select count(*) from auth.users where id = '{NEWBIE}'),
      (select count(*) from kaibot.profile where user_id = '{NEWBIE}'),
      (select count(*) from kaibot.invite where email = 'new@example.com');""", role=None)
    assert left == "0|0|0"
    assert len(records(NEWBIE)) == 3 and all(r[7] == "t" for r in records(NEWBIE))
    assert j("select public.kb_me();", uid=MEMBER)["member"] is True  # nobody else's


@needs_pg
def test_anyone_can_read_the_texts_once_terms_are_published_and_nothing_before(db):
    assert psql("select public.kb_legal() is null;", uid="", role="anon") == "t"
    publish("statements")
    publish("privacy")
    assert psql("select public.kb_legal() is null;", uid="", role="anon") == "t"  # not half of it
    publish("terms")
    got = j("select public.kb_legal();", uid="", role="anon")
    assert sorted(got) == ["privacy", "terms"]
    assert got["terms"]["body"].startswith("## 1. Who we are") and got["terms"]["body"] == text("terms")
    assert got["privacy"]["body"] == text("privacy")


@needs_pg
def test_the_time_limits_of_the_privacy_notice(db):
    shas = agreed_member()
    # deleted on 1 Jan 2027 00:30 in Germany (still 2026 in UTC): kept to the end of 2030
    assert psql("select kaibot.agreement_keep_until('2026-12-31 23:30+00') = '2030-12-31 23:00+00';", role=None) == "t"
    assert psql("select kaibot.agreement_keep_until('2026-12-31 22:30+00') = '2029-12-31 23:00+00';", role=None) == "t"
    old, fresh = invite("old@example.com"), invite("fresh@example.com")
    join(STRANGER, "old@example.com", old, {**shas, "adult": True, "app": "web"})
    psql("""update kaibot.invite set created_at = now() - interval '91 days', expires_at = now() - interval '84 days'
      where email = 'old@example.com';""", role=None)
    assert psql("select kaibot.agreement_purge();", role=None) == "unfinished accounts 1, invites 1, records 3"
    assert psql(f"select count(*) from auth.users where id in ('{STRANGER}', '{NEWBIE}');", role=None) == "1"
    assert psql(f"select count(*) from kaibot.invite where code = '{fresh}';", role=None) == "1"
    assert records(STRANGER) == []  # never confirmed: no agreement to prove, so nothing is kept
    assert len(records(NEWBIE)) == 3 and all(r[7] == "f" for r in records(NEWBIE))
    psql("select public.kb_account_delete();", uid=NEWBIE)
    assert psql("select kaibot.agreement_purge();", role=None).endswith("records 0")
    assert len(records(NEWBIE)) == 3  # a member's record outlives the account
    psql(f"""set session_replication_role = replica;
      update kaibot.agreement_record set account_deleted_at = now() - interval '5 years'
        where user_id = '{NEWBIE}';""",
         role=None)
    assert psql("select kaibot.agreement_purge();", role=None).endswith("records 3")
    assert records(NEWBIE) == []


@needs_pg
@pytest.mark.parametrize("how", ["select public.kb_account_delete();", "the Supabase page"])
def test_a_confirmation_that_was_not_noted_never_costs_a_member_their_record(db, how):
    agreed_member()
    psql(f"""set session_replication_role = replica;
      update kaibot.agreement_record set confirmed_at = null where user_id = '{NEWBIE}';""", role=None)
    with pytest.raises(AssertionError, match="never changed, and deleted only when its time is up"):
        psql(f"delete from kaibot.agreement_record where user_id = '{NEWBIE}';", role=None)
    if how.startswith("select"):
        psql(how, uid=NEWBIE)
    else:
        psql("select kaibot.agreement_purge();", role=None)  # the night before
        psql(f"delete from auth.users where id = '{NEWBIE}';", role=None)
    assert psql("select kaibot.agreement_purge();", role=None).endswith("records 0")
    assert len(records(NEWBIE)) == 3 and all(r[6] == "t" and r[7] == "t" for r in records(NEWBIE))
