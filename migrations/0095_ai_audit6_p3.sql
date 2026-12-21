-- 0095: audit 6 area A, the P3 checklist (#1587: A6-8, A6-9, A6-10, A6-11, A6-12) and A6-5's database half.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0026 (kb_llm_budget), 0074 and 0091
-- (notify_poke: this file keeps 0091's `where true`; it must run after 0091, or 0091 would put back a body without
-- the secret header) and 0085 (the drafter). Any time, also while the engine runs (the engine reads none of these;
-- its own budget state is computed in agents/gateway.Gateway.state).
--
-- What changes:
-- 1) A6-8: public.kb_llm_budget answers the state computed from the global caps only. Before, a refusal at a
--    caller's own tighter cap (the test writer's $0.25 a day, the review's) wrote budget_day.state, and the dashboard
--    showed "rules only" or "no entries" until midnight with the day's cap unused. 0026's body otherwise.
-- 2) A6-9 (Product's decision on #1587: the drafter keeps filling `holds`): kaibot.rule_draft_note says what the
--    drafter may suggest: "The drafter may suggest how many stocks the rule holds; it never sets price, size of a
--    position, stop or exit." Plans of drafts read before this file must be read again before they are frozen
--    (KB409, as for any change of the plan); frozen pre-registrations keep their stored text.
-- 3) A6-5 and A6-10: public.kb_rule_draft_settle books at least a floor: the input cost of the drafter's fixed
--    instructions plus the owner's text (2000 characters + the text, at 4 characters a token), whatever token
--    counts the caller reports; and a failed call that reports no tokens at all (a timeout, a dropped connection)
--    is booked at its reserved worst case, not $0. 0085's body otherwise; the log row keeps the reported counts.
-- 4) A6-11: public.kb_rule_draft_menu() (owner only): the signal menu and the owner's lists, exactly what
--    kb_rule_draft_reserve hands over, read before reserving, so the Edge Function reserves for the real prompt and
--    an owner with many lists is not refused (and charged a draft) for a prompt longer than a guess.
-- 5) A6-12: kaibot.notify_poke sends the header `x-kaibot-notify-secret` with the Vault secret
--    `kaibot_notify_send_secret` when that secret exists (else no header, as before). The Edge Function notify-send
--    refuses a call without it once its own secret NOTIFY_SEND_SECRET is set (docs/ops/notifications.md). 0091's
--    body otherwise.
-- No table, column, row, delete, drop or truncate. Rights: the new function is owner-only like 0085's; every other
-- function keeps its grants (`create or replace`). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select prosrc like '%stored%' from pg_proc where proname = 'kb_llm_budget';                              -- false
--   select prosrc like '%may suggest how many stocks%' from pg_proc where proname = 'rule_draft_note';        -- true
--   select prosrc like '%reserved_usd%' from pg_proc where proname = 'kb_rule_draft_settle';                  -- true
--   select has_function_privilege('anon', 'public.kb_rule_draft_menu()', 'execute');                          -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_draft_menu()', 'execute');                 -- true
--   select prosrc like '%x-kaibot-notify-secret%' and prosrc like '%where true%'
--     from pg_proc where proname = 'notify_poke';                                                             -- true

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 95 then
      raise exception '0095 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- ---------- 1) A6-8: the dashboard's budget state from the global caps only ----------
create or replace function public.kb_llm_budget() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  d date := (now() at time zone 'America/New_York')::date;
  m0 date := date_trunc('month', now() at time zone 'America/New_York')::date;
  before numeric;
  summ numeric;
  life numeric;
  monthly numeric;
  b jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select coalesce(sum(x.spent_usd), 0) into before from kaibot.budget_day x where x.day < m0;
  select coalesce(sum(coalesce(x.actual_usd, x.reserved_usd)), 0) into summ from kaibot.summary_call x;
  life := kaibot.ai_lifetime_spent(300);
  monthly := greatest(0, least(25.0, 150.0 - before - summ));
  b := kaibot.llm_budget_state(1.0, monthly, 20.0);
  -- A6-8: budget_day.state is written by any refused reservation, also one refused at a caller's own tighter cap;
  -- it is not read here any more
  return jsonb_build_object(
    'day', d,
    'day_usd', round((b->>'day')::numeric, 4),
    'month_usd', round((b->>'month')::numeric, 4),
    'lifetime_usd', round(life, 4),
    'lifetime_summaries_usd', round(summ, 4),
    'state', case when b->>'state' = 'no_entries' or life >= 150.0 then 'no_entries'
                  when b->>'state' = 'rules_only' then 'rules_only' else 'ok' end,
    'alert', (b->>'alert')::boolean,
    'caps', jsonb_build_object('daily_soft', 1.0, 'monthly_alert', 20.0, 'monthly_hard', 25.0, 'lifetime_hard', 150.0),
    'calls_today', (select count(*) from kaibot.llm_call c
      where c.ts >= d::timestamp at time zone 'America/New_York'),
    'open_reserved_usd', round((select coalesce(sum(c.reserved_usd), 0) from kaibot.llm_call c
      where c.settled_at is null and c.ts > now() - interval '5 minutes')::numeric, 4),
    'by_purpose', coalesce((select jsonb_object_agg(p.purpose, p.usd) from (
        select c.purpose, round(sum(coalesce(c.actual_usd, 0))::numeric, 4) as usd from kaibot.llm_call c
        where c.ts >= d::timestamp at time zone 'America/New_York' group by c.purpose) p), '{}'::jsonb)
  );
