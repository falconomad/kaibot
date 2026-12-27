-- 0129 (frontend, 26 Dec 2026; audit loop, R18-APP-1): what is left of the last close's difference.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0128 (refused without it). Before or after the website, the apps and the engine.
--
-- What changes. `public.kb_book` gives one key more, `reconciled.difference`; its signature and rights stay. One index more, no table or row.
-- The comparison at the close does not know what the owner accepted, so it finds an accepted difference again every evening. Whether an accept still
-- counts depends on the accept itself and on every close since. The pages worked that out from `kb_health`'s newest 80 events; after about five
-- weeks the accept was no longer among them, and every evening read "Halted: books and broker disagree". Now the database says it, from the
-- rule that the notifications have (0128 `notify_close_left`, `notify_took`): one rule, one place.
-- Why `kb_book` and not `kb_health`: it is about a run's close, which `kb_book` answers; it is asked every five minutes and not every 15 seconds;
-- and one answer about the newest comparison serves every close since the accept (the accept counts only when all of them found the same).
--
--   difference: null, or of the run's newest `ledger_mismatch` of a close (of the asked session or before it):
--     ts        the comparison's own time (the same as `reconciled.ts` when it is that close), and `at`, when its event was written
--     left      what nobody has explained, in the event's own form (`positions`, `cash_diff`); null: nothing
--     known     true: a `reconcile_blocked` explains some of it (a split that is not applied, or the same difference just before)
--     accepted  what the owner accepted and what still counts: kind, symbol, offset (broker minus books), since (when he accepted it)
--   A failure in it costs only this key (null, and a warning in the log): the pages then read the events as before.
--
-- Any time. The index takes a short lock on `kaibot.event` (an engine's insert waits for it, or it gives up after 5 seconds with nothing
-- changed). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select has_function_privilege('authenticated', 'kaibot.book_difference(bigint, date)', 'execute');  -- false
--   select has_function_privilege('authenticated', 'public.kb_book(bigint, date)', 'execute') and not has_function_privilege('anon', 'public.kb_book(bigint, date)', 'execute');  -- true
--   select prosrc like '%book_difference%' from pg_proc where oid = 'public.kb_book(bigint, date)'::regprocedure;  -- true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 129 then
      raise exception '0129 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.notify_close_left(bigint)') is null or to_regprocedure('kaibot.notify_took(bigint, text, text)') is null then
    raise exception '0129 needs 0128: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- `notify_took` looks for one session's comparison at a time, back to the accept
create index if not exists event_close_mismatch on kaibot.event (ts) where type = 'ledger_mismatch';

create or replace function kaibot.book_difference(p_run bigint, p_session date) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  e kaibot.event;
  l record;
  took jsonb;
begin
  select * into e from kaibot.event b
   where b.run_id = p_run and b.type = 'ledger_mismatch' and b.payload->>'during' is null
     and (p_session is null or b.ts < (p_session + 1 + time '09:30') at time zone 'America/New_York')
   order by b.id desc limit 1;
  if e.id is null then
    return null;
  end if;
  select o.left_, o.by_ into l from kaibot.notify_close_left(e.id) o;
  -- accepted: what the event holds, `left_` has no more and `notify_close_left` gave no other reason for (with another reason beside it, asked again)
  select jsonb_agg(jsonb_build_object('kind', k.kind, 'symbol', nullif(k.symbol, ''), 'offset', a.gap, 'since', a.ts) order by k.kind, k.symbol) into took
    from (select 'quantity' as kind, j.key as symbol, l.left_->'positions'->j.key is null as gone,
                 kaibot.notify_num(j.value->'broker') - kaibot.notify_num(j.value->'ledger') as gap, 0.000001 as band
            from jsonb_each(case when jsonb_typeof(e.payload->'positions') = 'object' then e.payload->'positions' else '{}'::jsonb end) j
          union all
          select 'cash', '', l.left_->'cash_diff' is null, kaibot.notify_num(e.payload->'cash_diff'), coalesce(kaibot.notify_num(e.payload->'tolerance'), 1)
           where abs(kaibot.notify_num(e.payload->'cash_diff')) > coalesce(kaibot.notify_num(e.payload->'tolerance'), 0)) k
    cross join lateral (  -- the accept that `notify_took` read: the newest that names it
      select c.ts, kaibot.notify_num(d->'offset') as gap from kaibot.event c
       cross join lateral jsonb_array_elements(case when jsonb_typeof(c.payload->'shown') = 'array' then c.payload->'shown' else '[]'::jsonb end) d
       where c.run_id = p_run and c.type = 'command_accept_reconcile' and c.id < e.id and d->>'kind' = k.kind and coalesce(d->>'symbol', '') = k.symbol
       order by c.id desc limit 1) a
   where k.gone and a.gap is not null and (l.by_ is null or abs(k.gap - kaibot.notify_took(e.id, k.kind, k.symbol)) <= k.band);
  return jsonb_build_object('ts', e.payload->'ts', 'at', e.ts, 'left', l.left_, 'known', l.by_ is not null, 'accepted', coalesce(took, '[]'::jsonb));
