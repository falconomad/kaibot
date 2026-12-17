-- 0089: rule builder fixes from audit 6 (S6-36, S6-37; #1597). Additive: two functions of 0073 re-created with the
-- same signatures, grants unchanged (create or replace keeps them; restated below). No table, row or policy changes.
--
-- S6-36: kb_rule_save refused every new rule once a user had 50 rows in kaibot.user_rule, retired ones included. A
--        frozen rule can never be deleted and "editing" a tested rule makes a new row, so the count only grew. It now
--        counts the rules that are not retired, and the message says what it counts.
-- S6-37: kb_rule_freeze read the user's list three times (rule_plan, rule_blockers, universe_symbols), each at its own
--        moment under read committed. It now reads the list once, first, `for share`, so a concurrent change to the
--        list waits for the freeze and every read sees the same list.
--
-- Pending: not applied to production by the team (docs/ops/migrations_pending.md).

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 89 then
      raise exception '0089 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_rule_save(p_rule jsonb, p_id bigint default null) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  old kaibot.user_rule; r kaibot.user_rule;
  k text; v jsonb; nm text; u jsonb; h jsonb; c jsonb; sigs text[]; lst kaibot.ticker_list;
  allowed_sigs text[] := (select array_agg(s->>'key') from jsonb_array_elements(kaibot.rule_signals()) s);
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_rule is null or jsonb_typeof(p_rule) <> 'object' then
    raise exception 'rule: send an object with name, universe, signals, holds, cadence, filter and why'
      using errcode = '22023'; end if;
  if length(p_rule::text) > 4096 then raise exception 'rule: too large' using errcode = '22023'; end if;
  -- kaibo sets size, stops, exits and prices: a rule has no field for them, anywhere
  select min(x) into k from kaibot.rule_json_keys(p_rule) x
   where x ~* '(size|stop|exit|price|qty|quantity|shares|weight|amount|dollar|notional|leverage|limit_px|take_profit|trail|target)';
  if k is not null then
    raise exception '%: kaibo sets size, stops, exits and prices; a rule has no field for them', k
      using errcode = '22023'; end if;
  for k in select jsonb_object_keys(p_rule) loop
    if k not in ('name', 'universe', 'signals', 'holds', 'cadence', 'filter', 'why') then
      raise exception '%: not a field of a rule (the fields are name, universe, signals, holds, cadence, filter, why)', k
        using errcode = '22023'; end if;
  end loop;

  if p_id is not null then
    select * into old from kaibot.user_rule where id = p_id and owner = me;
    if old.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  end if;
  -- S6-36 (#1597): the limit counts the rules that are not retired, so retiring one makes room (a frozen rule is
  -- never deleted, so counting every row ever saved locked a user out for good after 50)
  if (old.id is null or old.state <> 'draft')
     and (select count(*) from kaibot.user_rule where owner = me and state <> 'retired') >= 50 then
    raise exception 'rule: you can keep at most 50 rules that are not retired; retire one to save a new rule'
      using errcode = '22023'; end if;

  nm := btrim(coalesce(p_rule->>'name', ''));
  if jsonb_typeof(p_rule->'name') is distinct from 'string' or length(nm) not between 1 and 40 then
    raise exception 'name: give the rule a name of 1 to 40 characters' using errcode = '22023'; end if;

  -- 1. universe
  u := p_rule->'universe';
  if jsonb_typeof(u) is distinct from 'object' then
    raise exception 'universe: {"kind": "sp500"} or {"kind": "list", "list_id": <id>}' using errcode = '22023'; end if;
  for k in select jsonb_object_keys(u) loop
    if k not in ('kind', 'list_id') then raise exception 'universe: unknown key %', k using errcode = '22023'; end if;
  end loop;
  if u->>'kind' = 'sp500' then
    if u ? 'list_id' then raise exception 'universe: the S&P 500 takes no list' using errcode = '22023'; end if;
  elsif u->>'kind' = 'list' then
    if jsonb_typeof(u->'list_id') is distinct from 'number' or (u->>'list_id') !~ '^[0-9]{1,18}$' then
      raise exception 'universe: list_id must be the id of one of your lists' using errcode = '22023'; end if;
    select * into lst from kaibot.ticker_list l where l.id = (u->>'list_id')::bigint and l.owner = me;
    if lst.id is null then
      raise exception 'universe: that list does not exist in My lists' using errcode = '22023'; end if;
  else
    raise exception 'universe: kind must be "sp500" or "list"' using errcode = '22023';
  end if;

  -- 2. signals
  if jsonb_typeof(p_rule->'signals') is distinct from 'array'
     or jsonb_array_length(p_rule->'signals') not between 1 and 2
     or exists (select 1 from jsonb_array_elements(p_rule->'signals') e where jsonb_typeof(e) <> 'string') then
    raise exception 'signals: choose one or two from the menu' using errcode = '22023'; end if;
  select array_agg(e order by i) into sigs from jsonb_array_elements_text(p_rule->'signals') with ordinality x(e, i);
  if not sigs <@ allowed_sigs then
    raise exception 'signals: % is not on the menu (%)',
      (select min(s) from unnest(sigs) s where not s = any(allowed_sigs)), array_to_string(allowed_sigs, ', ')
      using errcode = '22023'; end if;
  if cardinality(sigs) = 2 and sigs[1] = sigs[2] then
    raise exception 'signals: choose two different signals, or one' using errcode = '22023'; end if;

  -- 3. holds
  h := p_rule->'holds';
  if jsonb_typeof(h) is distinct from 'object'
     or exists (select 1 from jsonb_object_keys(h) x where x not in ('top', 'keep_until_rank'))
     or jsonb_typeof(h->'top') is distinct from 'number' or jsonb_typeof(h->'keep_until_rank') is distinct from 'number'
     or (h->>'top') !~ '^[0-9]{1,3}$' or (h->>'keep_until_rank') !~ '^[0-9]{1,3}$' then
    raise exception 'holds: {"top": N, "keep_until_rank": M}, whole numbers' using errcode = '22023'; end if;
  if (h->>'top')::int not between 5 and 30 then
    raise exception 'holds: top must be between 5 and 30' using errcode = '22023'; end if;
  if (h->>'keep_until_rank')::int < (h->>'top')::int or (h->>'keep_until_rank')::int > 100 then
    raise exception 'holds: keep_until_rank must be at least top and at most 100' using errcode = '22023'; end if;

  -- 4. cadence
  c := p_rule->'cadence';
  if jsonb_typeof(c) is distinct from 'object'
     or exists (select 1 from jsonb_object_keys(c) x where x not in ('every', 'day')) then
    raise exception 'cadence: {"every": "week", "day": "mon".."fri"} or {"every": "month"}' using errcode = '22023';
  end if;
  if c->>'every' = 'week' then
    if coalesce(c->>'day', '') not in ('mon', 'tue', 'wed', 'thu', 'fri') then
      raise exception 'cadence: a weekly rule needs a day, mon to fri' using errcode = '22023'; end if;
  elsif c->>'every' = 'month' then
    if c ? 'day' then raise exception 'cadence: a monthly rule decides on the first trading day; no day'
      using errcode = '22023'; end if;
  else
    raise exception 'cadence: every must be "week" or "month"' using errcode = '22023';
  end if;

  -- 5. filter
  if jsonb_typeof(p_rule->'filter') is distinct from 'string' or p_rule->>'filter' not in ('none', 'index_trend') then
    raise exception 'filter: "none" or "index_trend"' using errcode = '22023'; end if;

  -- the hypothesis line (needed to freeze, optional in a draft)
  if p_rule ? 'why' and jsonb_typeof(p_rule->'why') not in ('string', 'null') then
    raise exception 'why: one line of text' using errcode = '22023'; end if;
  if length(btrim(coalesce(p_rule->>'why', ''))) > 280 then
    raise exception 'why: at most 280 characters' using errcode = '22023'; end if;

  r.owner := me; r.name := nm;
  r.parent_id := case when old.id is not null and old.state <> 'draft' then old.id else old.parent_id end;
  r.universe_kind := u->>'kind';
  r.universe_list_id := lst.id; r.universe_list_name := lst.name; r.universe_symbols := null;
  r.signals := sigs;
  r.hold_top := (h->>'top')::int; r.keep_rank := (h->>'keep_until_rank')::int;
  r.cadence := case when c->>'every' = 'week' then 'weekly' else 'monthly' end;
  r.cadence_day := case when c->>'every' = 'week' then c->>'day' end;
  r.market_filter := p_rule->>'filter';
  r.why := nullif(btrim(coalesce(p_rule->>'why', '')), '');
  r.state := 'draft';
  r.readback := kaibot.rule_readback(r);

  if old.id is not null and old.state = 'draft' then
    update kaibot.user_rule set name = r.name, universe_kind = r.universe_kind, universe_list_id = r.universe_list_id,
      universe_list_name = r.universe_list_name, signals = r.signals, hold_top = r.hold_top, keep_rank = r.keep_rank,
      cadence = r.cadence, cadence_day = r.cadence_day, market_filter = r.market_filter, why = r.why,
      readback = r.readback, updated_at = now()
    where id = old.id returning * into r;
  else  -- new, or a new draft from a frozen / tested / retired rule (a frozen rule is never edited)
    insert into kaibot.user_rule (owner, name, parent_id, universe_kind, universe_list_id, universe_list_name, signals,
      hold_top, keep_rank, cadence, cadence_day, market_filter, why, readback)
    values (r.owner, r.name, r.parent_id, r.universe_kind, r.universe_list_id, r.universe_list_name, r.signals,
      r.hold_top, r.keep_rank, r.cadence, r.cadence_day, r.market_filter, r.why, r.readback)
    returning * into r;
  end if;
  return kaibot.rule_view(r) || jsonb_build_object('plan_text', kaibot.rule_plan(r),
    'new_rule', old.id is null or old.state <> 'draft');
end $$;

create or replace function public.kb_rule_freeze(p_id bigint, p_plan_sha256 text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  r kaibot.user_rule; b jsonb; plan text; idea int; ts timestamptz := now(); txt text; syms text[]; t_id bigint;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  -- one freeze at a time per user, so two at once cannot both take the last test
  perform pg_advisory_xact_lock(hashtextextended('kaibot.rule_budget:' || me::text, 0));
  select * into r from kaibot.user_rule where id = p_id and owner = me for update;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  if r.state <> 'draft' then
    raise exception 'this rule is % and cannot be frozen again; save it as a new rule', r.state using errcode = '55000';
  end if;
  -- S6-37 (#1597): the list is read once, under a share lock held to the end of this transaction, BEFORE the plan is
  -- built: a change to the list made meanwhile waits, so the plan text, the blockers and universe_symbols all read
  -- the same list (at read committed each statement used to see the list as committed at its own moment)
  if r.universe_kind = 'list' then
    select l.symbols into syms from kaibot.ticker_list l where l.id = r.universe_list_id and l.owner = me for share;
  end if;
  plan := kaibot.rule_plan(r);
  if p_plan_sha256 is distinct from kaibot.rule_sha256(plan) then
    raise exception 'the rule or its list changed since you read the plan; read it again' using errcode = 'KB409';
  end if;
  b := kaibot.rule_blockers(r);
  if b @> '[{"code": "budget_used_up"}]' then
    raise exception 'no test left this month' using errcode = 'KB429',
      hint = 'next test available on ' || (kaibot.rule_budget(me)->>'resets_on');
  end if;
  if b <> '[]'::jsonb then
    raise exception 'rule: cannot be frozen yet: %',
      (select string_agg(e->>'code', ', ') from jsonb_array_elements(b) e) using errcode = '22023',
      detail = b::text;
  end if;
  idea := 1 + (select count(*) from kaibot.rule_test_request t where t.owner = me and t.kind = 'test');
  txt := '# Pre-registration: user rule ' || r.id || ' "' || r.name || '"' || E'\n\n'
      || '- **Rule:** `user_rule_' || r.id || '`' || coalesce(' (a new rule from rule ' || r.parent_id || ')', '')
      || E'\n'
      || '- **Status:** pre-registered (frozen)' || E'\n'
      || '- **Frozen at:** ' || to_char(ts at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') || E'\n'
      || '- **Idea of this user:** ' || idea || E'\n'
      || '- **Grammar:** decision 25 (five fields); drafted in the builder' || E'\n\n'
      || plan;
  update kaibot.user_rule set universe_symbols = syms, readback = kaibot.rule_readback(r), state = 'frozen',
    frozen_at = ts, prereg_text = txt, prereg_sha256 = kaibot.rule_sha256(txt), updated_at = ts
  where id = r.id returning * into r;
  insert into kaibot.rule_test_request (rule_id, owner, kind, requested_at, month, idea_no, prereg_sha256)
  values (r.id, me, 'test', ts, kaibot.rule_month(ts), idea, r.prereg_sha256) returning id into t_id;
  return jsonb_build_object('rule', kaibot.rule_view(r), 'request_id', t_id, 'state', 'queued', 'idea_no', idea,
    'prereg_sha256', r.prereg_sha256, 'budget', kaibot.rule_budget(me));
end $$;

revoke all on function public.kb_rule_save(jsonb, bigint), public.kb_rule_freeze(bigint, text) from public, anon;
grant execute on function public.kb_rule_save(jsonb, bigint), public.kb_rule_freeze(bigint, text) to authenticated;
