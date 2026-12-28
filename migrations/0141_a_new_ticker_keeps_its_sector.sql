-- 0141 (frontend, 28 Dec 2026; audit loop, round 63): a stock keeps its sector under a new ticker, and a sale on a split's day its result.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0140 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website and the apps.
--
-- What changes. `public.kb_book` (0132's body, R63-WEB-1): after a held stock got a new ticker, or was taken over for shares, its sector and its
-- "sells when" were missing until the rule's next decision, because the last decision knows it under the name before; the sector's share of the
-- pot was too small meanwhile. The last decision is now also asked for that name.
-- `kaibot.notify_order_text` (0139's body): the notification of a sale on the day a split was booked compared the price of the new shares with the
-- cost of an old one. The cost is now of a new share. Activity, Closed and Results were right.
-- Two functions; their signatures and rights stay. No table, index or column. No key is new.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select proname, prosrc like '%0141%' or prosrc like '%o.old%' or prosrc like '%by_%' from pg_proc where proname in ('kb_book', 'notify_order_text');  -- true, true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 141 then
      raise exception '0141 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'public' and p.proname = 'kb_book_closed' and p.prosrc like '%f.closing and f.counted), 0),%') then
    raise exception '0141 needs 0140: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

create or replace function public.kb_book(p_run bigint, p_session date default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare d date; l kaibot.ledger_day; div numeric; spins jsonb;
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
  v_names text[] := array(select n.value from jsonb_array_elements(v_changes) c, jsonb_each_text(c) n where n.key in ('old', 'new', 'cash'));  -- the stocks of those
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  d := coalesce(p_session, (select max(x.session) from kaibot.ledger_day x where x.run_id = p_run));
  select * into l from kaibot.ledger_day x where x.run_id = p_run and x.session = d;
  if l.run_id is null then
    return jsonb_build_object('run_id', p_run, 'session', null, 'mtm', null, 'positions', '[]'::jsonb,
      'exposure', null, 'reconciled', null);
  end if;
  select coalesce(sum(x.dividends), 0) into div from kaibot.ledger_day x where x.run_id = p_run and x.session <= d;
  -- 0132: what each spin-off up to this close took of its parent's cost, for the page's result of each stock (R29-APP-2); almost every run has none
  select jsonb_agg(jsonb_build_object('parent', case when v_changes is null then e.payload->>'parent' else (kaibot.symbol_now(v_changes, e.payload->>'parent', e.id)).symbol end,
                                      'symbol', case when v_changes is null then e.payload->>'symbol' else (kaibot.symbol_now(v_changes, e.payload->>'symbol', e.id)).symbol end,
                                      'usd', (e.payload->>'cost_basis')::numeric) order by e.id) into spins
    from kaibot.event e
   where e.run_id = p_run and e.type = 'spin_off_adopted' and jsonb_typeof(e.payload->'cost_basis') = 'number'
     and e.payload->>'parent' <> '' and e.payload->>'symbol' <> ''
     and (select min(x.session) from kaibot.ledger_day x where x.run_id = p_run and x.ts >= e.ts) <= d;
  return case when spins is null then '{}'::jsonb else jsonb_build_object('spin_offs', spins) end || jsonb_build_object(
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
        'sell_when', coalesce(dec.payload->'sell_when'->p.was, dec.payload->'sell_when'->o.old),  -- 0141: decided on under the name before
        'sector', coalesce(dec.payload->'sectors'->>p.was, dec.payload->'sectors'->>o.old))
      order by p.strategy, p.symbol)
      from (
        select p.strategy, p.symbol, p.qty, p.avg_cost, p.mark, p.priced, p.opened_session, p.dividends, p.stop_px, p.stop_state, p.symbol as was
          from kaibot.ledger_position p where p.run_id = p_run and p.session = d and p.symbol <> all (v_names)
        union all
        select p.strategy, p.symbol, p.qty, p.avg_cost, p.mark, p.priced, p.opened_session, p.dividends, p.stop_px, p.stop_state, p.was
          from kaibot.positions_now(p_run, v_changes, d) p where v_changes is not null) p
      left join lateral (select kaibot.md_decision_at(p_run, p.strategy, d) as payload) dec on true
      left join lateral (select c->>'old' as old from jsonb_array_elements(v_changes) c
                          where c->>'new' = p.was and (c->>'day')::date <= d order by (c->>'id')::bigint desc limit 1) o on true), '[]'::jsonb),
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

