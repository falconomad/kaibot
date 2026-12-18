-- 0085: the rule drafter's server half (R9 "Describe an idea"; decision 25 section 2 point 7; #1457, frontend #1498).
-- After 0008 (kaibot.llm_settle), 0023 and 0026 (kaibot.summary_call, kaibot.ai_lifetime_spent), 0061
-- (kaibot.is_owner) and 0073 (the rule builder's store). Independent of 0074-0084. Status (applied or pending):
-- docs/ops/migrations_pending.md.
--
-- Why. Decision 25 lets an LLM turn the owner's sentence into a DRAFT of the rule card's fields, or answer "that needs
-- something kaibo does not have". The card has no field for price, size, stop or exit, so the drafter cannot set one;
-- its answer is checked here against 0073's rules before anyone sees it, and its use is written into the rule's test
-- plan (and so into the frozen pre-registration). A draft creates no trial and spends no test.
--
-- Where the model is called. Postgres cannot call the model and wait for it (pg_net only queues a request after the
-- transaction). So, as the stock summaries do (apps/web/api/summary.ts with 0023/0026), the call runs outside the
-- database with the OWNER's own session and the publishable key (no service-role key), in the Edge Function
-- supabase/functions/rule-draft, between two owner-only functions of this file:
--   1. public.kb_rule_draft_reserve(p_text, p_model, p_prompt_chars, p_max_tokens)
--        owner-checked (42501); the text 1..500 characters (22023); only the cheap model (config/llm.yaml
--        models.triage, claude-haiku-5-5); the worst case is worked out HERE from the prompt's length and max_tokens
--        and reserved in the engine's own LLM ledger (kaibot.llm_call, purpose 'rule_draft'), so it counts in every
--        existing cap: the drafter's own (20 drafts and $0.05 a New York day, $0.50 a month), the day's $1 and the
--        month's $25 of 0025, and the one $150 lifetime cap of 0026 (engine LLM + summaries + open reservations).
--        A cap reached raises KB429 (hint: which one, and when it frees up). Under the same two locks
--        kaibot.llm_reserve_lifetime and kb_summary_reserve take (advisory 'kaibot.ai_lifetime', then today's
--        kaibot.budget_day row), so no two callers can both fit the last cent. A refusal here writes no state on
--        kaibot.budget_day (unlike kaibot.llm_reserve), so the drafter never switches the engine to rules-only.
--        Writes the log row (kaibot.rule_draft, state 'asked') and answers {draft_id, reserved_usd, max_tokens,
--        menu, lists}: the grammar's menu and the owner's own lists, for the prompt.
--   2. public.kb_rule_draft_settle(p_draft_id, p_answer, p_input_tokens, p_output_tokens, p_error)
--        settles the real cost (worked out HERE from the token counts at the model's price) through
--        kaibot.llm_settle, so it lands in kaibot.budget_day like every engine call; then checks the model's answer
--        with kaibot.rule_draft_check and answers exactly the shape the frontend reads (apps/web/src/lib/ruleDraft.ts):
--        {draft: <kb_rule_save's p_rule keys only> | null, suggested: [keys], refused: "That needs something kaibo
--        does not have: ..." | null, logged_id}.
--   The Edge Function answers the browser with that object, and with {code, message} on an error (42501, 22023,
--   KB429, ...), the codes lib/ruleDraft.draftError words. It is the HTTP form of the `kb_rule_draft(p_text)` call of
--   #1457: the same input, answer and error codes (Frontend points lib/rulesRpc.draftRule at it).
-- And, called by the browser directly:
--   3. public.kb_rule_draft_link(p_id, p_draft_id)
--        owner-checked; the rule and the drafter's log row are both the caller's; the rule is still a draft (55000
--        otherwise) and the log row holds an answered draft. Records the link (kaibot.user_rule.draft_log_id), so
--        the rule's written test plan gains a "How it was written" section naming the drafter, the log row, the
--        model and the owner's words; the freeze copies the plan into the pre-registration, so it is there too.
--        Answers kb_rule_result's shape (rule, plan_text, ...) plus the new plan_sha256 at the top level.
--
-- What the check does (kaibot.rule_draft_check; the frontend's ruleDraft.draftFrom is the second key, not the first):
--   - any key anywhere in the answer about size, stop, exit, price (0073's list of words): the whole answer is
--     refused, nothing is filled (state 'invalid'); so is any key that is not the answer's (draft, missing) or not
--     one of the card's seven (name, universe, signals, holds, cadence, filter, why);
--   - each field is checked as kb_rule_save checks it (a list only by the id of one of the OWNER's lists, signals from
--     kaibot.rule_signals(), top 5..30, keep_until_rank top..100, weekly with a day mon..fri or monthly, filter none
--     or index_trend, name 1..40 and why 1..280 characters, control and direction characters removed). A field that
--     does not fit is left out (the owner fills it), never "repaired";
--   - "missing" (the model's short phrase) becomes the one sentence "That needs something kaibo does not have: ...".
--
-- Tables and columns (RLS on, no privilege for anon or authenticated; only the functions read them):
--   kaibot.rule_draft            one row per drafter call: the owner's words, the model, its llm_call row, the
--                                reservation, the raw answer (at most 8 KB), what the owner was shown, what was left
--                                out and why, the tokens and the real cost. Never deleted; the request half never
--                                changes, and once answered nothing changes (trigger).
--   kaibot.user_rule.draft_log_id the drafter's log row a rule came from (null: written by hand). It cannot change once
--                                the rule is frozen, and only names an answered draft of the rule's own owner (trigger).
--   kaibot.rule_plan(r) is 0073's text with one section added for a drafted rule; for every other rule it is the same
--   text byte for byte, so no draft's plan_sha256 changes when this file is applied.
--
-- Additive: one table, one nullable column (add column if not exists), two new triggers (create or replace trigger),
-- new functions, kaibot.rule_plan re-created as above, revoke and grant. No delete, drop or truncate. No row is
-- written when it is applied. Any time, also while the engine
-- runs (the engine never calls these). Creates no trial, spends no test, changes no trading behaviour. Without the
-- Edge Function deployed and ANTHROPIC_API_KEY set as its secret, nothing calls 1 and 2, and the builder says the
-- drafter is not switched on.
--
-- Check after applying (read-only):
--   select to_regclass('kaibot.rule_draft') is not null;                                                       -- true
--   select count(*) from information_schema.columns where table_schema = 'kaibot' and table_name = 'user_rule'
--      and column_name = 'draft_log_id';                                                                        -- 1
--   select has_function_privilege('anon', 'public.kb_rule_draft_reserve(text, text, integer, integer)', 'execute'); -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_draft_link(bigint, bigint)', 'execute');         -- true
--   select has_table_privilege('authenticated', 'kaibot.rule_draft', 'select');                                    -- false
--   select count(*) from information_schema.columns where table_schema = 'kaibot' and table_name = 'rule_draft'
--      and column_name ~ '(size|stop|exit|price|qty|weight)';                                                    -- 0

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 85 then
      raise exception '0085 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- ---------- the drafter's log ----------
create table if not exists kaibot.rule_draft (
  id              bigint generated always as identity primary key,
  owner           uuid not null,
  asked_at        timestamptz not null default now(),
  text            text not null check (length(text) between 1 and 500),
  model           text not null,
  llm_call_id     bigint not null,  -- its kaibot.llm_call row (no foreign key: the ledger is the engine's)
  reserved_usd    numeric(10,5) not null check (reserved_usd > 0),
  state           text not null default 'asked' check (state in ('asked', 'answered', 'refused', 'invalid', 'failed')),
  answered_at     timestamptz,
  answer          jsonb,           -- the model's answer as received (left out when over 8 KB)
  draft           jsonb,           -- what the owner was shown: the card's keys only, each checked
  suggested       text[],
  refused         text,
  dropped         jsonb,           -- [{key, why}]: fields left out because they did not fit the card
  error           text,            -- why an answer was not used, or the call's error
  input_tokens    int check (input_tokens is null or input_tokens >= 0),
  output_tokens   int check (output_tokens is null or output_tokens >= 0),
  actual_usd      numeric(10,6) check (actual_usd is null or actual_usd >= 0),
  check ((state = 'asked') = (answered_at is null)),
  check (state <> 'answered' or draft is not null),
  check (state <> 'refused' or refused is not null)
);
create index if not exists rule_draft_owner_day on kaibot.rule_draft (owner, asked_at);
alter table kaibot.rule_draft enable row level security;
revoke all on kaibot.rule_draft from public, anon, authenticated;

-- The request half never changes; an answered row never changes; nothing is deleted (it is the audit trail).
create or replace function kaibot.rule_draft_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'DELETE' then
    raise exception 'a drafter log row is never deleted' using errcode = '55000'; end if;
  if (new.owner, new.asked_at, new.text, new.model, new.llm_call_id, new.reserved_usd)
     is distinct from (old.owner, old.asked_at, old.text, old.model, old.llm_call_id, old.reserved_usd) then
    raise exception 'a drafter request cannot be changed' using errcode = '55000'; end if;
  if old.state <> 'asked' and row(new.*) is distinct from row(old.*) then
    raise exception 'an answered draft cannot be changed' using errcode = '55000'; end if;
  return new;
end $$;
revoke all on function kaibot.rule_draft_guard() from public, anon, authenticated;
create or replace trigger rule_draft_guard before update or delete on kaibot.rule_draft
  for each row execute function kaibot.rule_draft_guard();

-- ---------- the link from a rule to the draft it came from ----------
alter table kaibot.user_rule add column if not exists draft_log_id bigint references kaibot.rule_draft (id);

-- Only an answered draft of the rule's own owner, and never changed once the rule is frozen (0073's guard lists its
-- columns by name, so the new column is guarded here).
create or replace function kaibot.user_rule_draft_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'UPDATE' and old.frozen_at is not null and new.draft_log_id is distinct from old.draft_log_id then
    raise exception 'a frozen rule cannot be edited; save it as a new rule' using errcode = '55000'; end if;
  if new.draft_log_id is not null and (tg_op = 'INSERT' or new.draft_log_id is distinct from old.draft_log_id)
     and not exists (select 1 from kaibot.rule_draft d
                      where d.id = new.draft_log_id and d.owner = new.owner and d.state = 'answered') then
    raise exception 'draft_log_id: not an answered draft of this owner' using errcode = '22023'; end if;
  return new;
end $$;
revoke all on function kaibot.user_rule_draft_guard() from public, anon, authenticated;
create or replace trigger user_rule_draft_guard before insert or update on kaibot.user_rule
  for each row execute function kaibot.user_rule_draft_guard();

-- ---------- helpers ----------
-- The models the drafter may use and their prices (USD per million tokens; config/llm.yaml prices, models.triage).
create or replace function kaibot.rule_draft_price(p_model text, out input numeric, out output numeric)
language sql immutable set search_path = '' as $$
  select x.i, x.o from (values ('claude-haiku-5-5', 0.10::numeric, 0.50::numeric)) x(m, i, o) where x.m = p_model
$$;
revoke all on function kaibot.rule_draft_price(text) from public, anon, authenticated;

-- Untrusted text -> one printable line: control, format and direction characters become spaces, runs of space one.
create or replace function kaibot.rule_draft_line(p text) returns text
language sql immutable set search_path = '' as $$
  select btrim(regexp_replace(regexp_replace(coalesce(p, ''),
    '[[:cntrl:]­؜᠎​-‏ -‮⁠-⁯﻿]', ' ', 'g'), '\s+', ' ', 'g'))
$$;
revoke all on function kaibot.rule_draft_line(text) from public, anon, authenticated;

-- The model's answer -> {status: answered | refused | invalid, draft, suggested, refused, dropped, reason}.
-- The answer's shape (the Edge Function's forced tool): {"draft": {<card keys>} | null, "missing": "<phrase>" | null}.
create or replace function kaibot.rule_draft_check(p_owner uuid, p_answer jsonb) returns jsonb
language plpgsql stable set search_path = '' as $$
declare
  card constant text[] := array['name', 'universe', 'signals', 'holds', 'cadence', 'filter', 'why'];
  allowed_sigs text[] := (select array_agg(s->>'key') from jsonb_array_elements(kaibot.rule_signals()) s);
  d jsonb; v jsonb; k text; s text; miss text; sigs text[];
  out jsonb := '{}'; sugg text[] := '{}'; dropped jsonb := '[]';
begin
  if p_answer is null or jsonb_typeof(p_answer) <> 'object' then
    return jsonb_build_object('status', 'invalid', 'reason', 'the answer is not an object'); end if;
  if length(p_answer::text) > 8192 then
    return jsonb_build_object('status', 'invalid', 'reason', 'the answer is too large'); end if;
  -- kaibo sets size, stops, exits and prices: an answer that names one anywhere is not used at all
  select min(x) into k from kaibot.rule_json_keys(p_answer) x
   where x ~* '(size|stop|exit|price|qty|quantity|shares|weight|amount|dollar|notional|leverage|limit_px|take_profit|trail|target)';
  if k is not null then
    return jsonb_build_object('status', 'invalid',
      'reason', k || ': kaibo sets size, stops, exits and prices; a rule has no field for them'); end if;
  select min(x) into k from jsonb_object_keys(p_answer) x where x not in ('draft', 'missing');
  if k is not null then
    return jsonb_build_object('status', 'invalid', 'reason', k || ': not a key of the drafter''s answer'); end if;

  -- the one-sentence answer
  if jsonb_typeof(p_answer->'missing') = 'string' and kaibot.rule_draft_line(p_answer->>'missing') <> '' then
    miss := left(kaibot.rule_draft_line(p_answer->>'missing'), 200);
    miss := regexp_replace(miss, '^that needs something (kaibo|kaibot) does not have\s*:?\s*', '', 'i');
    miss := btrim(regexp_replace(miss, '[\s.!?]+$', ''));
    if miss = '' then miss := 'a field the rule card does not have'; end if;
    return jsonb_build_object('status', 'refused', 'suggested', '[]'::jsonb,
      'refused', 'That needs something kaibo does not have: ' || miss || '.');
  end if;
  if p_answer ? 'missing' and jsonb_typeof(p_answer->'missing') not in ('null', 'string') then
    return jsonb_build_object('status', 'invalid', 'reason', 'missing: one line of text or null'); end if;

  d := p_answer->'draft';
  if d is null or jsonb_typeof(d) = 'null' then
    return jsonb_build_object('status', 'invalid', 'reason', 'neither a draft nor what is missing'); end if;
  if jsonb_typeof(d) <> 'object' then
    return jsonb_build_object('status', 'invalid', 'reason', 'draft: not an object'); end if;
  select min(x) into k from jsonb_object_keys(d) x where not x = any(card);
  if k is not null then
    return jsonb_build_object('status', 'invalid',
      'reason', k || ': not a field of a rule (the fields are name, universe, signals, holds, cadence, filter, why)');
  end if;

  foreach k in array card loop
    v := d->k;
    continue when v is null or jsonb_typeof(v) = 'null';
    s := null;
    case k
    when 'name' then
      if jsonb_typeof(v) = 'string' then s := kaibot.rule_draft_line(v #>> '{}'); end if;
      if s is not null and length(s) between 1 and 40 then out := out || jsonb_build_object(k, s);
      else s := 'name: 1 to 40 characters'; end if;
    when 'why' then
      if jsonb_typeof(v) = 'string' then s := kaibot.rule_draft_line(v #>> '{}'); end if;
      if s is not null and length(s) between 1 and 280 then out := out || jsonb_build_object(k, s);
      else s := 'why: 1 to 280 characters'; end if;
    when 'universe' then
      if jsonb_typeof(v) = 'object' and not exists (select 1 from jsonb_object_keys(v) x where x not in ('kind', 'list_id'))
         and v->>'kind' = 'sp500' and coalesce(jsonb_typeof(v->'list_id'), 'null') = 'null' then
        out := out || jsonb_build_object(k, jsonb_build_object('kind', 'sp500'));
      elsif jsonb_typeof(v) = 'object' and not exists (select 1 from jsonb_object_keys(v) x where x not in ('kind', 'list_id'))
         and v->>'kind' = 'list' and jsonb_typeof(v->'list_id') = 'number' and (v->>'list_id') ~ '^[0-9]{1,18}$'
         and exists (select 1 from kaibot.ticker_list l where l.id = (v->>'list_id')::bigint and l.owner = p_owner) then
        out := out || jsonb_build_object(k, jsonb_build_object('kind', 'list', 'list_id', (v->>'list_id')::bigint));
      else s := 'universe: the S&P 500, or one of your own lists by its id'; end if;
    when 'signals' then
      if jsonb_typeof(v) = 'array' and jsonb_array_length(v) between 1 and 2
         and not exists (select 1 from jsonb_array_elements(v) e where jsonb_typeof(e) <> 'string') then
        select array_agg(e order by i) into sigs from jsonb_array_elements_text(v) with ordinality x(e, i);
      else sigs := null; end if;
      if sigs is not null and sigs <@ allowed_sigs and not (cardinality(sigs) = 2 and sigs[1] = sigs[2]) then
        out := out || jsonb_build_object(k, to_jsonb(sigs));
      else s := 'signals: one or two different signals from the menu'; end if;
    when 'holds' then
      if jsonb_typeof(v) = 'object'
         and not exists (select 1 from jsonb_object_keys(v) x where x not in ('top', 'keep_until_rank'))
         and jsonb_typeof(v->'top') = 'number' and jsonb_typeof(v->'keep_until_rank') = 'number'
         and (v->>'top') ~ '^[0-9]{1,3}$' and (v->>'keep_until_rank') ~ '^[0-9]{1,3}$'
         and (v->>'top')::int between 5 and 30
         and (v->>'keep_until_rank')::int between (v->>'top')::int and 100 then
        out := out || jsonb_build_object(k, jsonb_build_object('top', (v->>'top')::int,
                                                               'keep_until_rank', (v->>'keep_until_rank')::int));
      else s := 'holds: top 5 to 30 and keep_until_rank from top to 100, whole numbers'; end if;
    when 'cadence' then
      if jsonb_typeof(v) = 'object' and not exists (select 1 from jsonb_object_keys(v) x where x not in ('every', 'day'))
         and v->>'every' = 'week' and jsonb_typeof(v->'day') = 'string' and v->>'day' in ('mon', 'tue', 'wed', 'thu', 'fri') then
        out := out || jsonb_build_object(k, jsonb_build_object('every', 'week', 'day', v->>'day'));
      elsif jsonb_typeof(v) = 'object' and not exists (select 1 from jsonb_object_keys(v) x where x not in ('every', 'day'))
         and v->>'every' = 'month' and coalesce(jsonb_typeof(v->'day'), 'null') = 'null' then
        out := out || jsonb_build_object(k, jsonb_build_object('every', 'month'));
      else s := 'cadence: weekly on a day mon to fri, or monthly'; end if;
    when 'filter' then
      if jsonb_typeof(v) = 'string' and v #>> '{}' in ('none', 'index_trend') then
        out := out || jsonb_build_object(k, v);
      else s := 'filter: none or index_trend'; end if;
    end case;
    if s is not null and not out ? k then
      dropped := dropped || jsonb_build_object('key', k, 'why', s);
    elsif out ? k then
      sugg := sugg || k;
    end if;
  end loop;

  if out = '{}'::jsonb then
    return jsonb_build_object('status', 'invalid', 'reason', 'no field fitted the rule card', 'dropped', dropped);
  end if;
  return jsonb_build_object('status', 'answered', 'draft', out, 'suggested', to_jsonb(sugg), 'dropped', dropped);
end $$;
revoke all on function kaibot.rule_draft_check(uuid, jsonb) from public, anon, authenticated;

-- The test plan's section for a drafted rule ('' for a rule written by hand, so its plan text is unchanged).
create or replace function kaibot.rule_draft_note(p_id bigint) returns text
language sql stable set search_path = '' as $$
  select case when p_id is null then '' else coalesce((
    select '## How it was written' || E'\n\n'
      || '- **Drafted with the rule drafter** (decision 25 section 2 point 7; log #' || d.id || ', '
      || to_char(d.asked_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') || ', model ' || d.model || '): '
      || 'an LLM turned the owner''s words into a draft of the rule card''s fields; the owner checked and saved it. '
      || 'The drafter fills only the card''s fields; it cannot set price, size, stop or exit.' || E'\n'
      || '- **The owner''s words:** "' || replace(kaibot.rule_draft_line(d.text), '"', '''') || '"' || E'\n\n'
    from kaibot.rule_draft d where d.id = p_id), '') end
$$;
revoke all on function kaibot.rule_draft_note(bigint) from public, anon, authenticated;

-- 0073's test plan with the drafter's section after the hypothesis; nothing else changed.
create or replace function kaibot.rule_plan(r kaibot.user_rule) returns text
language plpgsql stable set search_path = '' as $$
declare
  syms text[] := r.universe_symbols;
  lines text := '';
  l jsonb;
begin
  if r.universe_kind = 'list' and syms is null then
    select l2.symbols into syms from kaibot.ticker_list l2 where l2.id = r.universe_list_id and l2.owner = r.owner;
  end if;
  for l in select * from jsonb_array_elements(kaibot.rule_readback(r)) loop
    lines := lines || '- **' || (l->>'label') || ':** ' || (l->>'text') || E'\n';
  end loop;
  return '## The rule' || E'\n\n' || lines
    || '- **Fields:** universe=' || r.universe_kind
       || case when r.universe_kind = 'list' then ' [' || coalesce(array_to_string(syms, ' '), '') || ']' else '' end
       || '; signals=' || array_to_string(r.signals, ',') || '; holds=top ' || r.hold_top
       || ', keep until rank ' || r.keep_rank || '; cadence=' || r.cadence || coalesce(' ' || r.cadence_day, '')
       || '; filter=' || r.market_filter || E'\n\n'
    || '## Hypothesis' || E'\n\n' || coalesce(r.why, '(not written yet)') || E'\n\n'
    || kaibot.rule_draft_note(r.draft_log_id)
    || '## What is fixed by kaibo, not by the rule' || E'\n\n'
    || 'Size, caps, the stop line, exits, the order type and time come from the level and risk/gate.py. '
    || 'No LLM sets price, size, stop or exit.' || E'\n\n'
    || '## How it is judged' || E'\n\n'
    || '- **Primary metric:** the gate''s: after costs and at doubled costs, against SPY at the rule''s own exposure, '
    || 'with the chance interval and the power line (decisions 16, 18, 21).' || E'\n'
    || '- **Primary hypothesis:** false (a user rule is exploratory; it is deflated by every idea tried, '
    || 'decision 23).' || E'\n'
    || '- **Neighbours:** none declared; one frozen rule is one test.' || E'\n'
    || '- **Data:** the design window only. The hold-out is never shown; one final check on it, once, on request.'
    || E'\n'
    || '- **design_saw_holdout:** unknown (the builder never shows the hold-out, but the user may have seen prices '
    || 'elsewhere), so a final check on the hold-out is a consistency check, not an out-of-sample test.' || E'\n'
    || '- **Paper only.** It may run on a paper pot as a labelled experiment only after it passes its own test.'
    || E'\n';
end $$;
revoke all on function kaibot.rule_plan(kaibot.user_rule) from public, anon, authenticated;

-- ---------- the owner's functions ----------
create or replace function public.kb_rule_draft_reserve(p_text text, p_model text, p_prompt_chars integer,
    p_max_tokens integer) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  t text := btrim(coalesce(p_text, ''));
  d date := (now() at time zone 'America/New_York')::date;
  m0 date := date_trunc('month', now() at time zone 'America/New_York')::date;
  day0 timestamptz := (now() at time zone 'America/New_York')::date::timestamp at time zone 'America/New_York';
  mon0 timestamptz := date_trunc('month', now() at time zone 'America/New_York') at time zone 'America/New_York';
  ttl constant interval := interval '300 seconds';     -- config/llm.yaml reservation_ttl_s
  pin numeric; pout numeric; res numeric;
  n_today int; own_day numeric; own_month numeric;
  day_spent numeric; month_spent numeric; open_res numeric; before numeric; summ numeric; monthly numeric;
  call_id bigint; new_id bigint;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if length(t) not between 1 and 500 then
    raise exception 'describe the idea in 1 to 500 characters' using errcode = '22023'; end if;
  select x.input, x.output into pin, pout from kaibot.rule_draft_price(p_model) x;
  if pin is null then
    raise exception 'model: the drafter uses claude-haiku-5-5 (config/llm.yaml models.triage)' using errcode = '22023';
  end if;
  if p_prompt_chars is null or p_prompt_chars not between 0 and 20000 then
    raise exception 'prompt_chars: 0 to 20000' using errcode = '22023'; end if;
  if p_max_tokens is null or p_max_tokens not between 100 and 800 then
    raise exception 'max_tokens: 100 to 800' using errcode = '22023'; end if;
  -- the worst case, as agents/gateway.Gateway works it out: input over-estimated at 3 characters a token, every
  -- output token used, plus 10%
  res := round(((ceil((p_prompt_chars + length(t)) / 3.0) * pin + p_max_tokens * pout) / 1000000.0) * 1.1 + 0.00001, 5);

  -- the locks every AI reservation takes, in the same order (0026): no two callers can both fit the last cent
  perform pg_advisory_xact_lock(hashtext('kaibot.ai_lifetime'));
  insert into kaibot.budget_day (day) values (d) on conflict (day) do nothing;
  perform 1 from kaibot.budget_day where day = d for update;

  -- the drafter's own allowance, inside the shared caps
  select count(*) into n_today from kaibot.rule_draft r where r.owner = me and r.asked_at >= day0;
  if n_today >= 20 then
    raise exception 'the drafter''s 20 drafts for today are used' using errcode = 'KB429',
      hint = 'again tomorrow (New York time)'; end if;
  select coalesce(sum(case when c.settled_at is not null then coalesce(c.actual_usd, 0)
                           when c.ts > now() - ttl then c.reserved_usd else 0 end) filter (where c.ts >= day0), 0),
         coalesce(sum(case when c.settled_at is not null then coalesce(c.actual_usd, 0)
                           when c.ts > now() - ttl then c.reserved_usd else 0 end), 0)
    into own_day, own_month
    from kaibot.llm_call c where c.purpose = 'rule_draft' and c.ts >= least(day0, mon0);
  if own_day + res > 0.05 then
    raise exception 'the drafter''s allowance for today ($0.05) is used' using errcode = 'KB429',
      hint = 'again tomorrow (New York time)'; end if;
  if own_month + res > 0.50 then
    raise exception 'the drafter''s allowance for this month ($0.50) is used' using errcode = 'KB429',
      hint = 'again on ' || (m0 + interval '1 month')::date; end if;

  -- the shared caps: the sums kaibot.llm_reserve (0008) and kaibot.llm_reserve_lifetime (0026) check, and the
  -- monthly cap agents/gateway.Gateway hands them (0025: min($25, $150 - the spend before this month - summaries)).
  -- No state is written on kaibot.budget_day: a refused draft never moves the engine to rules-only.
  select coalesce(spent_usd, 0) into day_spent from kaibot.budget_day where day = d;
  select coalesce(sum(spent_usd), 0) into month_spent from kaibot.budget_day where day >= m0;
  select coalesce(sum(spent_usd), 0) into before from kaibot.budget_day where day < m0;
  select coalesce(sum(coalesce(actual_usd, reserved_usd)), 0) into summ from kaibot.summary_call;
  select coalesce(sum(reserved_usd), 0) into open_res from kaibot.llm_call
   where settled_at is null and ts > now() - ttl;
  monthly := greatest(0, least(25.0, 150.0 - before - summ));
  if day_spent + open_res + res > 1.0 then
    raise exception 'the day''s AI allowance ($1) is used' using errcode = 'KB429',
      hint = 'again tomorrow (New York time)'; end if;
  if month_spent + open_res + res > monthly then
    raise exception 'this month''s AI allowance is used' using errcode = 'KB429',
      hint = 'again on ' || (m0 + interval '1 month')::date; end if;
  if kaibot.ai_lifetime_spent(300) + res > 150.0 then
    raise exception 'the $150 AI allowance is used' using errcode = 'KB429',
      hint = 'it does not reset; the owner decides on more credit'; end if;

  insert into kaibot.llm_call (model, purpose, reserved_usd) values (p_model, 'rule_draft', res)
    returning id into call_id;
  insert into kaibot.rule_draft (owner, text, model, llm_call_id, reserved_usd)
    values (me, t, p_model, call_id, res) returning id into new_id;
  return jsonb_build_object('draft_id', new_id, 'reserved_usd', res, 'max_tokens', p_max_tokens,
    'menu', kaibot.rule_menu(),
    'lists', coalesce((select jsonb_agg(jsonb_build_object('id', l.id, 'name', l.name, 'size', cardinality(l.symbols))
                                        order by lower(l.name))
                         from kaibot.ticker_list l where l.owner = me), '[]'::jsonb));
end $$;

create or replace function public.kb_rule_draft_settle(p_draft_id bigint, p_answer jsonb, p_input_tokens integer,
    p_output_tokens integer, p_error text default null) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  r kaibot.rule_draft; pin numeric; pout numeric; cost numeric; chk jsonb; st text;
  err text := nullif(left(kaibot.rule_draft_line(p_error), 200), '');
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.rule_draft where id = p_draft_id and owner = me for update;
  if r.id is null then raise exception 'no such draft' using errcode = 'P0002'; end if;
  if r.state <> 'asked' then raise exception 'this draft was already answered' using errcode = '55000'; end if;
  if p_input_tokens is null or p_output_tokens is null or p_input_tokens not between 0 and 1000000
     or p_output_tokens not between 0 and 1000000 then
    raise exception 'tokens: the call''s input and output token counts' using errcode = '22023'; end if;
  select x.input, x.output into pin, pout from kaibot.rule_draft_price(r.model) x;
  cost := round((p_input_tokens * pin + p_output_tokens * pout) / 1000000.0, 6);
  perform kaibot.llm_settle(r.llm_call_id, cost, p_input_tokens, p_output_tokens, 0, 0, err);

  if err is not null then
    update kaibot.rule_draft set state = 'failed', answered_at = now(), error = err, input_tokens = p_input_tokens,
      output_tokens = p_output_tokens, actual_usd = cost where id = r.id;
    return jsonb_build_object('draft', null, 'suggested', '[]'::jsonb, 'refused', null, 'logged_id', r.id,
                              'failed', true);
  end if;
  chk := kaibot.rule_draft_check(me, p_answer);
  st := chk->>'status';
  update kaibot.rule_draft set state = st, answered_at = now(),
    answer = case when p_answer is not null and length(p_answer::text) <= 8192 then p_answer end,
    draft = case when st = 'answered' then chk->'draft' end,
    suggested = case when st = 'answered' then array(select jsonb_array_elements_text(chk->'suggested')) end,
    refused = chk->>'refused', dropped = chk->'dropped', error = chk->>'reason',
    input_tokens = p_input_tokens, output_tokens = p_output_tokens, actual_usd = cost
  where id = r.id;
  return jsonb_build_object(
    'draft', case when st = 'answered' then chk->'draft' end,
    'suggested', case when st = 'answered' then chk->'suggested' else '[]'::jsonb end,
    'refused', chk->'refused',
    'logged_id', r.id);
end $$;

create or replace function public.kb_rule_draft_link(p_id bigint, p_draft_id bigint) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid()); r kaibot.user_rule; d kaibot.rule_draft; res jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.user_rule where id = p_id and owner = me for update;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  select * into d from kaibot.rule_draft where id = p_draft_id and owner = me;
  if d.id is null then raise exception 'no such draft' using errcode = 'P0002'; end if;
  if r.state <> 'draft' then
    raise exception 'this rule is % and its test plan is fixed; the drafter can be linked only to a draft', r.state
      using errcode = '55000'; end if;
  if d.state <> 'answered' then
    raise exception 'only a draft the drafter filled in can be linked (this one was %)', d.state using errcode = '55000';
  end if;
  if r.draft_log_id is distinct from d.id then
    update kaibot.user_rule set draft_log_id = d.id, updated_at = now() where id = r.id;
  end if;
  res := public.kb_rule_result(r.id);
  return res || jsonb_build_object('plan_sha256', res #> '{rule,plan_sha256}', 'draft_log_id', d.id);
end $$;

revoke all on function public.kb_rule_draft_reserve(text, text, integer, integer),
  public.kb_rule_draft_settle(bigint, jsonb, integer, integer, text), public.kb_rule_draft_link(bigint, bigint)
  from public, anon;
grant execute on function public.kb_rule_draft_reserve(text, text, integer, integer),
  public.kb_rule_draft_settle(bigint, jsonb, integer, integer, text), public.kb_rule_draft_link(bigint, bigint)
  to authenticated;
