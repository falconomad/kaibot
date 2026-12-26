"""The owner's commands (#694, audit 2 ticket 5.14): `apply_commands` and what it runs for each kind (new run,
pause, resume, set level, flatten and stop, accept reconcile), the check of a command row before anything is done
(`run_refusal`, `_command_refusal`), a command that waits for a flat book or for the market, and the run's status.

`Commands` is a mixin of `core.Engine` and holds no state of its own: every method reads and writes the engine's
attributes as before. The methods and `run_refusal` moved from engine/core.py unchanged; core.py imports
`run_refusal` back.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from kaibot.engine.core_common import (
    COMMAND_KINDS,
    LEVEL_NAMES,
    RUN_AMOUNT_MAX_USD,
    RUN_AMOUNT_MIN_USD,
    FlattenIncomplete,
    _brief,
    _clock_ts,
    _et,
    log,
)
from kaibot.engine.ledger import split_ex_date
from kaibot.engine.orders import St, _day_over
from kaibot.engine.reconcile import ACCEPT_COMMAND


def run_refusal(amount, level, policies) -> str | None:
    """M9 1.15: why a paper run with this pot and level may not be started (None: it may). The pot is a finite
    number from RUN_AMOUNT_MIN_USD to RUN_AMOUNT_MAX_USD (the database's own constraint on `run.amount_usd`), the
    level one of the loaded profiles."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float, str)):
        return f"amount_usd is not a number: {_brief(amount)}"
    try:
        x = float(amount)
    except (ValueError, OverflowError):  # OverflowError: a whole number too large for a float (QA-Ops, #513)
        return f"amount_usd is not a number: {_brief(amount)}"
    if not math.isfinite(x) or not RUN_AMOUNT_MIN_USD <= x <= RUN_AMOUNT_MAX_USD:
        return (f"amount_usd {_brief(amount)} is outside the limits "
                f"({RUN_AMOUNT_MIN_USD:,.0f} to {RUN_AMOUNT_MAX_USD:,.0f} dollars)")
    if not isinstance(level, str) or level not in policies:
        return f"unknown level {_brief(level)}"
    return None


def profile_refusal(pl) -> str | None:
    """M38 B1 (#1905, migration 0103): a `new_run` from a profile names `profile_id` and `profile_version`, both
    whole numbers >= 1, or neither (a run without a profile). Anything else is refused before the old book is sold."""
    pid, ver = pl.get("profile_id"), pl.get("profile_version")
    if pid is None and ver is None:
        return None
    for name, v in (("profile_id", pid), ("profile_version", ver)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            return f"{name} is not a whole number >= 1: {_brief(v)}"
    return None


# #1984 (migration 0110): the commands that may name the run they mean (`expected_run` in the payload)
EXPECTED_RUN = "expected_run"
# (0111) a new_run names the run it replaces, or NO_RUN: started from a page that showed no main run
RUN_COMMANDS = ("pause", "resume", "flatten_and_stop", "set_level", "new_run")
NO_RUN = "none"
# R1-DATABASE-1: a level change saved while a new run of its profile waits is for that run: it carries that command's
# `idempotency_key`. It ends with a new run that was not made, and never changes the run that goes on instead.
AFTER_NEW_RUN = "after_new_run"
NOT_STARTED = "it was for a new run that was not started: nothing was done"
# soak of 24 Dec 2026 (seed 16091833): an error on the way (a disk that fails for one write) never closes "Flatten and
# stop": it stays pending and is carried out again on every pass (its sales are asked for once: `_nothing_to_sell`). Any
# other command that fails is closed and said; the owner sends it again, and it must never hold a flatten.
NEVER_GIVEN_UP = ("flatten_and_stop",)
# Owner's audit of Dec 2026: a command that waited longer than this before the engine first saw it (the Mac was off) is
# refused, not carried out days later on a book its owner no longer has in mind. 24 hours: a command sent in the evening
# still works for a Mac started the next day at that hour; anything older is asked again with one press. Counted only
# until the engine first sees it: a new run that waits over a weekend for the open is not refused for that wait.
COMMAND_MAX_AGE = timedelta(hours=24)
TOO_OLD = "too_old"
# The commands that add risk or change the run. Never refused for their age: `pause` (it only stops buying) and
# `flatten_and_stop` (what an old one should do is the owner's decision; it is carried out, as before).
AGING_COMMANDS = ("new_run", "resume", "set_level", ACCEPT_COMMAND)


def run_id_of(v) -> int | None:
    """A run id as a command row holds it (a whole number, or its digits), or None for anything that is not one."""
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        return None
    s = str(v)
    return int(s) if len(s) <= 18 and s.isascii() and s.isdigit() and s[0] != "0" else None


SPLIT_CREDIT_WAIT_DAYS = 10  # seed 2797242447: how long a booked split's new shares are expected at the paper venue


def sent_at(v) -> datetime | None:
    """When a command row was written (`command.ts`, the database's clock); None when that is missing or unreadable."""
    try:
        t = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return t if t.tzinfo else None


class Commands:
    # ================= commands =================
    def apply_commands(self) -> None:
        """#551: a command's failure is written on the command and never stops the engine, except a damaged journal
        entry read on the way: the command whose handling read it stays pending, no command after it runs, and
        JournalCorrupt goes to the main loop (`engine_error`, stop, exit code 4)."""
        self._journal_intact()
        seen: set[str] = set()
        held = False  # audit 6, E26-1: an older flatten command still waits in this pass
        unproved: list[dict] = []  # look too old, but the broker's clock could not confirm it in this pass
        # these, the level changes that cannot be decided in this pass, and what waits behind either (NO-1, audit loop)
        waits: list[dict] = []
        self._venue_now = None  # the broker's clock, read once in this pass (`_too_old`)
        self._new_run_last = None  # was the last new run closed in this pass made? (`_new_run_missing`)
        for c in self.store.pending_commands():
            self._journal_intact()
            seen.add(str(c.get("id")))
            kind, pl = c["kind"], c.get("payload") or {}
            refused = self._refusals_unsaved().get(str(c.get("id")))
            if refused is not None:  # refused before, Supabase did not take it: only the mark is tried again
                self._reject_command(c, *refused)
                continue
            try:
                why = self._command_refusal(kind, pl)
            except Exception as e:  # QA-Ops (#513): a row the check itself cannot read is refused, never applied,
                self._journal_intact(cause=e)
                log.exception("command %r: the check failed", kind)  # and never raises out of the tick
                why = f"the command could not be checked: {str(e)[:120]}"
            if why is not None:  # M9 1.15: refused before anything is done (a bad new_run sells nothing)
                self._reject_command(c, why)
                continue
            # on every pass: the run may have changed since the page sent it. Not for a new run that already began:
            # after a crash the run it made, or the ended old one, is no longer the run it named
            wrong = None if kind == "new_run" and EXPECTED_RUN in pl and self._cmd_began(c) else \
                self._wrong_run(kind, pl)
            if wrong is not None:
                self._reject_command(c, wrong[1], wrong[0])
                continue
            if kind == "set_level" and self._new_run_missing(pl):
                self._reject_command(c, NOT_STARTED)
                continue
            old = self._too_old(c, kind)
            if old:
                self._reject_command(c, "it waited more than 24 hours for the engine: nothing was done, send it again "
                                        "if you still want it", TOO_OLD)
                continue
            if old is None:  # neither carried out nor refused: asked again on the next pass
                if kind != ACCEPT_COMMAND:  # about the account, not the run: it keeps nothing waiting
                    unproved.append(c)
                    waits.append(c)
                continue
            if waits and kind in ("pause", "flatten_and_stop"):
                # these never wait for a doubt about an older command, and it must not undo them later
                for o in list(waits):
                    if o["kind"] in ("resume", "new_run"):
                        later = f"a later {kind.replace('_', ' ')} came: nothing was done"
                        if any(o is u for u in unproved):
                            self._reject_command(o, "it waited more than 24 hours by this machine's clock, and "
                                                    + later, TOO_OLD)
                        else:
                            self._reject_command(o, f"it waited behind an older command, and {later}")
                    elif o["kind"] == "set_level" and self._new_run_missing(o.get("payload") or {}):
                        self._reject_command(o, NOT_STARTED)
                    else:
                        continue
                    waits.remove(o)
            elif waits and kind != ACCEPT_COMMAND and not (kind == "new_run" and all(
                    AFTER_NEW_RUN in (w := o.get("payload") or {}) and w[AFTER_NEW_RUN] == c.get("idempotency_key")
                    for o in waits)):  # the owner's order is kept (never behind a level change that waits for this one)
                waits.append(c)
                continue
            rid = self._rid()  # the run it is carried out on (a flatten ends it)
            applied = False
            if held and kind != ACCEPT_COMMAND:
                # audit 6, E26-7 (#1591): the commands are applied in the owner's order. Behind one that waits (a
                # new run waiting for the old book to be sold, a flatten still selling), a later pause, resume,
                # level change or flatten waits too: applied now it would act on the run the waiting command is
                # about to end, and be lost with it. Accepting a reconcile difference is about the account, not
                # the run, and may be what lets the waiting command finish: it is not held.
                if kind == "new_run":
                    self._cmd_wait(str(c.get("id")), kind, "new run pending: an earlier flatten waits")
                continue
            if kind == "set_level" and AFTER_NEW_RUN in pl:
                missing = self._new_run_missing(pl, read=True)
                if missing is None:  # neither: asked again on the next pass, and no later command overtakes it
                    waits.append(c)
                    continue
                if missing:
                    self._reject_command(c, NOT_STARTED)
                    continue
            try:
                if kind == "new_run":
                    # close the old run's positions first (multi-day sleeves too, S80); the command waits until
                    # flat, by the checks of "Flatten and stop" (audit 6, E26-1), and behind an older flatten
                    # command that still waits (else that command, applied later, would stop the new run)
                    if self._done_before_restart(c, kind):  # E26-6: the run was made, the mark was not (asked
                        self._new_run_closed(c, True)
                        continue  # first: the new run's own book is never sold for its own command)
                    if not self._flat_for_command(c, kind):
                        held = True
                        continue
                    self._cmd_started(c, kind)
                    self._new_run(float(pl["amount_usd"]), pl["level"], pl.get("profile_id"),
                                  pl.get("profile_version"))
                elif kind == "pause" and self.run:
                    self._set_run_status("paused")
                elif kind == "resume" and self.run:
                    self._set_run_status("running")
                elif kind == "flatten_and_stop" and self.run:
                    if not self._flat_for_command(c, kind):  # M9 1.2: pending until nothing is left to sell
                        held = True
                        continue
                    self._end_run("stopped", "stopped by user")
                elif kind == ACCEPT_COMMAND and self.run:  # S78: the owner accepts the open differences
                    self._accept_reconcile(pl)
                elif kind == "set_level" and self.run and pl.get("level") in self.policies:
                    try:
                        nxt = self._next_session_date()
                    except Exception as e:  # audit 6, E26-5 (#1537): a broker read that failed is not the
                        self._journal_intact(cause=e)  # command's fault: it stays pending, tried again next pass
                        note = f"the broker's clock could not be read ({type(e).__name__}): tried again"
                        if self._cmd_note.get(str(c["id"])) != note:  # once per change, not every 10 s
                            self._cmd_note[str(c["id"])] = note
                            log.warning("command set_level (id %s) stays pending: %s: %s", c["id"], note,
                                        str(e)[:160])
                        waits.append(c)
                        continue
                    if self._done_before_restart(c, kind, nxt):  # E26-6: the segment was written, not the mark
                        continue
                    self._cmd_started(c, kind)
                    self.store.insert(
                        "segment",
                        {
                            "run_id": self.run["id"],
                            "level": pl["level"],
                            "from_session": str(nxt),
                            "policy_hash": self._policy_hash(pl["level"]),
                        },
                        returning=False,
                    )
                self._journal_intact()  # damage a handler caught itself: the command is not applied
                if kind in RUN_COMMANDS and EXPECTED_RUN in pl:  # #1984: on which run, and was it the one named
                    named, on = run_id_of(pl[EXPECTED_RUN]), run_id_of(rid)
                    checked = (kind == "new_run" and pl[EXPECTED_RUN] == NO_RUN) or (named is not None and (
                        on is not None or (rid is None and self._run_over(named) is True)))
                    pl = {**pl, "current_run": rid, "run_checked": checked,  # no run left: not another run
                          "run_changed": named is not None and on is not None and named != on}
                    self.store.mark_applied(c["id"], pl)
                else:
                    self.store.mark_applied(c["id"])
                applied = True
                self._cmd_done(str(c["id"]))
                if kind == "new_run":
                    self._new_run_closed(c, True)
                self.store.event(f"command_{kind}", pl, self._rid())
            except Exception as e:  # a bad command must never stop the engine (a damaged journal does)
                self._journal_intact(cause=e)
                log.exception("command %s failed", kind)
                if kind in NEVER_GIVEN_UP and not applied:
                    held = True
                    self._cmd_again(str(c.get("id")), kind, e)
                    continue
                self._cmd_done(str(c.get("id")))
                if kind == "new_run":  # made all the same, when only its mark or its event failed
                    self._new_run_closed(c, self._rid() is not None and self._rid() != rid)
                self.store.mark_applied(c["id"], {**pl, "error": str(e)[:200]})
                self._command_failed(c, e)
        self.sell_waiting_flattens(seen)

    def sell_waiting_flattens(self, seen: set[str] | frozenset[str] = frozenset()) -> None:
        """Audit 6, E26-3 (#1535): the sales of a waiting "Flatten and stop" go on from the local journal when its
        command cannot be read: Supabase unreachable (`pending_commands` answers none), a degraded start, or a
        lease not proved (E26-10: then no command is applied, `__main__.before_tick`). Before, the sale was tried
        only from inside the command loop, so a book half sold when Supabase went down stayed half sold until it
        came back, with entries blocked all the while.

        For every waiting `flatten_and_stop` (`command_waiting` in the journal, restored at a restart) not read
        this pass (`seen`), the flatten step runs (`_flatten_step`: sales only while the market is open). It sells
        only: the run is ended, and the command marked applied, by the command itself once it is read again (the
        block of entries stands until then). A waiting `new_run` is left to its command. Never raises, except a
        damaged journal (JournalCorrupt goes to the main loop)."""
        if not self._cmd_waiting or not self.run:
            return
        for cid in sorted(self._cmd_waiting):
            if cid in seen or self._cmd_kind.get(cid) != "flatten_and_stop":
                continue
            try:
                if self._nothing_to_sell():
                    continue
                self._flatten_step(cid, "flatten_and_stop")
            except Exception as e:
                self._journal_intact(cause=e)
                log.warning("flatten and stop (id %s): the sale without its command failed (%s): tried again", cid, e)

    def _cmd_again(self, cid: str, kind: str, e: Exception) -> None:
        """An error while "Flatten and stop" was carried out: it is tried again on the next pass, no position is
        opened until then, and the Health page says so once per error. Never raises."""
        if cid not in self._cmd_waiting:
            self._cmd_waiting[cid] = f"{kind.replace('_', ' ')} failed and is tried again"
            self._cmd_kind[cid] = kind
            self._cmd_unsaved.add(cid)  # `_cmd_wait` still has to journal it
        note = f"{type(e).__name__}: {e}"[:200]
        if self._cmd_note.get(cid) == note:
            return
        try:
            self.store.event("command_waiting", {"command_id": cid, "kind": kind, "state": "failed",
                                                 "why": f"it failed ({note})",
                                                 "action": "tried again on every pass; no position is opened until "
                                                           "it is carried out"}, self._rid())
            self._cmd_note[cid] = note  # after the write: the disk may be what failed
        except Exception:
            log.exception("command %r: its failure could not be recorded", kind)

    def _command_failed(self, c: dict, e: Exception) -> None:
        """Audit 6, E26-5 (#1537): a command closed with an error is said on the Health page, not only in a log
        line: one `command_rejected` event (warn, listed by kb_health since 0039; no migration) with `failed` and
        the error. Never raises."""
        try:
            self.store.event("command_rejected", {"command_id": c.get("id"), "kind": str(c.get("kind"))[:40],
                                                  "reason": f"the command failed: {type(e).__name__}: {e}"[:300],
                                                  "failed": True, "payload": _brief(c.get("payload"))}, self._rid())
        except Exception:
            log.exception("command %r: its failure could not be recorded", c.get("kind"))

    # Audit 6, E26-6 (#1591): a command's action and its "applied" mark are two journal entries. A crash between
    # them left the command pending, and the restart ran it again: a second new run (the first one ended as
    # "replaced by a new run"), a second segment row. `command_started` is journalled just before the action; a
    # pending command that has one, and whose action is found done, is only marked applied.
    def _cmd_started(self, c: dict, kind: str) -> None:
        self.journal.append("command_started", {"id": str(c.get("id")), "kind": kind, "run_id": self._rid(),
                                                "ts": self.now().isoformat()})

    def _cmd_began(self, c: dict) -> bool:
        """Whether this command's action was begun (`command_started`): its run was checked then."""
        cid = str(c.get("id"))
        return any(str(b.get("id")) == cid for _s, _t, _k, b in self.journal.entries(kinds=("command_started",)))

    def _done_before_restart(self, c: dict, kind: str, nxt=None) -> bool:
        """E26-6: was this pending command's action already done? Asked only when it has a `command_started`:
        - `new_run`: the ledger's `run` entry journalled after it names the run that is running now;
        - `set_level`: the run's latest segment from that session (`nxt`) has the command's level.
        Then it is marked applied (with its event) and not run again. A `command_started` without that: the action
        did not get through, so it runs (it was not applied)."""
        cid = str(c.get("id"))
        seqs = [seq for seq, _t, _k, b in self.journal.entries(kinds=("command_started",)) if str(b.get("id")) == cid]
        if not seqs or self.run is None:
            return False
        if kind == "new_run":
            made = [b for seq, _t, _k, b in self.journal.entries(kinds=("run",)) if seq > seqs[-1]]
            done = bool(made) and made[-1].get("run_id") == self.run.get("id")
        else:
            last = self.store.select("segment", {"run_id": f"eq.{self.run['id']}", "from_session": f"eq.{nxt}",
                                                 "order": "id.desc", "limit": "1"})
            done = bool(last) and last[0].get("level") == (c.get("payload") or {}).get("level")
        if not done:
            return False
        log.warning("command %s (id %s) was carried out before a restart: marked applied, not run again", kind, cid)
        self._journal_intact()
        self.store.mark_applied(c["id"])
        self._cmd_done(cid)
        self.store.event(f"command_{kind}", c.get("payload") or {}, self._rid())
        return True

    def _cmd_wait(self, cid: str, kind: str, why: str) -> None:
        """QA-Ops second key on #525: the entry block of a waiting flatten command is journalled when it starts
        (and raised as one `command_waiting` event), so that a restart keeps it. Without it, an engine that came
        back while Supabase was unreachable (`pending_commands` answers none) would open positions in a book the
        owner had told it to sell."""
        new = cid not in self._cmd_waiting or cid in self._cmd_unsaved
        self._cmd_waiting[cid] = why  # first: a disk that fails now does not lift the block
        self._cmd_kind[cid] = kind
        if new:
            self._cmd_unsaved.add(cid)
            rid = self._rid()
            self.journal.append("command_waiting", {"id": cid, "kind": kind, "why": why, "run_id": rid,
                                                    "ts": self.now().isoformat()})
            self.store.event("command_waiting", {"command_id": cid, "kind": kind, "why": why,
                                                 "action": "no position is opened until the book is flat; the "
                                                           "sales are sent while the market is open and tried "
                                                           "again on every pass"}, rid)
            self._cmd_unsaved.discard(cid)

    def _cmd_done(self, cid: str) -> None:
        self._cmd_note.pop(cid, None)
        self._cmd_unsaved.discard(cid)
        self.__dict__.get("_cmd_in_time", set()).discard(cid)
        self._cmd_aged.pop(cid, None)
        self._cmd_kind.pop(cid, None)
        self.__dict__.get("_cmd_record", {}).pop(cid, None)
        if self._cmd_waiting.pop(cid, None) is not None:
            self.journal.append("command_done", {"id": cid, "ts": self.now().isoformat()})

    def _restore_cmd_waiting(self) -> None:
        """The waiting flatten commands of the running run, from the journal (`command_waiting` without its
        `command_done`). The command itself is read again from the store; until it is, the block stands. It ends
        with the command (applied, or failed) or with the run."""
        rid = self._rid()
        waiting: dict[str, str] = {}
        kinds: dict[str, str] = {}
        if rid is not None:
            for _, _t, kind, b in self.journal.entries(kinds=("command_waiting", "command_done")):
                if kind == "command_done":
                    waiting.pop(str(b.get("id")), None)
                    kinds.pop(str(b.get("id")), None)
                elif b.get("run_id") == rid:
                    waiting[str(b.get("id"))] = str(b.get("why") or "a flatten command is pending")
                    kinds[str(b.get("id"))] = str(b.get("kind") or "")
        self._cmd_waiting, self._cmd_kind = waiting, kinds
        if waiting:
            log.warning("a flatten command was waiting before the restart (%s): no position is opened until it "
                        "is completed", ", ".join(sorted(waiting)))

    def _flat_for_command(self, c: dict, kind: str) -> bool:
        """M9 1.2 (audit R2): is the book flat, so that this `flatten_and_stop` or `new_run` can be completed?

        While it is not, the command stays pending and every loop pass (about 10 s) comes back here: the flatten is
        run again (`_exit` skips a position that has its exit order, `_flatten_md` a sleeve whose sale is out), and
        what it could not close (`FlattenIncomplete`) is tried again by the next pass instead of being written on
        the command as an error. Sales are sent only while the market is open: a DAY market order sent after the
        close would wait for the next open (`_book_end_check` avoids the same); with the clock unreadable nothing
        is sent. As long as the command waits no position is opened (`entry_block`, `_may_enter`); the block is
        kept in memory until the command is completed, so a pass that could not read the commands (Supabase
        unreachable: `pending_commands` answers none) does not lift it."""
        cid = str(c.get("id"))
        new = kind == "new_run"
        # audit 6, E26-1 (#1533): a new run ends the old run by the same test as "Flatten and stop" (open orders,
        # orders called lost, finished orders whose fills are not booked yet: #533, #591, soak of 4 Dec). Its own
        # weaker test (positions and sleeves only) ended the old run with orders working, never cancelled them,
        # and their fills were then booked into the new run.
        flat = self._nothing_to_sell()
        unchecked = None
        if flat and self.run:  # DST seed 611082: shares a merger took from the venue are booked before the run ends
            waits, unchecked = self._end_must_wait(cid, kind)
            if waits:
                return False
            flat = self._nothing_to_sell()  # the acquirer's or the renamed shares are the run's now: sold first
        if flat and (self.run or not new):  # nothing to sell: the flatten still cancels the daily path's working
            try:  # orders (#207: protective stops too), once, at any hour (it sends no sale), before the run is ended
                self.flatten_all("manual")
            except Exception as e:
                log.warning("command %s (id %s): the last flatten failed (%s): tried again", kind, cid, e)
                flat = False
        if flat:
            if unchecked is not None:
                self._say_ended_unchecked(cid, kind, *unchecked)
            return True  # the caller completes the command (`_cmd_done` lifts the block)
        self._cmd_wait(cid, kind, "new run pending: the old book is being sold" if new else "flatten and stop pending")
        self._flatten_step(cid, kind)
        return False

    def _end_must_wait(self, cid: str, kind: str) -> tuple[bool, tuple[str, str] | None]:
        """#2148: nothing is left to sell; must the run's end still wait for what a corporate action did
        (`_adopt_before_end`)? (True, reason) while it waits. (False, None): everything is booked. (False, reason):
        it waited one full session (`_record_wait_over`) and the run ends without it, with the alarm
        `run_ended_unchecked` (`_say_ended_unchecked`). A booking that failed waits and is tried again too: before,
        its error closed the command and the run went on (the owner's stop was lost)."""
        try:
            reason = self._adopt_before_end()
        except Exception as e:
            self._journal_intact(cause=e)
            log.exception("command %s (id %s): a corporate action could not be booked: tried again", kind, cid)
            reason = ("booking_failed", f"a corporate action could not be booked: {type(e).__name__}: {e}"[:200])
        if reason is None:
            return False, None
        if self._record_wait_over(cid):
            return False, reason
        self._cmd_record_wait(cid, kind, *reason)
        return True, reason

    def _record_waits(self, cid: str) -> dict[str, datetime]:
        """state -> when this command first waited in it, for the waits after the sale (`_cmd_record_wait`). From the
        journal once a process, so that a restart neither starts the limit again nor says it again."""
        cache = self.__dict__.setdefault("_cmd_record", {})
        if cid not in cache:
            cache[cid] = {}
            for _, _t, _k, b in self.journal.entries(kinds=("command_waiting",)):
                if str(b.get("id")) == cid and b.get("state") and b.get("run_id") == self._rid():
                    cache[cid].setdefault(str(b["state"]), datetime.fromisoformat(str(b["ts"])))
        return cache[cid]

    def _record_wait_over(self, cid: str) -> bool:
        """One full session of waiting has gone by since the command first waited for the corporate actions: the
        shares of the sessions that passed since then add up to one (from 09:31, until 09:31 of the next session;
        from before the open, until that close). By the local NYSE calendar (a broker that is down must not make the
        wait endless); outside its years, five days."""
        waits = self._record_waits(cid)
        if not waits:
            return False
        from kaibot.engine.live_daily import local_hours

        since, now = min(waits.values()), self.now()
        if now - since >= timedelta(days=5):  # longer than any closure of the exchange
            return True
        day, waited = since.astimezone(_et()).date(), 0.0
        while day <= now.astimezone(_et()).date():
            hours = local_hours(day)
            if hours is not None:
                span = (min(now, hours[0] + timedelta(minutes=hours[1])) - max(since, hours[0])).total_seconds()
                waited += max(span, 0.0) / (hours[1] * 60)
            day += timedelta(days=1)
        return waited >= 1.0

    def _cmd_record_wait(self, cid: str, kind: str, state: str, why: str) -> None:
        """The command waits although nothing is left to sell: its real reason, once per state (journalled, one
        `command_waiting` event with `state`), also when it already waited for the sale."""
        self._cmd_waiting[cid] = why
        self._cmd_kind[cid] = kind
        waits = self._record_waits(cid)
        if state in waits:
            return
        now, rid = self.now(), self._rid()
        self.journal.append("command_waiting", {"id": cid, "kind": kind, "why": why, "run_id": rid, "state": state,
                                                "ts": now.isoformat()})
        waits[state] = now
        log.warning("command %s (id %s): nothing is left to sell, the run's end waits: %s", kind, cid, why)
        self.store.event("command_waiting", {
            "command_id": cid, "kind": kind, "state": state, "why": why,
            "action": f"nothing is left to sell; tried again every {self.LATE_RETRY_MIN} minutes, and the run ends "
                      "after one full session at the latest"}, rid)

    def _say_ended_unchecked(self, cid: str, kind: str, state: str, why: str) -> None:
        """The critical alarm of a run that ends without its corporate actions looked at or booked. Never raises: it
        must not keep the run from ending."""
        try:
            b = self.ledger.book(self._rid())
            left = {s: round(q, 6) for s, q in b.qty_by_symbol().items() if q > 1e-9} if b is not None else {}
            self.store.event("run_ended_unchecked", {
                "why": why, "action": "the run's books may differ from the broker: compare the shares and the cash in "
                                      "the Alpaca paper account with the run, and sell there what is left of it",
                "state": state, "kind": kind, "ledger_shares": left,
                "command_id": cid}, self._rid())
        except Exception:
            log.exception("run end (%s): the alarm run_ended_unchecked could not be written (%s)", kind, why)

    def _flatten_step(self, cid: str, kind: str) -> None:
        """One pass of a waiting command's sales (`_flat_for_command`, and `sell_waiting_flattens` while the
        command cannot be read): sent only while the market is open; what is left is tried again next pass."""
        note = "the market is closed (or its clock could not be read): the sales wait for the open"
        if self._market_open_now():
            note = "sales sent, waiting for their fills"
            try:
                self.flatten_all("manual")
            except FlattenIncomplete as e:
                note = str(e)[:300]
            except Exception as e:  # nothing here may lose the command
                note = f"flatten failed: {type(e).__name__}: {e}"[:300]
        self._cmd_unbooked_aged(cid, kind)
        if self._cmd_note.get(cid) != note:  # once per change, not every 10 s
            self._cmd_note[cid] = note
            log.warning("command %s (id %s) stays pending: %s", kind, cid, note)

    def _nothing_to_sell(self) -> bool:
        """For "Flatten and stop": no intraday position, no multi-day sale still to book, and no multi-day sleeve
        the venue still holds shares of. A sleeve the venue holds nothing of (a ledger/broker difference, which
        `_flatten_md` does not sell either) does not keep the run from ending; an unreadable venue does.

        #533: the ledger alone does not know every share of the run. Its daily path's order manager also must show
        (`_om_unsettled`) no order still open (working, unconfirmed, or being cancelled: it can still fill, and once
        the run is ended no sync sends its cancel again or books its fill), and no finished order whose filled shares
        the ledger has not booked yet while the venue holds more of that symbol than the ledger (those shares are
        sold once the fill is booked; a fill that is never reported is the owner's to book, #529).

        Soak of 4 Dec 2026 (run 47377580681, seeds 797402129, 797402385, 797402715, 797402814): unbooked shares of
        a BUY keep the run also when the venue no longer holds them (`_om_unbooked_buy`). A fail-safe (the watchdog
        at the close) sold them meanwhile, and since audit 3 E-7 (#855) that sale is booked only once the ledger
        holds its shares, that is after the buy's late activity is booked. The run used to end at once: no sync
        read either fill again, the ended run's ledger missed both for good (its cash short by the difference, under
        the reconciliation's tolerance, so no check saw it either). It waits as an unbooked buy the venue holds does,
        with the same bound (`_cmd_unbooked_aged`: from the order's next day the owner books or writes off, #529).

        #591: a finished SALE of the run whose fill is not booked yet keeps the run too (`_om_unbooked_sale`). The
        venue holds less than the ledger then, so the check below passed it, and once the run is ended no sync
        books that fill: the ended run's ledger kept the sold shares and missed the proceeds for good. It waits as
        an unbooked buy does, with the same bound (`_cmd_unbooked_aged`: from the order's next day the owner books
        or writes off the fill, #529)."""
        if self.pos or self._md_exits:
            return False
        symbols = {k[1] for k in self._md_sleeves()}
        unsettled = self._om_unsettled()
        if unsettled is None:
            return False
        open_orders, unbooked = unsettled
        if open_orders or self._om_unbooked_sale() or self._om_unbooked_buy():
            return False
        if not symbols and not unbooked:
            return True
        try:
            have = self.broker.positions()
        except Exception as e:
            log.warning("flatten and stop: the broker's positions could not be read (%s): not ended yet", e)
            return False
        if not all(float((have.get(s) or {}).get("qty") or 0) <= 0 for s in symbols):
            return False
        if self._split_credit_due(symbols, have):  # seed 2797242447: support's correction is still to come
            return False
        rid = self._rid()
        b = self.ledger.book(rid) if rid is not None else None
        booked = b.qty_by_symbol() if b is not None else {}
        return all(float((have.get(s) or {}).get("qty") or 0) <= float(booked.get(s, 0.0)) + 1e-9 for s in unbooked)

    def _split_credit_due(self, symbols, have: Mapping) -> set[str]:
        """Seed 2797242447 (the #1179 group): the sleeves whose shares the venue does not hold yet because Alpaca's
        paper venue has not applied a split the run booked (ex-date in the last `SPLIT_CREDIT_WAIT_DAYS` days):
        support's correction credits them later, and a run ended before that never sells them. "Flatten and stop"
        waits for them (entries stay blocked); the flatten sells them once the venue shows them. Never raises."""
        try:
            rid = self._rid()
            b = self.ledger.book(rid) if rid is not None else None
            booked = b.qty_by_symbol() if b is not None else {}
            short = {s for s in symbols if float((have.get(s) or {}).get("qty") or 0) + 1e-9 < float(booked.get(s, 0))}
            if not short:
                return set()
            since = str((self.now().astimezone(_et()) - timedelta(days=SPLIT_CREDIT_WAIT_DAYS)).date())
            due = {str(x.get("symbol")) for _, _, _, x in self.journal.entries(kinds=("split",))
                   if x.get("run_id") == rid and split_ex_date(x) >= since} & short
        except Exception as e:
            log.warning("flatten and stop: the paper split check failed (%s): not waited for", e)
            return set()
        if due and getattr(self, "_split_due_said", None) != due:
            self._split_due_said = due
            log.warning("flatten and stop waits for the paper venue's split correction of %s: the ledger's new shares "
                        "are not at the venue yet; they are sold when support credits them", sorted(due))
        return due

    def _cmd_unbooked_aged(self, cid: str, kind: str) -> None:
        """QA-Ops on #544: the bound of a command's wait for an unbooked fill (#533), as #524 bounds a sale's. Its
        activity is expected within the order's New York day; from the next day on it may never come. The command
        does not end the run then (the shares would stay at the venue with no sleeve, no stop and no sync: #533
        itself), it stays pending with entries blocked, and one more `command_waiting` event (with `aged`; an ERROR
        log line; no migration: kb_health lists the kind since 0039) names the orders and the owner's action
        (book or write off the fill, #529). Raised again when the set of aged orders changes; cleared with the
        command. Never raises."""
        try:
            om = getattr(self.daily, "om", None) if self.daily is not None else None
            rid = self._rid()
            if om is None or rid is None or om.run_id != rid:
                return
            now = self.now()
            aged = sorted((r for r in list(om.settling.values()) if _day_over(r, now)), key=lambda r: r.coid)
            key = tuple(r.coid for r in aged)
            if self._cmd_aged.get(cid, ()) == key:
                return
            self._cmd_aged[cid] = key
            if not aged:
                return
            orders = [{"coid": r.coid, "symbol": r.symbol, "side": r.side, "unbooked": round(r.cum - r.booked, 6),
                       "session": r.session} for r in aged]
            log.error("command %s (id %s): fills of an earlier day are still not booked (%s): the command waits "
                      "until the owner books or writes them off", kind, cid, ", ".join(x["coid"] for x in orders))
            self.store.event("command_waiting", {  # a kind the Health page already shows (kb_health, 0039)
                "command_id": cid, "kind": kind, "why": "a fill of an earlier day was never booked", "aged": orders,
                "action": "the venue reported these fills but their account activity never arrived: the command "
                          "stays pending (no position is opened) until the owner books or writes off the fill "
                          "(issue #529); the run is not ended with the shares at the venue"}, rid)
        except Exception as e:  # an alarm must never lose the command
            log.warning("command %s (id %s): the aged-fill check failed (%s)", kind, cid, e)

    def _om_unbooked_sale(self) -> bool:
        """#591: does the run's daily-path order manager hold a finished sale whose filled shares are not booked
        yet? True also when it cannot be read (never end a run on a read that failed)."""
        om = getattr(self.daily, "om", None) if self.daily is not None else None
        rid = self._rid()
        if om is None or rid is None or om.run_id != rid:
            return False
        try:
            return any(r.side == "sell" for r in list(om.settling.values()))
        except Exception as e:
            log.warning("flatten and stop: the order manager could not be read (%s): not ended yet", e)
            return True

    def _om_unbooked_buy(self) -> bool:
        """Soak of 4 Dec 2026: does the run's daily-path order manager hold a finished BUY whose filled shares are
        not booked yet, whatever the venue holds now (a fail-safe may have sold them)? True also when it cannot be
        read (never end a run on a read that failed)."""
        om = getattr(self.daily, "om", None) if self.daily is not None else None
        rid = self._rid()
        if om is None or rid is None or om.run_id != rid:
            return False
        try:
            return any(r.side == "buy" for r in list(om.settling.values()))
        except Exception as e:
            log.warning("flatten and stop: the order manager could not be read (%s): not ended yet", e)
            return True

    def _om_unsettled(self) -> tuple[list[str], set[str]] | None:
        """#533: (client ids of the run's open non-stop orders, symbols of its finished orders with fills not booked
        yet) in the daily path's order manager; ([], set()) without one, None when it cannot be read."""
        om = getattr(self.daily, "om", None) if self.daily is not None else None
        rid = self._rid()
        if om is None or rid is None or om.run_id != rid:
            return [], set()
        try:
            open_orders = [r.coid for r in om.working() if r.purpose != "stop"]
            # QA-Ops on #544 with #535: an order called lost ("rejected", reason "lost: ...") is a guess, and the
            # venue may still fill it; its day order can trade only on its own New York day, so until that day is
            # over it keeps the run as an open order does (else the run ends and a late fill, adopted or foreign,
            # is left at the venue: the hole of #533 again)
            now = self.now()
            open_orders += [r.coid for r in list(getattr(om, "orders", {}).values())
                            if r.state is St.REJECTED and str(r.reason or "").startswith("lost")
                            and r.purpose != "stop" and not _day_over(r, now)]
            unbooked = {r.symbol for r in list(om.settling.values())}
        except Exception as e:  # never end a run on a read that failed
            log.warning("flatten and stop: the order manager could not be read (%s): not ended yet", e)
            return None
        return open_orders, unbooked

    def _market_open_now(self) -> bool:
        """The broker's clock, for a command's sales. A "closed" answer is kept for 30 s (a pending command asks on
        every loop pass, all weekend); an "open" one is never kept, so no sale follows the close by a stale read."""
        now = self.now()
        if self._closed_seen is not None and timedelta(0) <= now - self._closed_seen < timedelta(seconds=30):
            return False
        try:
            is_open = bool(self.broker.clock()["is_open"])
        except Exception as e:
            log.warning("the broker's clock could not be read (%s): no sale is sent", e)
            return False
        self._closed_seen = None if is_open else now
        return is_open
    def _command_refusal(self, kind, pl) -> str | None:
        """M9 1.15 (audit S1): why this command row is not applied (None: it is). The command table is written with
        the service-role key by more than the dashboard's RPC, so the engine checks the row itself: the kind against
        COMMAND_KINDS, and a `new_run`'s pot and level (`run_refusal`) BEFORE the old run's book is sold."""
        if not isinstance(kind, str) or kind not in COMMAND_KINDS:
            return "unknown command kind"
        if not isinstance(pl, Mapping):
            return "the payload is not an object"
        if kind == "new_run":
            return run_refusal(pl.get("amount_usd"), pl.get("level"), self.policies) or profile_refusal(pl)
        return None

    def _too_old(self, c: dict, kind: str) -> bool | None:
        """Did this command wait longer than COMMAND_MAX_AGE before the engine first saw it? None: it looks so, but
        cannot be confirmed now (the command stays pending).

        The row's time is the database's and this machine's clock may be wrong, so a command is too old only when the
        broker's clock says so too: a fast clock here never refuses a fresh command. The broker is asked only for one
        that looks too old. Never too old: a row without a readable time, a command seen in time by this process, one
        that is waiting (`command_waiting`, kept over a restart) or was begun (`command_started`)."""
        cid = str(c.get("id"))
        in_time = self.__dict__.setdefault("_cmd_in_time", set())
        if kind not in AGING_COMMANDS or cid in in_time or cid in self._cmd_waiting:
            return False
        sent = sent_at(c.get("ts"))
        if sent is None or self.now() - sent <= COMMAND_MAX_AGE:
            in_time.add(cid)
            return False
        if self._cmd_began(c):
            return False
        if self._venue_now is None:  # once a pass, a failure included: many old commands never add up time-outs
            self._venue_now = (None,)
            try:
                self._venue_now = (_clock_ts(self.broker.clock().get("timestamp")),)
            except Exception as e:
                self._journal_intact(cause=e)
                log.warning("command %s: the broker's clock could not be read (%s)", kind, str(e)[:160])
        venue, = self._venue_now
        if venue is None:
            note = "it looks more than 24 hours old, and the broker's clock cannot confirm it: tried again"
            if self._cmd_note.get(cid) != note:  # once per change, not every 10 s
                self._cmd_note[cid] = note
                log.warning("command %s (id %s) stays pending: %s", kind, cid, note)
            return None
        if venue - sent <= COMMAND_MAX_AGE:
            in_time.add(cid)
            return False
        return True

    def _wrong_run(self, kind, pl: Mapping) -> tuple[str, str] | None:
        """#1984: (code, words) when this command names a run (`expected_run`) that is not the current one, else None.
        Without the key: never (a page from before 0110). For resume and the level change a null or unreadable id is
        refused, never taken for a match.

        - `pause` is never refused for another run: buying on after the owner pressed Pause is the worse mistake; a
          pause sells nothing and Resume undoes it. It is said (`run_changed`). Only with no run at all is there
          nothing to pause, and that is said as a refusal.
        - `flatten_and_stop` is refused only when the current run is KNOWN to be another one (Product, 22 Dec 2026):
          with an id that cannot be read it is carried out, and said (`run_checked: false`).
        - `new_run` names the run it replaces, or NO_RUN. With no run left and the named one over it goes on ("Sell
          everything", then a start): nothing is sold that was not meant.
        - `flatten_and_stop` with no run left, whose own run is over: that is what was asked for (a crash between the
          run's end and the command's mark), so it is done, not refused. Nor is it refused when that run's row cannot
          be read (QA-Ops on #1987): the stocks may have been sold; it is said as not checked."""
        if kind not in RUN_COMMANDS or EXPECTED_RUN not in pl:
            return None
        named = run_id_of(pl[EXPECTED_RUN])
        if kind == "pause":
            return None if self.run else ("run_changed", "no run is active: nothing was paused")
        if kind == "new_run" and pl[EXPECTED_RUN] == NO_RUN:
            return None if not self.run else (
                "run_changed", f"it was to start with no run active, run {self._rid()} is current: nothing was done")
        if named is None:
            return None if kind == "flatten_and_stop" else \
                ("run_unreadable", "the run this command is meant for cannot be read: nothing was done")
        cur = run_id_of((self.run or {}).get("id"))
        if self.run and cur is None:
            return None if kind == "flatten_and_stop" else \
                ("run_unreadable", "the current run's id cannot be read: nothing was done")
        if cur == named:
            return None
        if kind in ("flatten_and_stop", "new_run") and not self.run:
            over = self._run_over(named)
            if over or (over is None and kind == "flatten_and_stop"):
                return None
            if over is None:
                return "run_unreadable", f"run {named}, which it was to replace, cannot be read: nothing was done"
        return "run_changed", (f"it was meant for run {named}, the current run is {cur if cur else 'none'}: "
                               "nothing was done")

    def _run_over(self, rid: int) -> bool | None:
        """Whether this run has ended or was stopped; None when its row cannot be read."""
        try:
            rows = self.store.select("run", {"id": f"eq.{rid}"})
        except Exception as e:
            self._journal_intact(cause=e)
            log.warning("run %s could not be read (%s)", rid, str(e)[:120])
            return None
        return bool(rows) and rows[0].get("status") in ("ended", "stopped")

    def _new_run_closed(self, c: Mapping, made: bool) -> None:
        """R1-DATABASE-1: a `new_run` command was closed now, with its run made or not. Kept for the process by the
        command's key: the row in Supabase may not say so yet."""
        self._new_run_last = made
        self.__dict__.setdefault("_new_runs_made", {})[str(c.get("idempotency_key"))] = made

    def _new_run_missing(self, pl: Mapping, read: bool = False) -> bool | None:
        """R1-DATABASE-1: was this level change for a new run that was not made (refused, failed, or unknown)?

        With AFTER_NEW_RUN: that command, as closed by this process, else (`read`) by its row. None: not known yet
        (the row cannot be read, or does not show the end this engine gave it before a restart): it stays pending.
        Without it (a database before that key) and with no EXPECTED_RUN: the last new run closed in this pass
        decides, as kb_profile_save names no run exactly when the change is for a waiting new run."""
        if AFTER_NEW_RUN not in pl:
            return EXPECTED_RUN not in pl and self._new_run_last is False
        key = pl[AFTER_NEW_RUN]
        made = self.__dict__.get("_new_runs_made", {}).get(str(key))
        if made is not None or not read:
            return made is False
        if not isinstance(key, str) or not key:
            return True
        try:
            rows = self.store.select("command", {"idempotency_key": f"eq.{key}", "kind": "eq.new_run"})
        except Exception as e:
            self._journal_intact(cause=e)
            log.warning("command set_level stays pending: its new run could not be read (%s)", str(e)[:160])
            return None
        if not rows:
            return True
        if rows[0].get("applied_at") is None:
            return None
        end = rows[0].get("payload")
        return not isinstance(end, Mapping) or "refused" in end or "error" in end

    def _refusals_unsaved(self) -> dict[str, tuple[str, str]]:
        """id -> (why, code) of the refused commands whose mark could not be written. Such a row is still pending; what
        refused it may look different on the next pass, and by then a later command (a pause) was carried out: a refused
        command is never applied. From the journal once a process, so that a restart keeps it."""
        if "_cmd_refused" not in self.__dict__:
            self._cmd_refused = {str(b.get("id")): (str(b.get("why")), str(b.get("code"))) for _s, _t, _k, b
                                 in self.journal.entries(kinds=("command_refused",))}
        return self._cmd_refused

    def _reject_command(self, c: dict, why: str, code: str = "other") -> None:
        """A refused command: marked applied with the reason (it is never looked at again) and one
        `command_rejected` event. The event's type never carries the row's own kind. `code` (#1984): the reason's
        name for the page (`kb_command_result`); a block a waiting command had put on buys ends with it."""
        kind, pl = c.get("kind"), c.get("payload")
        log.error("command %r (id %s) rejected: %s", kind, c.get("id"), why)
        if kind == "new_run":
            self._new_run_closed(c, False)
        try:
            run = {} if code == "other" else {"current_run": self._rid()}
            try:
                self.store.mark_applied(c["id"], {**(pl if isinstance(pl, Mapping) else {}), "error": why[:200],
                                                  "refused": code, **run})
            except Exception:
                unsaved, cid = self._refusals_unsaved(), str(c.get("id"))
                if cid not in unsaved:
                    unsaved[cid] = (why, code)  # first: a disk that fails now does not lift it
                    self.journal.append("command_refused", {"id": cid, "kind": str(kind)[:40], "why": why[:200],
                                                            "code": code, "ts": self.now().isoformat()})
                raise
            self._cmd_done(str(c.get("id")))
            self.store.event("command_rejected", {
                "command_id": c.get("id"), "kind": str(kind)[:40], "reason": why, "payload": _brief(pl),
                **({"code": code, **run} if run else {}),
                **({EXPECTED_RUN: _brief(pl[EXPECTED_RUN]) if run_id_of(pl[EXPECTED_RUN]) is None
                    else run_id_of(pl[EXPECTED_RUN])} if run and EXPECTED_RUN in pl else {})}, self._rid())
        except Exception:  # a bad command must never stop the engine
            log.exception("command %r: the rejection could not be recorded", kind)

    def _new_run(self, amount: float, level: str, profile_id: int | None = None,
                 profile_version: int | None = None) -> None:
        why = run_refusal(amount, level, self.policies)  # M9 1.15: never a run outside the limits, whoever calls
        why = why or profile_refusal({"profile_id": profile_id, "profile_version": profile_version})
        if why is not None:
            raise ValueError(why)
        # M38 B1 (#1905): the run names its profile (0103's columns), written only when the command named one
        prof = {} if profile_id is None else {"profile_id": profile_id, "profile_version": profile_version}
        if self.run:
            self._end_run("ended", "replaced by a new run")
        run = self.store.insert(
            "run",
            {
                "amount_usd": amount,
                "status": "scheduled",
                "kind": "paper",
                "level": level,
                "label": f"Paper · {LEVEL_NAMES[level]} · ${amount:,.0f}",
                "peak_equity": amount,
                **prof,
            },
        )
        self.store.insert(
            "segment",
            {
                "run_id": run["id"],
                "level": level,
                "from_session": str(self.now().astimezone(_et()).date()),  # #1590 E16-8: New York date
                "policy_hash": self._policy_hash(level),
            },
            returning=False,
        )
        self.run, self.peak = run, amount
        self._book("run", {"run_id": run["id"], "amount": amount, "broker_cash0": self._broker_cash(),
                           "started": self.now().astimezone(UTC).isoformat()})
        self.day = None  # if a session is in progress, the new run starts trading at the next 5-minute check

    def _set_run_status(self, status: str, reason: str | None = None) -> None:
        vals = {"status": status}
        if reason:
            vals["end_reason"] = reason
        self.store.update("run", {"id": self.run["id"]}, vals)
        self.run = {**self.run, **vals}

    def _end_run(self, status: str, reason: str) -> None:
        self._set_run_status(status, reason)
        self.store.update("run", {"id": self.run["id"]}, {"ended_on": str(self.now().astimezone(_et()).date())})
        self.run = None
