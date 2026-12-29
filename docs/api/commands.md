# Commands: which run they are for (0110, #1984)

`kb_command(p_kind, p_idem, p_payload)`, owner only. For `pause`, `resume`, `flatten_and_stop` and `set_level` the page
may name the run on its screen: `p_payload.expected_run` (the run's id, a whole number). Agreed with the phone apps.

**Leave the key out when you have no run id.** Then the command is for whatever run is current, exactly as before, so
"Sell everything" can always be sent. `null`, or anything that is not a whole number, is a mistake of the page, not
"no id".

| | another run | null or unreadable |
|---|---|---|
| `resume`, `set_level` | refused, nothing queued | refused, nothing queued |
| `flatten_and_stop` | refused, nothing queued | queued, `run_checked: false`: sells the run that is current |
| `pause` | queued: pauses the run that is current | queued: pauses the run that is current |

"Sell everything" is refused only when the current run is known to be another one, never because something cannot be read.
A pause is never refused for its run: a run that goes on buying after "I pressed Pause" is the worse mistake, and a
pause sells nothing and is undone with Resume. Say it when it happened: "This paused <run>, not the one you had open".

- **Queued:** `{ queued: true, run_checked: boolean, run_changed: boolean, current_run: number | null }`. The last three
  come only when the key was sent; without them in the answer the server is older than 0110 and checked nothing.
- **Refused at once:** `error.code` `KB412`, `error.hint` `run_changed` or `run_unreadable`, `error.details` a JSON text
  `{ expected_run, current_run }`.
- **The key is taken:** a `p_idem` that already belongs to another kind, level or named run is refused with hint
  `key_used` and details `{ kind, expected_run, current_run }`, the first and second of the stored command. Nothing new was
  queued; send the press again with a new key. This also holds when `expected_run` is left out.
- **Refused later:** the engine checks again when it takes the command; the run can change in between, for example when a
  waiting new run starts first. Ask `kb_command_result(p_idem)` with the command's own key until it is not `waiting`:

```ts
export interface CommandResult {
  state: "unknown" | "waiting" | "done" | "refused" | "failed"; // unknown: no command with this key
  kind?: string;
  reason?: "run_changed" | "run_unreadable" | "other" | null;   // only when refused
  message?: string | null;      // the engine's words, for a detail line
  expected_run?: number | "none" | null; // "none": only a new run (0111, below)
  current_run?: number | null;  // the run it was carried out on, or the current one when it was refused; null also for a
                                // sale that was finished just before the engine restarted (done, run_changed false)
  run_changed?: boolean;        // a pause that paused another run
  // false: carried out without knowing which run was meant. null: not taken yet, no expected_run was sent, a level change
  // that was finished just before the engine restarted, or an engine from before 0110 took it
  run_checked?: boolean | null;
}
```

`expected_run` is the text `"none"` for a new run that was to start with no run active.

## A new main run names the run it replaces (0111, #1999)

`kb_new_run(p_amount, p_level, p_idem, p_profile, p_replaces)` and `kb_side_run_promote(p_id, p_idem, p_confirm,
p_replaces)`.

**Only for a server with 0111.** On an older one a call with `p_replaces` fails: PostgREST finds no such function (error
code `PGRST202`) and nothing is started. So an app must not send it before 0111 is applied, or it must fall back: on
exactly that code, and no other error, send the same press again without `p_replaces` (nothing is checked then).

`p_replaces` is the id of the main run on the page, or `"none"` when the page shows no main run. Leave it out
when you cannot tell: that is today's call, unchanged. `p_profile` may be null (a run without a profile).

- Another run is current, or any for `"none"`: `KB412`, hint `run_changed`, nothing queued. A named run that is
  over, with no run current, is accepted: nothing would be sold ("Sell everything", then a start).
- Another new run is still waiting to start: `KB412`, hint `run_waiting`, details `{ expected_run, current_run }`, nothing
  queued. A side run that was to be promoted stays active. Say that a start is already waiting; after it has started,
  read the new main run and ask again. Without `p_replaces` the last start wins, as today.
- Null or unreadable: `KB412`, hint `run_unreadable`. Unlike selling, starting a run is never urgent.
- Otherwise today's answer plus `run_checked: true`, `run_changed: false`, `current_run`. The engine checks again when it
  takes the command, by the same rules; ask `kb_command_result(p_idem)`. For a new run `current_run` is always the run that
  was, or was to be, replaced (null: none), never the new one.
- **A promotion the engine refuses later** (`run_changed`, `run_unreadable`, or `too_old`: it waited more than 24 hours): nothing was sold or started, and the side
  run is `active` again with its book and days as they were and a `note`. The evening job plays the sessions it missed. Until
  the engine takes the command the side run says `promoted` and keeps its place: `kb_side_run_start` counts it for "one per
  profile" (`55000`, hint `profile`) and "at most 5" (`54000`). Since 0121 the
  same holds when the command ends as `failed` or is refused with `other`, unless a run of its profile was made since.
  A side run promoted without `p_replaces` stays `promoted`.

`kb_profile_save` needs nothing new. When it queued a level change, that change names the profile's run, and the answer
has `level_command` (`"profile:"` + the save's `p_idem`, also when the save's answer was lost): ask
`kb_command_result(level_command)` whether it was applied or refused. When the newest waiting new run is this profile's
own, the change is for that new run: since 0121 its payload then has `after_new_run`, that command's `p_idem`, and the
engine refuses it when that new run was refused or failed. Since 0121 the level is queued whenever the run is not at it,
also when the settings are unchanged; when the same change waits already, `level_command` is that one's key.

## Again with the same key

The same `p_idem` with the same content gets its first answer again, read from the stored command, also when the command
itself has ended the run since. For a new run the content is also the amount, the profile and the level: other content is
refused with `key_used` (the two calls with `p_replaces`). A refusal by the engine is also a `command_rejected` event, with
`code`, `expected_run` and `current_run`.
