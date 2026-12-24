-- 0119: a Custom rule may trade one of the owner's stock lists or stocks she picks, and says how big each buy is, when
-- sizes are brought back in line and how much of a stock's trading one buy may be (one builder; the owner, 23 Dec 2026;
-- decision 31's amendment of that day, docs/prereg/addenda/position_sizes.md).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0117 and 0014 (refused without them; 0118 is before it in number only). **Engine release first**, then this file: an older
-- engine does not refuse these settings, it trades without them and says nothing (docs/ops/migrations_pending.md, "The
-- rule builder's files").
--
-- What it changes.
-- 1) `run_profile_field`: `universe` also offers `list` and `picked`, and `universe_list_id` and `universe_symbols` are
--    read by the engine; three new settings for Custom, for every rule: `size_by`, `resize_off_pct`, `max_traded_pct`. The
--    defaults are the sizes as they were. None is a safety net.
-- 2) `kaibot.profile_stock` (new): the stocks a list may hold, the S&P 500 of 23 Dec 2026: the engine keeps daily prices
--    for its members only. A new member needs a row here (docs/ops/pit_universe.md, with its sector).
-- 3) `kaibot.run_profile_stocks` (new), called at the end of `kaibot.run_profile_check` (0103's body, one line changed): a
--    version with `universe = list` is saved with the list's stocks in `universe_symbols`. A later change or deletion of
--    the list changes no saved version and no run. A save without the stocks takes the list as it is then (the rule
--    builder); one that sends the stored stocks along keeps them (a change of the level alone). Refused in words (22023):
--    fewer than 5 stocks after the never-hold ones, or a stock that is not in `kaibot.profile_stock`.
-- 4) Trigger `run_profile_version_list_copy` (new): a version keeps the stocks that came along only when they are the
--    copy the version before it has of the same list. Every other one, also a first version, takes the list as it is (an
--    older app that chooses another list sends the old list's stocks, on every save).
-- No saved profile changes: none can have `list` or `picked` before this file. No delete, drop or truncate.
--
-- Check after applying (read-only):
--   select options from kaibot.run_profile_field where key = 'universe';                 -- {sp500,sectors,list,picked}
--   select key, default_value from kaibot.run_profile_field where ord between 70 and 72 order by ord;      -- three rows
--   select count(*) from kaibot.profile_stock;                                                              -- 500
--   select has_function_privilege('authenticated', 'kaibot.run_profile_stocks(text, jsonb)', 'execute');    -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 119 then
      raise exception '0119 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
declare body text;
begin
  if not exists (select 1 from kaibot.run_profile_field where key = 'market_come_back')
     or to_regclass('kaibot.ticker_list') is null then
    raise exception '0119 needs 0014 and 0117: apply them first';
  end if;
  select p.prosrc into body from pg_catalog.pg_proc p
   where p.oid = to_regprocedure('kaibot.run_profile_check(text, jsonb, uuid)');
  if md5(body) <> 'd7c05e530f70c4aadaa27dc3f1b9b0c6' and strpos(body, 'kaibot.run_profile_stocks') = 0 then
    raise exception '0119 replaces 0103''s kaibot.run_profile_check, and this database has another one: merge the two first';
  end if;
end
$kb_need$;

-- ---------- 1) the settings ----------
update kaibot.run_profile_field
   set options = array['sp500', 'sectors', 'list', 'picked'],
       help = 'The S&P 500 as it is each day, only chosen sectors of it, one of your lists, or stocks you pick.'
 where key = 'universe';
update kaibot.run_profile_field
   set live = true, help = 'One of your lists, with at least 5 stocks of the S&P 500. It is copied when you save: if you change the list later, save again.'
 where key = 'universe_list_id';
update kaibot.run_profile_field
   set live = true, help = 'At least 5 stocks of the S&P 500 that you pick.'
 where key = 'universe_symbols';

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('size_by', 70, 'limits', 'Size of each buy',
   'The same for each, less of jumpy stocks, or more of the best. Every limit below still counts.', null,
   'enum', array['same', 'swings', 'score'], null, null, null, null, false, false, '"swings"', false,
   array['custom'], true, false),
  ('resize_off_pct', 71, 'limits', 'Bring sizes back in line',
   'At each decision, trims what grew and adds to what shrank, once it is off by this much.', null,
   'number', null, 1, 100, 1, '%', true, false, 'null', false, array['custom'], true, false),
  ('max_traded_pct', 72, 'limits', 'Not too big for the stock',
   'One buy is at most this share of a stock''s daily trading (its average of 20 days).', null,
   'number', null, 0.1, 10, 0.1, '%', true, false, 'null', false, array['custom'], true, false)
