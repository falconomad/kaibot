-- 0099 (backend-quant, 21 Dec 2026; #1591 audit 6 E26-8): the owner's `accept_reconcile` names each fill on an
-- unknown order it showed. After 0040.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. `shown` held only the differences with a number (quantity, cash) and 0040's unbooked rows. The engine then
-- accepted every `foreign_fill` (a fill on an order the engine does not know) of its own last check with them, also
-- one that arrived after the owner's screen was drawn: buys in that stock were allowed again unseen.
--
-- What changes.
--   public.kb_command  0040's function; `accept_reconcile`'s `shown` may also hold rows of kind 'foreign_fill':
--                      {"kind": "foreign_fill", "symbol": ticker or null, "activity": the fill's activity id}.
--                      Only those three keys are stored for such a row. The engine (engine/reconcile.py
--                      `Reconciler.resolve`) accepts only the fills a command names, and refuses the whole command
--                      when a named fill is not open any more. A command may now carry foreign-fill rows alone.
--                      Everything else is 0040's text, unchanged.
--   No table, constraint, row, trigger or grant changes besides the function's own revoke/grant.
--
-- Changes live trading behaviour once applied AND the dashboard sends the rows: buys in a stock with an accepted
-- fill resume. Until the dashboard sends them, a dashboard acceptance no longer clears foreign fills (the engine
-- part of #1591 E26-8): they stay open and block buys in their stock only; `python -m kaibot.engine.reconcile
-- --accept` still accepts what it printed. No delete, truncate or drop of data. Any time (the engine reads
-- kaibot.command every loop; the function only queues rows).
--
-- Check after applying (read-only):
--   select prosrc like '%foreign_fill%' from pg_proc where proname = 'kb_command';                            -- true
--   select has_function_privilege('anon', 'public.kb_command(text, text, jsonb)', 'execute');                -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 99 then
      raise exception '0099 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_command(p_kind text, p_idem text, p_payload jsonb default '{}'::jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  pl jsonb := '{}'::jsonb;
  reason text;
  shown jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_kind not in ('pause', 'resume', 'flatten_and_stop', 'set_level', 'accept_reconcile') then raise exception 'unknown command'; end if;
  if p_kind = 'set_level' and coalesce(p_payload->>'level', '') not in ('conservative', 'balanced', 'aggressive') then
    raise exception 'unknown level';
  end if;
  if p_idem is null or length(p_idem) < 8 then raise exception 'idempotency key required'; end if;
  if p_kind = 'set_level' then
    pl := jsonb_build_object('level', p_payload->>'level');
  elsif p_kind = 'accept_reconcile' then
    reason := btrim(coalesce(p_payload->>'reason', ''));
    shown := p_payload->'shown';
    if length(reason) < 3 or length(reason) > 200 then raise exception 'a reason of 3 to 200 characters is required'; end if;
    if shown is null or jsonb_typeof(shown) <> 'array' or jsonb_array_length(shown) < 1 or jsonb_array_length(shown) > 50 then
      raise exception 'the differences shown are required';
    end if;
    if exists (
      select 1 from jsonb_array_elements(shown) x
       where jsonb_typeof(x) is distinct from 'object'
          or coalesce(x->>'kind', '') not in ('quantity', 'cash', 'unbooked', 'foreign_fill')
          or (x->>'kind' in ('quantity', 'cash') and jsonb_typeof(x->'offset') is distinct from 'number')
          or (x->>'kind' in ('quantity', 'unbooked') and coalesce(x->>'symbol', '') !~ '^[A-Z][A-Z0-9.]{0,9}$')
          or (x->>'kind' = 'cash' and jsonb_typeof(x->'symbol') is not null and jsonb_typeof(x->'symbol') <> 'null')
          or (x->>'kind' = 'unbooked' and (
                coalesce(x->>'coid', '') !~ '^kb[0-9]+-[A-Za-z0-9_.~-]{1,120}$'
             or jsonb_typeof(x->'venue') is distinct from 'number' or (x->>'venue')::numeric <= 0
             or jsonb_typeof(x->'booked') is distinct from 'number' or (x->>'booked')::numeric < 0
             or coalesce(x->>'action', '') not in ('book', 'accept')))
          or (x->>'kind' = 'foreign_fill' and (
                coalesce(x->>'activity', '') !~ '^[A-Za-z0-9:._-]{1,120}$'
             or (jsonb_typeof(x->'symbol') is not null and jsonb_typeof(x->'symbol') <> 'null'
                 and coalesce(x->>'symbol', '') !~ '^[A-Z][A-Z0-9.]{0,9}$')))
    ) then
      raise exception 'a difference shown is not one that can be accepted';
    end if;
    pl := jsonb_build_object('reason', reason, 'shown', (
      select jsonb_agg(case when x->>'kind' = 'unbooked'
               then jsonb_build_object('kind', 'unbooked', 'symbol', x->>'symbol', 'coid', x->>'coid',
                                       'venue', x->'venue', 'booked', x->'booked', 'action', x->>'action')
               when x->>'kind' = 'foreign_fill'
               then jsonb_build_object('kind', 'foreign_fill', 'symbol', x->>'symbol', 'activity', x->>'activity')
               else jsonb_build_object('kind', x->>'kind', 'symbol', x->>'symbol', 'offset', x->'offset') end)
        from jsonb_array_elements(shown) x));
  end if;
  insert into kaibot.command (idempotency_key, kind, payload)
    values (p_idem, p_kind, pl)
    on conflict (idempotency_key) do nothing;
  return jsonb_build_object('queued', true);
end $$;
revoke all on function public.kb_command(text, text, jsonb) from public, anon;
grant execute on function public.kb_command(text, text, jsonb) to authenticated;
