-- 0062: 10-year daily history for the tickers of custom lists (#1015, owner bug report 5 Dec 2026).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0014 (kaibot.ticker_list,
-- kaibot.config_universe) and 0061 (kaibot.is_owner with the second factor); independent of 0060. Additive: one new
-- table, two new owner functions, one insert (the backfill). No drop, truncate or delete. Any time, also while the
-- engine runs (the engine never reads the table). Changes no trading behaviour.
--
-- Why. A custom list (`kaibot.ticker_list`) is a saved selection only: the daily bar store on the Mac (data/daily)
-- is filled for SPY, the sector funds, config/universe_history.yaml and the point-in-time S&P 500, and for nothing
-- else, so a hand-added ticker had no history and could not be backtested.
--
-- 1. `kaibot.history_request`: one row per ticker (the store is shared, so one download serves every list).
--    status: queued -> downloading -> ready | failed (with the reason in plain words). The Mac's night job
--    (scripts/service_run.sh daily -> scripts/fetch_custom_history.py, with the service key) drains it right after
--    the daily bar refresh, under the same fetch lock, with the same fetch the index names get (daily bars from 2016,
--    Alpaca's corporate actions, the store's manifest, then the point-in-time store check), and writes the result
--    back. RLS on, no policy: only `service_role` reads and writes it; the dashboard goes through the functions below.
-- 2. `public.kb_request_history(text[])` (owner only): the dashboard's "Download 10 years of history for
--    backtesting?" -> Yes. Queues the tickers that have no row yet and queues a failed one again; a queued,
--    downloading or ready ticker is left as it is. Catalogue stocks and the reference funds are in the night's
--    download already and are never queued. At most 40 tickers a call and 400 waiting in all.
-- 3. `public.kb_history_status(text[])` (owner only): each ticker's status for the list on screen ("none" when it
--    was never asked; "ready" with `in_index` for catalogue stocks and the reference funds).
-- 4. The backfill, once: every ticker already in a custom list (outside the catalogue and the reference funds) is
--    queued with source 'backfill'. Re-running this file queues nothing twice (on conflict do nothing).
--
-- Check after applying (read-only):
--   select relrowsecurity from pg_class where oid = 'kaibot.history_request'::regclass;                  -- t
--   select has_table_privilege('authenticated', 'kaibot.history_request', 'select'),
--          has_table_privilege('service_role', 'kaibot.history_request', 'update');                     -- f | t
--   select has_function_privilege('anon', 'public.kb_request_history(text[])', 'execute'),
--          has_function_privilege('authenticated', 'public.kb_request_history(text[])', 'execute'),
--          has_function_privilege('authenticated', 'public.kb_history_status(text[])', 'execute');      -- f | t | t
--   select status, source, count(*) from kaibot.history_request group by 1, 2;   -- the backfill: queued | backfill | N

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 62 then
      raise exception '0062 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create table if not exists kaibot.history_request (
  symbol       text primary key check (symbol ~ '^[A-Z]{1,5}([.][A-Z])?$'),
  status       text not null default 'queued' check (status in ('queued', 'downloading', 'ready', 'failed')),
  reason       text,                    -- plain words: why it failed, or a note on a ready one (a short history)
  store_key    text,                    -- the daily store's key that holds the bars (the ticker, or the index's key)
  first_bar    date,
  last_bar     date,
  sessions     int,
  attempts     int not null default 0,  -- nights that could not reach Alpaca (network, 5xx); 3 -> failed
  source       text not null default 'owner' check (source in ('owner', 'backfill')),
  requested_by uuid,
  requested_at timestamptz not null default now(),
  started_at   timestamptz,
  finished_at  timestamptz,
  updated_at   timestamptz not null default now(),
  check (status <> 'failed' or reason is not null)
);
create index if not exists history_request_open on kaibot.history_request (requested_at)
  where status in ('queued', 'downloading');

alter table kaibot.history_request enable row level security;
revoke all on kaibot.history_request from public, anon, authenticated;
grant select, insert, update on kaibot.history_request to service_role;  -- the night job
revoke delete, truncate on kaibot.history_request from service_role;       -- a request is answered, never removed