on conflict (key) do nothing;

-- ---------- 2) the stocks a list may hold ----------
create table if not exists kaibot.profile_stock (symbol text primary key check (symbol ~ '^[A-Z]{1,5}([.][A-Z])?$'));
alter table kaibot.profile_stock enable row level security;
revoke all on table kaibot.profile_stock from public, anon, authenticated, service_role;
grant select on table kaibot.profile_stock to service_role;  -- read only, as every table since 0090
insert into kaibot.profile_stock (symbol) select unnest(array[
  'A', 'AAPL', 'ABBV', 'ABNB', 'ABT', 'ACGL', 'ACN', 'ADBE', 'ADI', 'ADM', 'ADP', 'ADSK', 'AEE', 'AEP', 'AFL',
  'AIG', 'AIZ', 'AJG', 'AKAM', 'ALB', 'ALGN', 'ALL', 'ALLE', 'AMAT', 'AMCR', 'AMD', 'AME', 'AMGN', 'AMP', 'AMT',
  'AMZN', 'ANET', 'AON', 'AOS', 'APA', 'APD', 'APH', 'APO', 'APP', 'APTV', 'ARES', 'ATO', 'AVGO', 'AVY', 'AWK',
  'AXON', 'AXP', 'AZO', 'BA', 'BAC', 'BALL', 'BAX', 'BBY', 'BDX', 'BE', 'BEN', 'BF.B', 'BG', 'BIIB', 'BKNG', 'BKR',
  'BLK', 'BMY', 'BNY', 'BR', 'BRK.B', 'BRO', 'BSX', 'BX', 'BXP', 'C', 'CAH', 'CARR', 'CASY', 'CAT', 'CB', 'CBOE',
  'CBRE', 'CCI', 'CCL', 'CDNS', 'CDW', 'CEG', 'CF', 'CFG', 'CHD', 'CHRW', 'CHTR', 'CI', 'CIEN', 'CINF', 'CL', 'CLX',
  'CMCSA', 'CME', 'CMG', 'CMI', 'CMS', 'CNC', 'CNP', 'COF', 'COHR', 'COIN', 'COO', 'COP', 'COR', 'COST', 'CPAY',
  'CPRT', 'CPT', 'CRH', 'CRL', 'CRM', 'CRWD', 'CSCO', 'CSGP', 'CSX', 'CTAS', 'CTSH', 'CVNA', 'CVS', 'CVX', 'D',
  'DAL', 'DASH', 'DD', 'DDOG', 'DE', 'DECK', 'DELL', 'DG', 'DGX', 'DHI', 'DHR', 'DIS', 'DLR', 'DLTR', 'DOC', 'DOV',
  'DOW', 'DPZ', 'DRI', 'DTE', 'DUK', 'DVA', 'DVN', 'DXCM', 'EBAY', 'ECHO', 'ECL', 'ED', 'EFX', 'EG', 'EIX', 'EL',
  'ELV', 'EME', 'EMR', 'EOG', 'EQIX', 'EQT', 'ERIE', 'ES', 'ESS', 'ETN', 'ETR', 'EVRG', 'EW', 'EXC', 'EXE', 'EXPD',
  'EXPE', 'EXR', 'F', 'FANG', 'FAST', 'FCX', 'FDS', 'FDX', 'FDXF', 'FE', 'FERG', 'FFIV', 'FICO', 'FIS', 'FISV',
  'FITB', 'FIX', 'FLEX', 'FOXA', 'FRT', 'FSLR', 'FTNT', 'FTV', 'GD', 'GDDY', 'GE', 'GEHC', 'GEN', 'GEV', 'GILD',
  'GIS', 'GL', 'GLW', 'GM', 'GNRC', 'GOOGL', 'GPC', 'GPN', 'GRMN', 'GS', 'GWW', 'HAL', 'HAS', 'HBAN', 'HCA', 'HD',
  'HIG', 'HII', 'HLT', 'HON', 'HONA', 'HOOD', 'HPE', 'HPQ', 'HRL', 'HSIC', 'HST', 'HSY', 'HUBB', 'HUM', 'HWM',
  'IBKR', 'IBM', 'ICE', 'IDXX', 'IEX', 'IFF', 'ILMN', 'INCY', 'INTC', 'INTU', 'INVH', 'IP', 'IQV', 'IR', 'IRM',
  'ISRG', 'IT', 'ITW', 'IVZ', 'J', 'JBHT', 'JBL', 'JCI', 'JKHY', 'JNJ', 'JPM', 'KDP', 'KEY', 'KEYS', 'KHC', 'KIM',
  'KKR', 'KLAC', 'KMB', 'KMI', 'KO', 'KR', 'L', 'LDOS', 'LEN', 'LH', 'LHX', 'LII', 'LIN', 'LITE', 'LLY', 'LMT',
  'LNG', 'LNT', 'LOW', 'LRCX', 'LULU', 'LUV', 'LVS', 'LYB', 'LYV', 'MA', 'MAA', 'MAR', 'MAS', 'MCD', 'MCHP', 'MCK',
  'MCO', 'MDLZ', 'MDT', 'MET', 'META', 'MGM', 'MKC', 'MLM', 'MMM', 'MNST', 'MO', 'MPC', 'MPWR', 'MRK', 'MRNA',
  'MRSH', 'MRVL', 'MS', 'MSCI', 'MSFT', 'MSI', 'MTB', 'MTD', 'MU', 'NCLH', 'NDAQ', 'NDSN', 'NEE', 'NEM', 'NFLX',
  'NI', 'NKE', 'NOC', 'NOW', 'NRG', 'NSC', 'NTAP', 'NTRS', 'NUE', 'NVDA', 'NVR', 'NWSA', 'NXPI', 'O', 'ODFL', 'OKE',
  'OKTA', 'OMC', 'ON', 'ORCL', 'ORLY', 'OTIS', 'OXY', 'P', 'PANW', 'PAYX', 'PCAR', 'PCG', 'PEG', 'PEP', 'PFE',
  'PFG', 'PG', 'PGR', 'PH', 'PHM', 'PKG', 'PLD', 'PLTR', 'PM', 'PNC', 'PNR', 'PNW', 'PODD', 'PPG', 'PPL', 'PRU',
  'PSA', 'PSX', 'PTC', 'PWR', 'PYPL', 'Q', 'QCOM', 'RCL', 'RDDT', 'REG', 'REGN', 'RF', 'RJF', 'RKT', 'RL', 'RMD',
  'ROIV', 'ROK', 'ROL', 'ROP', 'ROST', 'RSG', 'RTX', 'RVTY', 'SBAC', 'SBUX', 'SCHW', 'SHW', 'SJM', 'SKYD', 'SLB',
  'SMCI', 'SN', 'SNA', 'SNDK', 'SNPS', 'SO', 'SOLV', 'SPG', 'SPGI', 'SRE', 'STE', 'STLD', 'STT', 'STX', 'STZ', 'SW',
  'SWK', 'SWKS', 'SYF', 'SYK', 'SYY', 'T', 'TDG', 'TDY', 'TEL', 'TER', 'TFC', 'TGT', 'TJX', 'TKO', 'TMO', 'TMUS',
  'TPL', 'TPR', 'TRGP', 'TRMB', 'TROW', 'TRV', 'TSCO', 'TSLA', 'TSN', 'TT', 'TTWO', 'TWLO', 'TXN', 'TXT', 'TYL',
  'UAL', 'UBER', 'UDR', 'UHS', 'ULTA', 'UNH', 'UNP', 'UPS', 'URI', 'USB', 'V', 'VEEV', 'VICI', 'VLO', 'VLTO', 'VMC',
  'VMRK', 'VRSK', 'VRSN', 'VRT', 'VRTX', 'VST', 'VTR', 'VTRS', 'VYLR', 'VZ', 'WAB', 'WAT', 'WDAY', 'WDC', 'WEC',
  'WELL', 'WFC', 'WM', 'WMB', 'WMT', 'WRB', 'WSM', 'WST', 'WTW', 'WY', 'WYNN', 'XEL', 'XOM', 'XYL', 'XYZ', 'YUM',
  'ZBH', 'ZBRA', 'ZTS'
]) on conflict do nothing;

