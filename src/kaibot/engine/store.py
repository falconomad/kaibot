"""Supabase (PostgREST) writer for schema `kaibot`, using the service_role key. Engine-side only: the key stays
in the engine's .env and never reaches the browser or the repo."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kaibot.broker import keepalive
from kaibot.engine import event_names


class StoreError(RuntimeError):
    pass


PAGE = 1000  # PostgREST on Supabase answers at most 1,000 rows a request, and does not say that it cut
MAX_PAGES = 1000


def read_all(remote, table: str, params: dict, key: tuple[str, ...]) -> list[dict]:
    """R2-ENGINE-1: every row of a read that can pass the answer limit, in the order of `key` (columns that name one
    row). Complete only when a page past the last row comes back empty (a short page is no proof: the limit may be
    lower than `PAGE`) and no row came twice (the rows moved while they were read, or the pages were not honoured);
    else StoreError: a state built on part of the rows is worse than none."""
    rows: list[dict] = []
    seen: set[tuple] = set()
    order = ",".join(f"{k}.asc" for k in key)
    for _ in range(MAX_PAGES):
        got = remote.select(table, {**params, "order": order, "limit": str(PAGE), "offset": str(len(rows))})
        if not got:
            return rows
        for r in got:
            k = tuple(str(r.get(c)) for c in key)
            if k in seen:
                raise StoreError(f"{table}: not read completely (row {'/'.join(k)} came twice); try again")
            seen.add(k)
        rows += got
    raise StoreError(f"{table}: not read completely ({len(rows)} rows and more to come)")


def default_writer() -> str:
    """E36-8 (#1592): the event chain's name for a process that does not name itself: the script and its pid."""
    return f"{Path(sys.argv[0] or 'python').stem or 'python'}:{os.getpid()}"


def no_writer_column(e: Exception) -> bool:
    """E36-8: the database has no `kaibot.event.writer` yet (migration 0097 not applied): PostgREST names it."""
    return isinstance(e, StoreError) and "writer" in str(e)


class Store:
    def __init__(self, url: str, service_key: str, writer: str | None = None):
        """`writer` (E36-8, #1592): this process's own chain in kaibot.event (migration 0097), e.g. "watchdog";
        None: `default_writer()`. The engine's journal writes its rows with no writer (engine/journal.py)."""
        self.base = f"{url}/rest/v1"
        self.writer = writer or default_writer()
        self._prev_hash: str | None = None
        self._chain_loaded = False
        self._writer_col = False
        self.h = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Accept-Profile": "kaibot",
            "Content-Profile": "kaibot",
        }

    attempts, timeout = 4, 20.0  # defaults for every call; `quick()` makes a copy that answers within seconds

    def quick(self, timeout: float = 5.0) -> Store:
        """The same store with one try and a short timeout, for reads and writes off the order path's critical
        steps (commands, configs, the heartbeat): Supabase being down must cost seconds, not 87 s (audit H2)."""
        q = object.__new__(Store)
        q.__dict__.update(self.__dict__)
        q.attempts, q.timeout = 1, timeout
        return q

    def _call(self, method: str, path: str, params: dict | None = None, body: Any = None, prefer: str | None = None,
              attempts: int | None = None, timeout: float | None = None):
        attempts = self.attempts if attempts is None else attempts
        timeout = self.timeout if timeout is None else timeout
        url = f"{self.base}/{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params, safe="(),.*:")
        h = dict(self.h)
        if prefer:
            h["Prefer"] = prefer
        data = json.dumps(body, default=_json).encode() if body is not None else None
        for attempt in range(attempts):
            try:
                req = urllib.request.Request(url, data=data, headers=h, method=method)
                with keepalive.open_url(req, timeout=timeout) as r:  # E-7 (#1196): connection kept per host
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                if e.code >= 500 and attempt < attempts - 1:
                    time.sleep(2**attempt)
                    continue
                raise StoreError(f"{method} {path} -> {e.code}: {text[:300]}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < attempts - 1:
                    time.sleep(2**attempt)
                    continue
                raise StoreError(f"{method} {path}: {e}") from None
        return None

    # ---------- generic ----------
    def insert(self, table: str, row: dict | list[dict], returning: bool = True):
        out = self._call("POST", table, body=row, prefer="return=representation" if returning else "return=minimal")
        if returning and isinstance(row, dict):
            return out[0] if out else None
        return out

    def upsert(self, table: str, row: dict | list[dict], on_conflict: str):
        return self._call(
            "POST", table, {"on_conflict": on_conflict}, body=row, prefer="resolution=merge-duplicates,return=minimal"
        )

    def update(self, table: str, match: dict, values: dict):
        params = {k: f"eq.{v}" for k, v in match.items()}
        return self._call("PATCH", table, params, body=values, prefer="return=minimal")

    def select(self, table: str, params: dict) -> list[dict]:
        return self._call("GET", table, params) or []

    def delete(self, table: str, match: dict):
        """DELETE the rows equal to `match` (every key required). Used by the news desk to remove a cluster row
        whose first item could not be written (#360); nothing on the order path deletes."""
        if not match:
            raise ValueError("delete needs a match: refusing to delete a whole table")
        params = {k: f"eq.{v}" for k, v in match.items()}
        return self._call("DELETE", table, params, prefer="return=minimal")

    def rpc(self, fn: str, args: dict) -> Any:
        """Call a kaibot.* Postgres function (service role only)."""
        return self._call("POST", f"rpc/{fn}", body=args)

    def rpc_public(self, fn: str, args: dict) -> Any:
        """Call a public.kb_* function (#1907): the dashboard's functions live in schema `public`, and PostgREST looks
        a function up only in the schema the request's profile headers name."""
        q = object.__new__(Store)
        q.__dict__.update(self.__dict__)
        q.h = {**self.h, "Accept-Profile": "public", "Content-Profile": "public"}
        return q._call("POST", f"rpc/{fn}", body=args)

    def schema_level(self) -> int | None:
        """#1145: production's highest applied migration, `public.kb_schema_level()` (0066; schema `public`, not
        `kaibot`). None: unknown (0066 not applied, or no numbered history row). Read-only, one quick try."""
        q = self.quick(10.0)
        q.h = {**self.h, "Accept-Profile": "public", "Content-Profile": "public"}
        try:
            v = q._call("POST", "rpc/kb_schema_level", body={})
        except StoreError as e:
            if "kb_schema_level" in str(e) or "PGRST202" in str(e):
                return None  # the function does not exist yet
            raise
        return int(v) if v is not None else None

    # ---------- engine lease (issue #81, migration 0013) ----------
    # Short timeouts and one retry: a lease call must answer well inside the 90 s lease, not after 4 slow tries.
    def _lease_rpc(self, fn: str, args: dict) -> Any:
        return self._call("POST", f"rpc/{fn}", body=args, attempts=2, timeout=10)

    # #562 (migration 0041): every call names the machine too; the lease matches on holder AND machine.
    def lease_acquire(self, holder: str, host: str, ttl_s: int, machine: str) -> dict:
        """Atomic compare-and-set: {acquired: true, ...} or {acquired: false, holder, host, expires_in_s, reason}.
        `p_fenced` (#477, 0042): this release renews with its epoch, so every acquire is a new fenced tenure."""
        return self._lease_rpc("engine_lease_acquire", {"p_holder": holder, "p_host": host, "p_ttl_s": ttl_s,
                                                        "p_machine": machine, "p_fenced": True})

    # M13 4.3 (#477, migration 0042): renew and release also name the tenure (`epoch`, the fencing token).
    def lease_renew(self, holder: str, ttl_s: int, machine: str, epoch: int | None = None) -> bool:
        """True if the lease is still ours (holder, machine, epoch) and was extended; False otherwise."""
        return self._lease_rpc("engine_lease_renew", {"p_holder": holder, "p_ttl_s": ttl_s, "p_machine": machine,
                                                      "p_epoch": epoch})

    def lease_release(self, holder: str, machine: str, epoch: int | None = None) -> bool:
        return self._lease_rpc("engine_lease_release", {"p_holder": holder, "p_machine": machine,
                                                        "p_epoch": epoch})

    def lease_row(self) -> dict | None:
        rows = self.select("engine_lease", {"limit": "1"})
        return rows[0] if rows else None

    # ---------- engine helpers ----------
    def heartbeat(self, process: str, detail: dict) -> None:
        self.upsert("heartbeat", {"process": process, "ts": datetime.now(UTC), "detail": detail}, "process")

    def event(self, kind: str, detail: dict, run_id: int | None = None) -> None:
        """Append to the hash-chained event log (append-only in Postgres).

        E36-8 (#1592): this process chains on its OWN writer's newest row (`self.writer`, column `writer` of
        migration 0097) and puts the writer in the hash, so two processes never fork one chain;
        engine/event_chain.verify checks each writer's chain. Without the column (0097 not applied) it writes as
        before: no writer, chained on the newest row of the table."""
        # M10 1.22 (#447): one registry of names; never stops a write here. #833: a critical event's alarm line
        first = event_names.note(kind, detail)
        if not self._chain_loaded:
            try:
                last = self.select("event", {"select": "hash", "writer": f"eq.{self.writer}", "order": "id.desc",
                                             "limit": "1"})
                self._writer_col = True
            except StoreError as e:
                if not no_writer_column(e):
                    raise
                last = self.select("event", {"select": "hash", "order": "id.desc", "limit": "1"})
                self._writer_col = False
            self._prev_hash = last[0]["hash"] if last else None
            self._chain_loaded = True
        payload = json.loads(json.dumps(detail, default=_json))
        ts = datetime.now(UTC)
        who = f"{self.writer}|" if self._writer_col else ""
        h = hashlib.sha256(
            f"{who}{self._prev_hash or ''}|{ts.isoformat()}|{kind}|{json.dumps(payload, sort_keys=True)}".encode()
        ).hexdigest()
        row = {"ts": ts, "run_id": run_id, "type": kind, "payload": payload, "prev_hash": self._prev_hash, "hash": h}
        if self._writer_col:
            row["writer"] = self.writer
        self.insert("event", row, returning=False)
        self._prev_hash = h
        if first:  # audit 2, 5.13 (#693): an unregistered name, the first time: one visible warning after it
            try:
                self.event("unregistered_event", event_names.unregistered(kind), run_id)
            except Exception:  # the event itself is written: the warning about it must never fail its caller
                event_names.log.exception("unregistered_event for %r not written", kind)

    def pending_commands(self) -> list[dict]:
        return self.select("command", {"applied_at": "is.null", "order": "id.asc"})

    def mark_applied(self, cmd_id: int, payload_update: dict | None = None) -> None:
        vals: dict = {"applied_at": datetime.now(UTC)}
        if payload_update is not None:
            vals["payload"] = payload_update
        self.update("command", {"id": cmd_id}, vals)

    def active_run(self) -> dict | None:
        rows = self.select(
            "run", {"kind": "eq.paper", "status": "in.(scheduled,running,paused)", "order": "id.desc", "limit": "1"}
        )
        return rows[0] if rows else None

    def open_trades(self, run_id: int) -> list[dict]:
        return self.select("trade", {"run_id": f"eq.{run_id}", "exit_ts": "is.null", "order": "id.asc"})

    def run_realized(self, run_id: int) -> float:
        rows = read_all(self, "daily_result", {"run_id": f"eq.{run_id}", "select": "session,pnl_reported"},
                        ("session",))
        return float(sum(float(r["pnl_reported"]) for r in rows))


def _json(o):
    if isinstance(o, datetime):
        return o.astimezone(UTC).isoformat()
    if hasattr(o, "item"):  # numpy scalars
        return o.item()
    raise TypeError(type(o))