exception when others then
  raise warning '0129 book_difference of run %: %', p_run, sqlerrm;
  return null;
end $$;
revoke all on function kaibot.book_difference(bigint, date) from public, anon, authenticated, service_role;

-- 0028's body: `reconciled.difference`
create or replace function public.kb_book(p_run bigint, p_session date default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare d date; l kaibot.ledger_day; div numeric;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  d := coalesce(p_session, (select max(x.session) from kaibot.ledger_day x where x.run_id = p_run));
  select * into l from kaibot.ledger_day x where x.run_id = p_run and x.session = d;
  if l.run_id is null then
    return jsonb_build_object('run_id', p_run, 'session', null, 'mtm', null, 'positions', '[]'::jsonb,
      'exposure', null, 'reconciled', null);
  end if;
  select coalesce(sum(x.dividends), 0) into div from kaibot.ledger_day x where x.run_id = p_run and x.session <= d;
  return jsonb_build_object(
    'run_id', p_run,
    'session', d,
    'mtm', jsonb_build_object(
      'ts', l.ts, 'at_close', true, 'cash', l.cash, 'invested', l.invested, 'equity', l.close_equity_venue,
      'equity_reported', l.close_equity,
      'start_equity', (select r.amount_usd from kaibot.run r where r.id = p_run),
      'prev_close_equity', l.start_equity, 'open_equity', null, 'dividends_to_date', div),
    'positions', coalesce((select jsonb_agg(jsonb_build_object(
        'rule', p.strategy, 'symbol', p.symbol, 'qty', p.qty, 'avg_cost', p.avg_cost,
        'last', case when p.priced then p.mark end, 'last_ts', case when p.priced then l.ts end,
        'mark', p.mark, 'opened_session', p.opened_session, 'dividends', p.dividends,
        'stop', case when p.stop_px is null then null
                     else jsonb_build_object('price', p.stop_px, 'state', p.stop_state) end,
        'stop_state', p.stop_state,
        'exit', case when p.stop_state = 'none_by_design' then 'target_list' else 'broker_stop' end,
        'sell_when', dec.payload->'sell_when'->p.symbol,
        'sector', dec.payload->'sectors'->>p.symbol)
      order by p.strategy, p.symbol)
      from kaibot.ledger_position p
      left join lateral (select kaibot.md_decision_at(p_run, p.strategy, d) as payload) dec on true
      where p.run_id = p_run and p.session = d), '[]'::jsonb),
    'exposure', jsonb_build_object(
      'gross', l.gross, 'overnight', l.overnight, 'cap', null,
      'by_rule', coalesce((select jsonb_agg(jsonb_build_object('rule', b.strategy, 'value', b.value,
          'share', case when l.close_equity_venue > 0 then b.value / l.close_equity_venue else 0 end)
          order by b.value desc)
        from (select p.strategy, sum(p.qty * p.mark) as value from kaibot.ledger_position p
              where p.run_id = p_run and p.session = d group by p.strategy) b), '[]'::jsonb),
      'market_filter', '[]'::jsonb),
    'reconciled', case when l.reconciled ? 'ok' and l.reconciled->>'ok' is not null
      then jsonb_build_object('ok', (l.reconciled->>'ok')::boolean, 'ts', l.reconciled->>'ts',
                              'positions', l.reconciled->'positions', 'cash_diff', l.reconciled->'cash_diff',
                              'difference', kaibot.book_difference(p_run, p_session)) end
  );
end $$;

revoke all on function public.kb_book(bigint, date) from public, anon;
grant execute on function public.kb_book(bigint, date) to authenticated;

commit;