-- ---------- 3) the stocks are part of the saved version ----------
create or replace function kaibot.run_profile_stocks(p_kind text, p_settings jsonb) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  how text := p_settings->>'universe';
  k text := case how when 'list' then 'universe_list_id' else 'universe_symbols' end;
  got text[];
  bad text[];
begin
  if p_kind <> 'custom' or coalesce(how, '') not in ('list', 'picked') then return p_settings; end if;
  if how = 'list' and jsonb_array_length(coalesce(nullif(p_settings->'universe_symbols', 'null'), '[]')) = 0 then
    -- run_profile_check has found it among the owner's own
    select l.symbols into got from kaibot.ticker_list l where l.id = (p_settings->>'universe_list_id')::numeric;  -- 3.0 is 3, as in run_profile_check
  else
    select array_agg(x.s order by x.i) into got
      from jsonb_array_elements_text(p_settings->'universe_symbols') with ordinality x(s, i);
  end if;
  select coalesce(array_agg(s order by s), '{}') into bad from unnest(got) s
   where not exists (select 1 from kaibot.profile_stock t where t.symbol = s)
     and not coalesce(p_settings->'universe_exclude', '[]'::jsonb) ? s;
  if cardinality(bad) > 0 then
    perform kaibot.run_profile_bad(k, format('Kaibo has no daily prices for %s%s: it trades S&P 500 stocks only. Take %s off the list.',
      array_to_string(bad[1:8], ', '), case when cardinality(bad) > 8 then format(' and %s more', cardinality(bad) - 8) else '' end,
      case when cardinality(bad) = 1 then 'it' else 'them' end));
  end if;
  if (select count(*) from unnest(got) s where not coalesce(p_settings->'universe_exclude', '[]'::jsonb) ? s) < 5 then
    perform kaibot.run_profile_bad(k, 'Choose at least 5 stocks, not counting the ones it never holds.');
  end if;
  return p_settings || jsonb_build_object('universe_symbols', to_jsonb(got));
