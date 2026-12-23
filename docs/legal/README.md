# Agreements at sign-up

What an invited person sees and agrees to before the account exists (owner, 23 Dec 2026). **Drafts by an AI. A German
lawyer has to read them before they are published.** Nothing is asked of anyone until they are.
The database part and the script below arrive with migration 0121, in a later pull request.

| File | What it is | How it is used |
| --- | --- | --- |
| `statements.md` | Five plain sentences | Shown one per screen before the form. The record says "shown", never "understood" |
| `terms.md` | Terms of use | Agreed to with an empty box and "Agree and create account" |
| `privacy.md` | Privacy notice | A link. It informs, so nobody ticks a box for it |

- **Format.** `## Title`, paragraphs, and `- ` lists. Nothing else is drawn. The words in the database are the ones people
  see; editing these files changes nothing until a new version is published.
- **Placeholders.** `{{operator}}` (full name and postal address), `{{contact}}`, `{{log_period}}`, `{{backup_place}}` (where backups are kept, and with which provider),
  `{{transfer_safeguards}}`. Their values never go into this repository.
- **The texts fit people who only watch**: no pot, totals only, no stock names. Any of those, real money or a price
  needs new terms first.
- **Never write** "we are not liable for anything" (BGB 276(3), 309 no. 7), "I have read and understood" (BGB 309
  no. 12), or "by continuing you accept" for new terms (BGH XI ZR 26/20).

## Publishing (migration 0121)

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
