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
  expected_run?: number | null;
  current_run?: number | null;  // the run it was carried out on, or the current one when it was refused; null also for a
                                // sale that was finished just before the engine restarted (done, run_changed false)
  run_changed?: boolean;        // a pause that paused another run
  // false: carried out without knowing which run was meant. null: not taken yet, no expected_run was sent, a level change
  // that was finished just before the engine restarted, or an engine from before 0110 took it
  run_checked?: boolean | null;
}
```

The same `p_idem` with the same content gets its first answer again, read from the stored command, also when the command
itself has ended the run since. A refusal by the engine is also a `command_rejected` event, with `code`, `expected_run` and `current_run`.