end $$;
revoke all on function kaibot.run_profile_stocks(text, jsonb) from public, anon, authenticated, service_role;

create or replace function kaibot.run_profile_check(p_kind text, p_settings jsonb, p_owner uuid) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  k text;
  v jsonb;
  f kaibot.run_profile_field;
  n numeric;
  x jsonb;
  cnt int;
  eff jsonb;
begin
  if p_kind is null or not exists (select 1 from kaibot.run_profile_kind where kind = p_kind) then
    perform kaibot.run_profile_bad('kind', 'unknown profile kind');
  end if;
  if p_settings is null or jsonb_typeof(p_settings) <> 'object' then
    perform kaibot.run_profile_bad('settings', 'the settings must be an object');
  end if;
  for k, v in select e.key, e.value from jsonb_each(p_settings) e order by e.key loop
    select * into f from kaibot.run_profile_field where key = k;
    if not found then
      perform kaibot.run_profile_bad(k, format('unknown setting %s', k));
    end if;
    if not (p_kind = any(f.kinds)) then
      perform kaibot.run_profile_bad(k, format('%s is locked in this profile', k));
    end if;
    if jsonb_typeof(v) = 'null' then
      if f.type in ('number', 'int') and f.off_ok then continue; end if;
      if f.type = 'list_id' then continue; end if;
      perform kaibot.run_profile_bad(k, format('%s cannot be empty', k));
    end if;
    if f.type = 'enum' then
      if jsonb_typeof(v) <> 'string' or not ((v #>> '{}') = any(f.options)) then
        perform kaibot.run_profile_bad(k, format('%s must be one of %s', k, array_to_string(f.options, ', ')));
      end if;
    elsif f.type = 'bool' then
      if jsonb_typeof(v) <> 'boolean' then
        perform kaibot.run_profile_bad(k, format('%s must be true or false', k));
      end if;
    elsif f.type in ('number', 'int') then
      if jsonb_typeof(v) <> 'number' then
        perform kaibot.run_profile_bad(k, format('%s must be a number', k));
      end if;
      n := (v #>> '{}')::numeric;
      if f.type = 'int' and n <> trunc(n) then
        perform kaibot.run_profile_bad(k, format('%s must be a whole number', k));
      end if;
      if n < f.min or n > f.max then
        perform kaibot.run_profile_bad(k, format('%s must be between %s and %s', k, f.min, f.max));
      end if;
    elsif f.type in ('symbols', 'sectors') then
      if jsonb_typeof(v) <> 'array' then
        perform kaibot.run_profile_bad(k, format('%s must be a list', k));
      end if;
      cnt := jsonb_array_length(v);
      if cnt < f.min or cnt > f.max then
        perform kaibot.run_profile_bad(k, format('%s takes %s to %s entries', k, f.min, f.max));
      end if;
      for x in select a.value from jsonb_array_elements(v) a loop
        if jsonb_typeof(x) <> 'string'
           or (f.type = 'symbols' and (x #>> '{}') !~ '^[A-Z]{1,5}([.][A-Z])?$')
           or (f.type = 'sectors' and not ((x #>> '{}') = any(f.options))) then
          perform kaibot.run_profile_bad(k, format('%s has an entry that is not a valid %s', k,
                                                   case when f.type = 'symbols' then 'ticker' else 'sector' end));
        end if;
      end loop;
      if (select count(distinct a.value) from jsonb_array_elements(v) a) <> cnt then
        perform kaibot.run_profile_bad(k, format('%s lists an entry twice', k));
      end if;
    elsif f.type = 'list_id' then
      if jsonb_typeof(v) <> 'number' or (v #>> '{}')::numeric <> trunc((v #>> '{}')::numeric)
         or not exists (select 1 from kaibot.ticker_list l
                         where l.id = (v #>> '{}')::numeric and l.owner = p_owner) then
        perform kaibot.run_profile_bad(k, format('%s is not one of your lists', k));
      end if;
    end if;
  end loop;
  eff := kaibot.run_profile_effective(p_kind, p_settings);
  if (eff->>'exit_top_pct')::numeric < (eff->>'enter_top_pct')::numeric then
    perform kaibot.run_profile_bad('exit_top_pct', 'Keep while in the top must be at least Buy from the top');
  end if;
  if eff->>'universe' = 'sectors' and jsonb_array_length(eff->'universe_sectors') = 0 then
    perform kaibot.run_profile_bad('universe_sectors', 'choose at least one sector');
  elsif eff->>'universe' = 'list' and jsonb_typeof(eff->'universe_list_id') <> 'number' then
    perform kaibot.run_profile_bad('universe_list_id', 'choose one of your lists');
  elsif eff->>'universe' = 'picked' and jsonb_array_length(eff->'universe_symbols') = 0 then
    perform kaibot.run_profile_bad('universe_symbols', 'pick at least one stock');
  end if;
  return kaibot.run_profile_stocks(p_kind, p_settings);  -- 0119: the stocks of a list, as they are now
end $$;
revoke all on function kaibot.run_profile_check(text, jsonb, uuid) from public, anon, authenticated, service_role;

-- ---------- 4) another list: its own stocks ----------
create or replace function kaibot.run_profile_list_copy() returns trigger
language plpgsql security definer set search_path = '' as $$
declare was jsonb;
begin
  select v.settings into was from kaibot.run_profile_version v
   where v.profile_id = new.profile_id and v.version < new.version order by v.version desc limit 1;
  -- the stocks that came along stay only when they are the version before's own copy of this same list
  if was->>'universe' is distinct from 'list'
     or (was->>'universe_list_id')::numeric is distinct from (new.settings->>'universe_list_id')::numeric
     or was->'universe_symbols' is distinct from new.settings->'universe_symbols' then
    new.settings := kaibot.run_profile_stocks('custom', new.settings - 'universe_symbols');
  end if;
  return new;
end $$;
revoke all on function kaibot.run_profile_list_copy() from public, anon, authenticated, service_role;
create or replace trigger run_profile_version_list_copy before insert on kaibot.run_profile_version
  for each row when (new.settings->>'universe' = 'list') execute function kaibot.run_profile_list_copy();

commit;
