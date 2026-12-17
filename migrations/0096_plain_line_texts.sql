-- 0096: a rule's name, its "Why should this work?" line and a list's name are one plain line (#1671, audit 7 X7-1).
-- After 0014 (kaibot.ticker_list) and 0073 (kaibot.user_rule). Independent of 0074-0095: it adds two triggers and
-- one helper and redefines no function, so it cannot put back an older body of kb_rule_save or kb_save_ticker_list.
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. 0073 pastes the why and the list name into the Markdown of the written test plan (rule_plan) and the rule's
-- name into its heading; the frozen pre-registration is that text. The engine's reader
-- (src/kaibot/evaluation/prereg.py, _PLACEHOLDER) refuses a frozen text that holds `<<` or `>>` as "unfinished",
-- so a why such as "Momentum >> value" froze, spent one of the month's 3 tests and came back "could not run". And a
-- why with line breaks could add a second, forged "## How it is judged" section to the frozen text.
--
-- What changes:
-- 1) kaibot.plain_line_problem(text): null for a plain line, else the reason in words. Refused: any control
--    character (line breaks and tabs included), `<<`, `>>`, a backtick, and a start that Markdown reads as a heading
--    or a list item (`#`, or `-`, `*`, `+` followed by a space).
-- 2) A BEFORE INSERT OR UPDATE trigger on kaibot.user_rule: a draft's new or changed name or why must be a plain
--    line (22023, "name: ..." / "why: ..."). Frozen rules and unchanged values are never touched, so a rule frozen
--    before this file stays as it is.
-- 3) The same on kaibot.ticker_list for a new or changed list name ("list name: ...").
-- The dashboard checks the same before it saves and before "Freeze and test" (apps/web/src/lib/plainLine.ts), so
-- the button explains it before a test is spent; the server is the authority.
--
-- Check after applying:
--   select kaibot.plain_line_problem('Steady leaders keep leading.');      -- null
--   select kaibot.plain_line_problem('Momentum >> value');                 -- the reason
--   select count(*) from pg_trigger where tgname in ('user_rule_plain_line', 'ticker_list_plain_line');   -- 2

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 96 then
      raise exception '0096 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function kaibot.plain_line_problem(t text) returns text
language sql immutable set search_path = '' as $$
  select case
    when t is null then null
    when t ~ '[[:cntrl:]]' then 'one line, without line breaks or tabs'
    when position('<<' in t) > 0 or position('>>' in t) > 0 then 'without << or >> (the test plan uses them for unfinished parts)'
    when position('`' in t) > 0 then 'without backticks'
    when btrim(t) ~ '^(#|[-*+][[:space:]])' then 'not starting with #, or with -, * or + and a space'
    else null end
$$;
revoke all on function kaibot.plain_line_problem(text) from public, anon, authenticated;

create or replace function kaibot.user_rule_plain_line() returns trigger
language plpgsql set search_path = '' as $$
declare p text;
begin
  if new.state <> 'draft' then return new; end if;
  if tg_op = 'INSERT' or new.name is distinct from old.name then
    p := kaibot.plain_line_problem(new.name);
    if p is not null then raise exception 'name: %', p using errcode = '22023'; end if;
  end if;
  if tg_op = 'INSERT' or new.why is distinct from old.why then
    p := kaibot.plain_line_problem(new.why);
    if p is not null then raise exception 'why: %', p using errcode = '22023'; end if;
  end if;
  return new;
end $$;
revoke all on function kaibot.user_rule_plain_line() from public, anon, authenticated;
drop trigger if exists user_rule_plain_line on kaibot.user_rule;
create trigger user_rule_plain_line before insert or update of name, why on kaibot.user_rule
  for each row execute function kaibot.user_rule_plain_line();

create or replace function kaibot.ticker_list_plain_line() returns trigger
language plpgsql set search_path = '' as $$
declare p text;
begin
  if tg_op = 'INSERT' or new.name is distinct from old.name then
    p := kaibot.plain_line_problem(new.name);
    if p is not null then raise exception 'list name: %', p using errcode = '22023'; end if;
  end if;
  return new;
end $$;
revoke all on function kaibot.ticker_list_plain_line() from public, anon, authenticated;
drop trigger if exists ticker_list_plain_line on kaibot.ticker_list;
create trigger ticker_list_plain_line before insert or update of name on kaibot.ticker_list
  for each row execute function kaibot.ticker_list_plain_line();
