-- Audit 8 O8-3 (#2041): the rights of schemas kaibot and public as SQL, one statement a line (backup_local.sh writes
-- it as supabase/rights.sql.gz; the dump itself holds no grant). One read-only query; psql runs it with -At.
-- A new Supabase project gives anon, authenticated and service_role rights of its own on every new object in public,
-- so each object first loses everything these roles hold and then gets back exactly what production had. The same for
-- the default rights of objects a later migration creates (0004, 0059, 0090). Load it after the kaibot dump, as the
-- role that owns the objects (postgres). Rights of any other role are listed as a comment, never granted.
with api(r) as (values ('anon'), ('authenticated'), ('service_role')),
ns as (select oid, nspname, nspowner, nspacl from pg_namespace where nspname in ('kaibot', 'public')),
obj(ord, kind, name, owner, acl) as (
  select 1, 'schema', format('%I', nspname), nspowner, coalesce(nspacl, acldefault('n', nspowner)) from ns
  union all
  select case when c.relkind = 'S' then 3 else 2 end, case when c.relkind = 'S' then 'sequence' else 'table' end,
         format('%I.%I', ns.nspname, c.relname), c.relowner,
         coalesce(c.relacl, acldefault(case when c.relkind = 'S' then 's' else 'r' end::"char", c.relowner))
    from pg_class c join ns on ns.oid = c.relnamespace
   where c.relkind in ('r', 'p', 'v', 'm', 'f', 'S')
     and not exists (select 1 from pg_depend d where d.classid = 'pg_class'::regclass and d.objid = c.oid and d.deptype = 'e')
  union all
  select 4, 'routine', format('%I.%I(%s)', ns.nspname, p.proname, pg_get_function_identity_arguments(p.oid)), p.proowner,
         coalesce(p.proacl, acldefault('f', p.proowner))
    from pg_proc p join ns on ns.oid = p.pronamespace
   where not exists (select 1 from pg_depend d where d.classid = 'pg_proc'::regclass and d.objid = p.oid and d.deptype = 'e')
),
-- default rights of the role that owns schema kaibot: per schema, and for the whole database (scope '')
kinds(t, word) as (values ('r'::"char", 'tables'), ('S'::"char", 'sequences'), ('f'::"char", 'functions')),
own as (select nspowner as o from ns where nspname = 'kaibot'),
def(ord, kind, name, owner, acl) as (
  select 5, k.word, format(' in schema %I', ns.nspname), own.o,
         (select d.defaclacl from pg_default_acl d where d.defaclrole = own.o and d.defaclnamespace = ns.oid and d.defaclobjtype = k.t)
    from ns, kinds k, own
  union all
  select 6, k.word, '', own.o, d.defaclacl
    from own join pg_default_acl d on d.defaclrole = own.o and d.defaclnamespace = 0 join kinds k on k.t = d.defaclobjtype
),
every as (
  select ord, kind, name, owner, acl, format('%s %s', kind, name) as target, '' as pre from obj
  union all
  select ord, kind, name, owner, acl, kind, format('alter default privileges%s ', name) from def
),
got as (
  select e.ord, e.name, e.kind, e.target, e.pre, a.privilege_type as priv, a.is_grantable,
         case when a.grantee = 0 then 'public' else pg_get_userbyid(a.grantee) end as who
    from every e, aclexplode(e.acl) a where a.grantee <> e.owner
),
lines(ord, name, kind, step, line) as (
  select ord, name, kind, 1, format('%srevoke all on %s from public, anon, authenticated, service_role;', pre, target) from every
  union all
  select ord, name, kind, 2, format('%sgrant %s on %s to %I%s;', pre, string_agg(lower(priv), ', ' order by priv), target, who,
                                    case when is_grantable then ' with grant option' else '' end)
    from got where who in (select r from api) group by ord, name, kind, pre, target, who, is_grantable
  union all
  select ord, name, kind, 3, format('%sgrant %s on %s to public;', pre, string_agg(lower(priv), ', ' order by priv), target)
    from got where who = 'public' group by ord, name, kind, pre, target
  union all
  select ord, name, kind, 4, format('-- not restored: %s on %s%s to %s', string_agg(lower(priv), ', ' order by priv), target,
                                    case when pre = '' then '' else ' (default rights)' end, who)
    from got where who <> 'public' and who not in (select r from api) group by ord, name, kind, pre, target, who
)
select line from lines order by ord, name, kind, step, line
