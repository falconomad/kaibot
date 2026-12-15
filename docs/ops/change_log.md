# The change record of production (`kaibot.change_log`, #1258)

Fourth audit, O-9: migrations, engine code changes and accounts changed production with no trail a second person
can read. Migration 0077 adds one append-only table that the database writes itself. No script, no key, and no API
role can write to it or change it. Nobody can delete from it, not even `postgres` (the table's triggers refuse
update, delete and truncate).

| kind | written when | by | example |
|---|---|---|---|
| `migration` | a history row lands in `supabase_migrations.schema_migrations` (Supabase's `apply_migration`, `supabase db push`) | trigger `kaibot_change_log` on the history table | `migration 0077_change_log applied` |
| `code` | the engine's heartbeat names another `code_sha` than the last `code` row: a release pinned by the Mac's auto-release job or by `release.sh --latest` (or a tag named by hand), a rollback, or a hand start | triggers on `kaibot.heartbeat` (`process = 'engine'`) | `engine runs rel-20261214-1@0123abcd (was rel-20261211-1@66ace2fe)` |
| `account` | an account is created or deleted in Supabase Auth (sign-up, dashboard, API) | trigger on `auth.users` | `account created <uuid>` (the id, never the email) |
| `note` | someone changes production by hand | `kaibot.change_log_add(...)`, `postgres` only | `migration 0076 applied with psql` |

Each row has `at` (the database clock), `actor` (a name set with `set kaibot.actor = '...'`, else the API role of
the request, else the database role: `postgres`, `supabase_auth_admin`, `authenticator`), a `link` when one is
known (the release tag, the commit, an issue) and a small `detail`.

## What the one who changes production does

- **A migration through Supabase's `apply_migration`**: nothing more. The history row writes the record.
- **A migration with psql** (`PGSERVICE=kaibot-prod psql -X -1 -f migrations/NNNN_x.sql`) writes no history row.
  Add one record row in the same session:
  ```sql
  set kaibot.actor = 'product';
  select kaibot.change_log_add('note', 'migration NNNN_x applied with psql',
                               'https://github.com/falconomad/kaibot/pull/<PR>');
  ```
- **A setting in a dashboard** (Supabase, Vercel, GitHub, Alpaca paper), an account deleted on purpose, a pin by
  hand: one `note` row the same way, saying what and why, with the issue's link.
- **A release**: nothing. The restarted engine's first beat writes the `code` row.

## Reading it

- The owner, on the dashboard: `public.kb_change_log(p_limit)` (owner only, newest first, at most 500 rows). The
  Health page line is Frontend's (hand-off on #1258).
- Product, read-only: `select at, kind, what, actor, link from kaibot.change_log order by id desc limit 50;`

## When a trigger cannot be put on a table

`kaibot.change_log_attach()` puts the migration trigger on Supabase's history table. If the role that applies 0077
may not do that, the file still applies. It prints a NOTICE, and `select kaibot.change_log_attach();` answers
`not permitted`. Then every migration needs the `note` row above. The same holds for the trigger on `auth.users`
(the NOTICE says so). Every trigger function catches its own errors and logs a WARNING. A change record never stops
a heartbeat, a sign-up or a migration.

## Not covered (owner steps)

Supabase Auth's own audit log (`auth.audit_log_entries`) is an Auth setting: `owner_steps_dec.md`, step 27.
Changes made in GitHub's or Vercel's settings are recorded only by those services and by a `note` row.
