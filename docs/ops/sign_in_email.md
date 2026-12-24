# The sign-in e-mail and where its button leads

Supabase Auth sends it. The text is in the Supabase dashboard (Authentication > Emails), not in this repository: two
templates, **Magic Link** (sign-in) and **Confirm signup** (the first e-mail of a new account).

## What happens on a tap

| Asked for in | Opened on | Template as it was (`{{ .ConfirmationURL }}`) | Template with `/open` (below) |
|---|---|---|---|
| the phone app | that phone | the app, signed in | the app, signed in |
| the phone app | a computer | the website, asks for a new e-mail | the website, signed in |
| the website | that computer | the website, signed in | the website, signed in |
| the website on a computer | a phone | the browser, asks for a new e-mail | the app, signed in |
| the website on a phone | that phone | the website in the browser | the app, or the website |

The phone app asks with `emailRedirectTo: <website>/open?app=1`. The page `/open` (`apps/web/src/pages/OpenLink.tsx`,
`lib/openlink.ts`) passes the link to `kaibo://open` on a phone and to the website on a computer. iPhone: the browser asks
"Open in kaibo?" once per link; that question cannot be left out with a free Apple ID. Android: opens at once, or the
website when the app is not installed. The code in the e-mail works everywhere, as before.

While the browser is in front, an iPhone closes the app's connection to the server, and the first request after the return
dies in it. The app sends the link again by itself (`apps/mobile/src/patient.ts`, `steady`; first seen 23 Dec 2026).

Why the first template can't do all of it: its link signs in only in the place that asked for it (PKCE). A
`token_hash` link has no such tie. It is a one-time key valid for an hour, so `/open` never shows or stores it.

`/open` must be an allowed redirect: it is on the Site URL's own host.

## The template's link

In both templates, wherever the link stands (the button and the address written out below it), use:

```
{{ .SiteURL }}/open?token_hash={{ .TokenHash }}&type=email&via={{ .RedirectTo }}
```

Change it only after `/open` is live and the phone has an app that knows `kaibo://open`.