create or replace function kaibot.notify_order_text(o kaibot.notify_order, p_tz text, out title text, out body text)
language plpgsql stable security definer set search_path = '' as $$
declare
  avg_px numeric := case when o.filled > 0 then o.value / o.filled end;
  cost numeric;
  by_ numeric := 1;  -- 0141: shares now for one of the last close, by a split booked today
  pnl numeric;
  got numeric; paid numeric; had numeric; was numeric;  -- 0135
  missing numeric := greatest(coalesce(o.ordered, o.filled) - o.filled, 0);
  why text;
  part boolean := o.side = 'sell' and coalesce(o.coids[1], '') ~ '-(half_stop|half_profit|third_profit)-'  -- 0139: the sale of a part of a holding
    and not exists (select 1 from kaibot.command c where c.applied_at is null and c.kind in ('flatten_and_stop', 'new_run'));  -- told to sell everything: the rest goes too
  verb text := case o.side when 'buy' then 'Bought' else 'Sold' end;
  noun text := case o.side when 'buy' then 'Buy' else 'Sale' end;
  at_ text := case when o.last_fill_ts is not null then kaibot.notify_when(o.last_fill_ts, p_tz) end;
begin
  if o.side = 'sell' and o.filled > 0 then  -- the book's average cost at the last close it held the shares
    select lp.avg_cost into cost from kaibot.ledger_position lp
     where lp.strategy = split_part(o.strategy, '#', 1) and lp.symbol = o.symbol and lp.session < o.session and lp.qty > 0
       and (o.run_id is null or lp.run_id = o.run_id)
     order by lp.session desc limit 1;
    select coalesce(exp(sum(ln((e.payload->>'ratio')::numeric))), 1) into by_ from kaibot.event e
     where e.type = 'split_booked' and e.payload->>'symbol' = o.symbol and (o.run_id is null or e.run_id = o.run_id)
       and case when jsonb_typeof(e.payload->'ratio') = 'number' then (e.payload->>'ratio')::numeric > 0 end
       and (e.ts at time zone 'America/New_York')::date = o.session and e.ts <= o.last_fill_ts;
    cost := cost / by_;
    -- 0135: shares bought earlier in this session count at what they cost, with those held at the last close; a holding of the same stock that
    -- ended before that close does not count then
    select sum(b.filled), sum(b.value) into got, paid from kaibot.notify_order b
     where b.strategy = o.strategy and b.session = o.session and b.symbol = o.symbol and b.side = 'buy' and b.filled > 0
       and b.last_fill_ts <= o.last_fill_ts;
    if got > 0 then
      select h.qty, h.avg_cost into had, was from kaibot.ledger_position h
       where (o.run_id is null or h.run_id = o.run_id) and h.strategy = split_part(o.strategy, '#', 1) and h.symbol = o.symbol and h.qty > 0
         and h.session = (select max(l.session) from kaibot.ledger_day l where (o.run_id is null or l.run_id = o.run_id) and l.session < o.session)
       order by h.run_id desc limit 1;  -- 0136: also for a fill that names no run
      cost := (coalesce(had * was, 0) + paid) / (coalesce(had, 0) * by_ + got);
    end if;
    pnl := case when cost is not null then round((avg_px - cost) * o.filled, 2) end;
  end if;
  why := case
    when o.held_back is not null and o.filled = 0 and o.coids = '{}' then 'held back before sending: ' || o.held_back
    when o.state = 'rejected' then 'the broker refused it' || coalesce(': ' || kaibot.notify_clip(regexp_replace(o.reason, '<[^>]*>', ' ', 'g'), 120), '')
    when o.state in ('expired', 'canceled', 'cancelled') or o.unfilled_seen then 'the order ' || o.state || ' at the close'
    else 'no fill was reported by the close' end;

  if o.purpose = 'stop' then
    title := 'Last-resort stop sold ' || kaibot.notify_qty(o.filled) || ' ' || o.symbol || ' at '
             || kaibot.notify_money(avg_px) || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := concat_ws(' · ', at_, kaibot.notify_money(o.value) || ' in total',
                      case when cost is not null then 'bought at ' || kaibot.notify_money(cost) || ' on average' end);
  elsif o.filled > 0 and missing = 0 then
    title := verb || ' ' || kaibot.notify_qty(o.filled) || ' ' || o.symbol || ' at ' || kaibot.notify_money(avg_px)
             || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := concat_ws(' · ', at_, kaibot.notify_money(o.value) || ' in total',
                      case when cost is not null then 'bought at ' || kaibot.notify_money(cost) || ' on average' end);
  elsif o.filled > 0 then
    title := verb || ' ' || kaibot.notify_qty(o.filled) || ' of ' || kaibot.notify_qty(o.ordered) || ' ' || o.symbol
             || ' at ' || kaibot.notify_money(avg_px) || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := kaibot.notify_qty(missing) || ' not filled: ' || why || '.'
            || case when part then ' The rest stays in the holding.' when o.side = 'sell' then ' The rest is sold at the next session.' else '' end
            || coalesce(' ' || at_, '');
  else
    title := noun || ' of ' || coalesce(kaibot.notify_qty(o.ordered) || ' ', '') || o.symbol || ' not '
             || case when o.held_back is not null and o.coids = '{}' then 'sent' else 'filled' end;
    body := upper(left(why, 1)) || substr(why, 2) || '.'
            || case when part and o.state is distinct from 'rejected' then ' kaibo judges the stock again after the close.' when o.side = 'sell' then ' kaibo tries again at the next session.' else '' end;
  end if;
end $$;

commit;
