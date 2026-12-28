# Two-factor sign-in (TOTP)

Owner steps Dec, step 18; audit 3 hygiene ticket #892. Supabase Auth has TOTP multi-factor on since 4 Dec 2026. The
dashboard (`apps/web`) can now enrol an authenticator app and asks for its code at sign-in.

## What the dashboard does

- **Settings > Two-factor sign-in** (`apps/web/src/components/MfaCard.tsx`): *Add an authenticator app* calls
  `supabase.auth.mfa.enroll({ factorType: "totp" })` and shows the QR code and the secret key. *Turn on* sends the
  6-digit code (`mfa.challengeAndVerify`); the factor is then verified, the session becomes `aal2`, and Supabase signs
  out the account's other sessions. The card lists the account's apps; *Remove* asks once more, then
  `mfa.unenroll` and a session refresh. *Cancel* during enrolment removes the unconfirmed factor.
- **At sign-in** (`apps/web/src/main.tsx` Gate, `apps/web/src/lib/mfa.ts`): after the email link (or the app's email
  code), if the session is `aal1` and the account has a **verified** factor (next level `aal2`), the gate shows
  "Enter your code" and fetches nothing of the dashboard, not even the owner check, until the code is right. The
  decision is the same as auth-js's `mfa.getAuthenticatorAssuranceLevel()` (pinned in `src/mfa.dom.test.tsx`).
- **Not compulsory.** An account without a verified factor signs in as before (`aal1` -> `aal1`). An unfinished
  enrolment does not count. So turning MFA on cannot lock the owner out.

## The owner's click path (enrol once)

1. Open https://kaibot-zeta.vercel.app and sign in with the email link as usual.
2. Open **Run & settings**: on a phone, the **More** tab > **Run & settings**; on a computer, **Run & settings** in
   the top navigation (or go straight to https://kaibot-zeta.vercel.app/settings).
3. Scroll to **Two-factor sign-in** (above **Account**) > **Add an authenticator app**.
4. Scan the QR code with an authenticator app (1Password, Google Authenticator, Authy …), or type the key shown.
5. Type the 6-digit code the app shows into **The 6-digit code the app shows** > **Turn on**.
6. The card says "Two-factor sign-in is on" and lists the app. Other signed-in devices are signed out.
7. Check: sign out (Settings > Account > **Sign out**), sign in again with the email link: the dashboard now asks
   **Enter your code** before showing anything.

**Lost the phone?** Supabase > Authentication > Users > your account > delete the MFA factor. The next sign-in is
email-only again; enrol a new app as above. A device that already shows "Enter your code" looks at the account's
apps when it opens: with none left it renews its session once and goes on without a code (R28-APP-2).

## Make the database require aal2 (#998, migration 0061)

Done in `migrations/0061_mfa_aal2_owner_helper.sql` (#998; status in [migrations_pending.md](migrations_pending.md),
tests in `tests/test_mfa_aal2_sql.py`), as planned below; `kaibot.owner_run()` also checks `kaibot.mfa_ok()` itself, and the
restrictive policy calls `public.kb_mfa_ok()`, a definer wrapper, because `authenticated` has no USAGE on `kaibot`.
Until it is applied, the dashboard's check is the only one: a stolen email link gives an `aal1` token that the
database accepts, because no policy looks at the token's `aal` claim. The plan (as written for #997) was to refuse
`aal1` for accounts that have a verified factor:

- Every `kb_*` function is `security definer` and gates on `kaibot.is_owner()`, `kaibot.owner_run()` or
  `kaibot.is_helper()`, so RLS on the tables does not see these calls. The one place to add it is those helpers, e.g.

  ```sql
  create or replace function kaibot.mfa_ok() returns boolean
  language sql stable security definer set search_path = '' as $$
    select coalesce((select auth.jwt() ->> 'aal'), 'aal1') = 'aal2'
        or not exists (select 1 from auth.mfa_factors f
                        where f.user_id = (select auth.uid()) and f.status = 'verified');
  $$;
  revoke all on function kaibot.mfa_ok() from public, anon, authenticated;
  -- then: kaibot.is_owner() = exists(owner row) and kaibot.mfa_ok(); the same in is_helper() and owner_run().
  ```

- Any table that `authenticated` reads directly (and realtime channels) gets a **restrictive** policy with the same
  test, as in Supabase's guide ("Enforce MFA for users who have enrolled"):
  `create policy mfa_required on <table> as restrictive to authenticated using (kaibot.mfa_ok());`
- `kb_invite_check` (the only `anon` function) and the engine's `service_role` are not affected.
- Before turning it on, the dashboard must already ask for the code (this change), and the owner must have enrolled
  and signed in with it once, or the owner check answers false and the dashboard says "Not your dashboard".
- Optional, stricter: require aal2 for *everyone* (enrolment compulsory) by dropping the `not exists` branch. Only
  after every account has enrolled.
- Test with `tests/test_default_rights_sql.py`-style SQL on the scratch cluster: `set request.jwt.claims` with
  `aal1`/`aal2`, with and without a verified row in `auth.mfa_factors`.
