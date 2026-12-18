-- 0068: the trial registry off the one disk (#1246, audit 4 R-7; audit 3 ticket 12.9). After 0015
-- (kaibot.trial_registry), 0038 (the helper role) and 0061 (kaibot.is_helper with the second factor).
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. Every N the gate deflates by is counted from data/trials.jsonl on the research Mac; kaibot.trial_registry
-- (0015) held 0 rows on 12 Dec 2026, because its only writer (`scripts/trial_registry.py push`) needs the service
-- key and was never run. If that disk fails, every count is gone. The research runner holds no database key and
-- must not get the service key, so the copy needs a narrow write path for the helper (docs/ops/helper_role.md).
--
-- 1) public.kb_helper_trial_registry_missing(p_ids text[]): the helper only. Which of the given trial ids the table
--    does not hold yet (at most 20000 ids a call), so a mirror sends only those rows.
-- 2) public.kb_helper_trial_registry_append(p_rows jsonb): the helper only, at most 500 rows a call. Each element is
--    `{trial_id, ts, strategy, n_trials, row}` (kaibot.evaluation.trials.db_row). Insert only, `on conflict
--    (trial_id) do nothing`: a trial already there is left as it is (0015's triggers refuse every update and
--    delete). Returns {received, added, rows, configurations_logged, ids_sha256}.
-- 3) public.kb_helper_trial_registry_digest(): the helper only. {rows, configurations_logged, ids_sha256,
--    last_logged_at}: `ids_sha256` is the sha256 of the table's trial ids, sorted by code point (collate "C"),
--    joined by a newline; `kaibot.evaluation.trials.ids_sha256` computes the same over the file, so equal hashes
--    mean the table and the file hold the same trials.
--
-- `scripts/trial_registry.py mirror` uses 1) to 3); the research runner runs it after every job and opens the
-- results pull request as a draft (it cannot be merged) when the table and the file differ.
--
-- Additive: three new functions, no table changes, no row written when the file is applied. Any time, also while
-- the engine runs (the engine never calls them). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_helper_trial_registry_append(jsonb)', 'execute');          -- false
--   select has_function_privilege('authenticated', 'public.kb_helper_trial_registry_append(jsonb)', 'execute'); -- true
--   select has_function_privilege('service_role', 'public.kb_helper_trial_registry_digest()', 'execute');       -- false
--   select count(*) from kaibot.trial_registry;   -- 0 until the first mirror; then the file's trial count

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 68 then
      raise exception '0068 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_helper_trial_registry_missing(p_ids text[])
returns text[]
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if coalesce(cardinality(p_ids), 0) > 20000 then
    raise exception 'at most 20000 ids a call' using errcode = '22023';
  end if;
  return coalesce((select array_agg(distinct i order by i)
                     from unnest(coalesce(p_ids, '{}'::text[])) as i
                    where i is not null
                      and not exists (select 1 from kaibot.trial_registry t where t.trial_id = i)), '{}'::text[]);
end $$;

create or replace function public.kb_helper_trial_registry_digest()
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  return (select jsonb_build_object(
            'rows', count(*),
            'configurations_logged', coalesce(sum(t.n_trials), 0),
            'ids_sha256', encode(sha256(convert_to(
                coalesce(string_agg(t.trial_id, E'\n' order by t.trial_id collate "C"), ''), 'UTF8')), 'hex'),
            'last_logged_at', max(t.logged_at))
          from kaibot.trial_registry t);
end $$;

create or replace function public.kb_helper_trial_registry_append(p_rows jsonb)
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  v_n int;
  v_added int;
  v_bad int;
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_rows is null or jsonb_typeof(p_rows) <> 'array' then
    raise exception 'p_rows must be a json array' using errcode = '22023';
  end if;
  v_n := jsonb_array_length(p_rows);
  if v_n > 500 then raise exception 'at most 500 rows a call' using errcode = '22023'; end if;
  -- every element checked before any is written (one bad row: nothing of the batch is inserted)
  select count(*) into v_bad
    from jsonb_array_elements(p_rows) e
   where jsonb_typeof(e) <> 'object'
      or jsonb_typeof(e -> 'trial_id') is distinct from 'string'
      or jsonb_typeof(e -> 'strategy') is distinct from 'string'
      or jsonb_typeof(e -> 'row') is distinct from 'object'
      or (e ? 'n_trials' and jsonb_typeof(e -> 'n_trials') is distinct from 'number')
      or (e ? 'ts' and jsonb_typeof(e -> 'ts') not in ('string', 'null'));
  if v_bad > 0 then
    raise exception '% row(s) without a text trial_id and strategy, an object row, a number n_trials', v_bad
      using errcode = '22023';
  end if;
  insert into kaibot.trial_registry (trial_id, ts, strategy, n_trials, "row")
  select e ->> 'trial_id',
         nullif(e ->> 'ts', '')::timestamptz,
         e ->> 'strategy',
         coalesce((e ->> 'n_trials')::integer, 1),
         e -> 'row'
    from jsonb_array_elements(p_rows) e
  on conflict (trial_id) do nothing;
  get diagnostics v_added = row_count;
  return jsonb_build_object('received', v_n, 'added', v_added) || public.kb_helper_trial_registry_digest();
end $$;

revoke all on function public.kb_helper_trial_registry_missing(text[]) from public, anon, service_role;
revoke all on function public.kb_helper_trial_registry_digest() from public, anon, service_role;
revoke all on function public.kb_helper_trial_registry_append(jsonb) from public, anon, service_role;
grant execute on function public.kb_helper_trial_registry_missing(text[]) to authenticated;
grant execute on function public.kb_helper_trial_registry_digest() to authenticated;
grant execute on function public.kb_helper_trial_registry_append(jsonb) to authenticated;