-- Each ticker's download status, in the order asked. Owner only.
create or replace function public.kb_history_status(p_symbols text[]) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  refs text[] := array['SPY','XLK','XLC','XLY','XLP','XLV','XLF','XLI','XLE','XLU','XLRE','XLB'];
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if cardinality(coalesce(p_symbols, '{}')) > 200 then
    raise exception 'Ask for at most 200 tickers at a time.' using errcode = '22023'; end if;
  return jsonb_build_object('items', coalesce((
    select jsonb_agg(case
        when q.s = any(refs) or exists (select 1 from kaibot.config_universe u where u.symbol = q.s)
          then jsonb_build_object('symbol', q.s, 'status', 'ready', 'in_index', true)
        when r.symbol is null then jsonb_build_object('symbol', q.s, 'status', 'none', 'in_index', false)
        else jsonb_build_object('symbol', r.symbol, 'status', r.status, 'reason', r.reason, 'in_index', false,
          'first_bar', r.first_bar, 'last_bar', r.last_bar, 'sessions', r.sessions, 'source', r.source,
          'requested_at', r.requested_at, 'finished_at', r.finished_at, 'updated_at', r.updated_at)
        end order by q.i)
    from (select upper(btrim(x.s)) as s, min(x.i) as i from unnest(coalesce(p_symbols, '{}')) with ordinality x(s, i)
          where btrim(coalesce(x.s, '')) <> '' group by 1) q
    left join kaibot.history_request r on r.symbol = q.s), '[]'::jsonb));
end $$;

-- "Download 10 years of history for backtesting?" -> Yes. Owner only.
create or replace function public.kb_request_history(p_symbols text[]) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  refs text[] := array['SPY','XLK','XLC','XLY','XLP','XLV','XLF','XLI','XLE','XLU','XLRE','XLB'];
  syms text[];
  fresh text[];
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select coalesce(array_agg(q.s order by q.i), '{}') into syms
    from (select upper(btrim(x.s)) as s, min(x.i) as i from unnest(coalesce(p_symbols, '{}')) with ordinality x(s, i)
          where btrim(coalesce(x.s, '')) <> '' group by 1) q;
  if cardinality(syms) < 1 then raise exception 'Name at least one ticker.' using errcode = '22023'; end if;
  if cardinality(syms) > 40 then
    raise exception 'Ask for at most 40 tickers at a time.' using errcode = '22023'; end if;
  if exists (select 1 from unnest(syms) s where s !~ '^[A-Z]{1,5}([.][A-Z])?$') then
    raise exception 'One of the tickers does not look like a US stock symbol.' using errcode = '22023'; end if;
  -- the ones that would be (re)queued now: not in the night's download already, never asked or failed before
  select coalesce(array_agg(s), '{}') into fresh from unnest(syms) s
   where not (s = any(refs))
     and not exists (select 1 from kaibot.config_universe u where u.symbol = s)
     and not exists (select 1 from kaibot.history_request r where r.symbol = s and r.status <> 'failed');
  if cardinality(fresh) > 0 and (select count(*) from kaibot.history_request
                                  where status in ('queued', 'downloading')) + cardinality(fresh) > 400 then
    raise exception 'Too many downloads are waiting already. Try again after the next night''s refresh.'
      using errcode = '22023'; end if;
  insert into kaibot.history_request (symbol, requested_by, source)
    select s, (select auth.uid()), 'owner' from unnest(fresh) s
  on conflict (symbol) do update
    set status = 'queued', reason = null, attempts = 0, requested_by = excluded.requested_by, source = 'owner',
        requested_at = now(), started_at = null, finished_at = null, updated_at = now()
    where kaibot.history_request.status = 'failed';
  return public.kb_history_status(syms);
end $$;

revoke all on function public.kb_history_status(text[]), public.kb_request_history(text[]) from public, anon;
grant execute on function public.kb_history_status(text[]), public.kb_request_history(text[]) to authenticated;

-- The backfill (once): the tickers already in custom lists.
insert into kaibot.history_request (symbol, source, requested_by)
select distinct on (s) s, 'backfill', l.owner
  from kaibot.ticker_list l, unnest(l.symbols) s
 where s ~ '^[A-Z]{1,5}([.][A-Z])?$'
   and not (s = any(array['SPY','XLK','XLC','XLY','XLP','XLV','XLF','XLI','XLE','XLU','XLRE','XLB']))
   and not exists (select 1 from kaibot.config_universe u where u.symbol = s)
 order by s, l.updated_at desc
on conflict (symbol) do nothing;
