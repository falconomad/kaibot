# Agreements at sign-up

What an invited person sees and agrees to before the account exists (owner, 23 Dec 2026). **Written by an AI and
checked clause by clause by a second one against German and EU law. No lawyer has read them**, and no text or screen may
suggest otherwise. The owner decided on 23 Dec 2026 to go without one, for invited people who watch paper money.
**Ask again before strangers, paying users or real money.** **Version 1.0 of all three texts was
published on 26 Dec 2026, 10:50 UTC**, exactly as in these files, so every new account needs the agreement.
Change a text here only together with publishing its next version.

| File | What it is | How it is used |
| --- | --- | --- |
| `statements.md` | Five plain sentences | Shown one per screen before the form. The record says "shown", never "understood" |
| `terms.md` | Terms of use | Agreed to with an empty box and "Agree and create account" |
| `privacy.md` | Privacy notice | A link. It informs, so nobody ticks a box for it |

- **Format.** `## Title`, paragraphs, and `- ` lists. Nothing else is drawn. The words in the database are the ones people
  see; editing these files changes nothing until a new version is published.
- **No name, address or email** (owner, 26 Dec 2026: "agreements can still show but without these details"). Both texts
  point to "the person who invited you", which is true because only the owner can send an invite (migration 0048), and an
  invited person already knows who that is (GDPR Art. 13 (4), 14 (5) a; proving it is the owner's part, so they must know how to
  reach the owner too, and be told if that changes). **Accepted gap:** someone who opens the sign-in page without an
  invite leaves an IP address in the logs and is not told by name who is responsible. **This does not carry strangers**: before inviting anyone who doesn't know the owner, or opening sign-up, the first section of both
  texts needs the full name, postal address and email (GDPR Art. 13 (1) a; for a business-like site DDG section 5).
  Write them as `{{operator}}` and `{{contact}}` here; the script fills them in and the values never enter this repository.
- **The texts fit people who only watch**: no pot, totals only, no stock names. Any of those, real money or a price
  needs new terms first.
- **Public.** The privacy notice is shown to anyone on the sign-in page once the terms are published. "Legal notice", the
  first section of the terms, joins it by itself once that section holds an email address (owner, 23 Dec 2026).
- **Never write** "we are not liable for anything" (BGB 276(3), 309 no. 7), "I have read and understood" (BGB 309
  no. 12), or "by continuing you accept" for new terms (BGH XI ZR 26/20).

## Before publishing: what must be true

- The notice says that Supabase sends the emails. Its built-in email reaches only the project's own team, so inviting
  people needs a mail provider set up in Supabase, and a new notice that names it first (<https://supabase.com/docs/guides/auth/auth-smtp>).
- A data-processing contract with every company the notice names (GDPR Art. 28). Supabase's comes with its terms; whether
  Vercel's covers the free plan is unclear: its contract names only Pro and Enterprise, its terms include it for all.
  Anthropic's is part of its commercial terms; none was found for a personal Claude plan.
- Vercel's terms let it use a free account's content to train AI unless that is switched off. Check that switch.
- Supabase's switch that writes audit events to `auth.audit_log_entries` stays off (the table was empty on 23 Dec 2026), or
  the notice and the clean-up must cover that table: its rows hold emails and outlive an account.
- Backups: only in iCloud Drive, encrypted, 10 days, at least the newest three (`scripts/backup_local.sh`, 24 Dec 2026), plus the 30 days
  Apple keeps deleted files (<https://support.apple.com/en-us/111763>). If
  their place or time changes, the notice changes first.
- Logs: one day on Supabase's free plan, one hour on Vercel's (read 26 Dec 2026). Another plan needs a new notice first.
- A new helper (Google Cloud, another AI assistant or mail provider) goes into the notice before the change, not after.

**Why the agreement is kept for three years.** It is the usual period in which claims expire (BGB 195, 199). It is one row per
answer, without an IP address, that nobody but the owner can read, and the only proof of what was agreed. Authorities
want a case-by-case balance, so a shorter period is easier to defend. An account that was never confirmed keeps nothing.

## Publishing (migration 0123)

`scripts/agreement_publish.py` prints one SQL statement per text; the owner runs it with the database's own role.
Order: statements, privacy, terms. **Publishing the terms switches the requirement on** for the next sign-up, and asks
every member at their next visit. The website must already have the sign-up screens; an older phone app cannot create
an account from then on.

A published text cannot be changed or deleted. To change the terms, publish the next version with `--changes`, a list of
`{"title", "before", "after"}`. Members see those, and can agree, or keep the version they had.

## What is kept

`kaibot.agreement_record`: account, email, exact text, agreed / declined / shown, sign-up or change, app, the database's
time, and when the email was confirmed. No IP address. It can be read with:

```sql
select r.email, t.doc, t.version, r.action, r.occasion, r.app, r.at, r.confirmed_at, r.account_deleted_at
  from kaibot.agreement_record r join kaibot.agreement_text t on t.id = r.text_id order by r.id;
```

`kaibot.agreement_purge()` runs daily and keeps the notice's promises on time limits.