end $$;

-- ---------- 2) A6-9: the plan says what the drafter may suggest ----------
create or replace function kaibot.rule_draft_note(p_id bigint) returns text
language sql stable set search_path = '' as $$
  select case when p_id is null then '' else coalesce((
    select '## How it was written' || E'\n\n'
      || '- **Drafted with the rule drafter** (decision 25 section 2 point 7; log #' || d.id || ', '
      || to_char(d.asked_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') || ', model ' || d.model || '): '
      || 'an LLM turned the owner''s words into a draft of the rule card''s fields; the owner checked and saved it. '
      || 'The drafter fills only the card''s fields. The drafter may suggest how many stocks the rule holds; '
      || 'it never sets price, size of a position, stop or exit.' || E'\n'
      || '- **The owner''s words:** "' || replace(kaibot.rule_draft_line(d.text), '"', '''') || '"' || E'\n\n'
    from kaibot.rule_draft d where d.id = p_id), '') end
$$;
revoke all on function kaibot.rule_draft_note(bigint) from public, anon, authenticated;

-- ---------- 3) A6-5, A6-10: a floor on the settled cost ----------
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
  -- A6-10: never less than the input cost of the fixed instructions and the owner's text, whatever is reported
  cost := greatest(cost, round(ceil((2000 + length(r.text)) / 4.0) * pin / 1000000.0, 6));
  -- A6-5: a failed call that read no usage (timeout, dropped connection) may have been billed: its worst case
  if err is not null and p_input_tokens = 0 and p_output_tokens = 0 then
    cost := greatest(cost, r.reserved_usd);
  end if;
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

-- ---------- 4) A6-11: the menu and the lists before the reservation ----------
create or replace function public.kb_rule_draft_menu() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object('menu', kaibot.rule_menu(),
    'lists', coalesce((select jsonb_agg(jsonb_build_object('id', l.id, 'name', l.name, 'size', cardinality(l.symbols))
                                        order by lower(l.name))
                         from kaibot.ticker_list l where l.owner = me), '[]'::jsonb));
end $$;
revoke all on function public.kb_rule_draft_menu() from public, anon;
grant execute on function public.kb_rule_draft_menu() to authenticated;

-- ---------- 5) A6-12: the poke carries the sender's shared secret ----------
create or replace function kaibot.notify_poke(p_now timestamptz default null) returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  url text := (select c.sender_url from kaibot.notify_config c);
  secret text;
  hdr jsonb := '{"Content-Type": "application/json"}'::jsonb;
  rid bigint;
begin
  if url is null or url !~ '^https://[^[:space:]]+$' then
    return null;
  end if;
  begin  -- A6-12: Vault holds the secret; no Vault or no secret: the header is left out, as before
    select s.decrypted_secret into secret from vault.decrypted_secrets s where s.name = 'kaibot_notify_send_secret';
  exception when others then
    secret := null;
  end;
  if coalesce(secret, '') <> '' then
    hdr := hdr || jsonb_build_object('x-kaibot-notify-secret', secret);
  end if;
  rid := net.http_post(url := url, body := '{}'::jsonb, headers := hdr, timeout_milliseconds := 30000);
  update kaibot.notify_config set last_poke_at = coalesce(p_now, now()) where true;  -- pg-safeupdate (0081, 0091)
  return rid;
exception when others then
  return null;  -- a poke that cannot be queued is tried again at the next tick
end $$;

commit;
