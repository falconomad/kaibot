#!/usr/bin/env python3
"""Compare the function bodies live in the database with the final definitions in migrations/ (#1520, #1557).

The history table proves that a migration's name was recorded, not that its text went in. Files are applied by
psql, by pasting into the SQL Editor or by an agent that sends the SQL as text, and one body already went live
different from its file (16 Dec 2026, 0085's `kaibot.rule_draft_line`, one character). This check reads every
function in `kaibot` and `public` (read-only) and compares it with the last definition the files give it, in
number order, after `drop function` statements:

  - `differs`: the live body is not the file's;
  - `missing`: a file defines it (and no later file drops it) but the database has no such function;
  - `extra`: the database has a `kaibot.*` or `public.kb_*` function no file defines.

Bodies are compared by fingerprint: md5 of the body with `/* */` and `--` comments removed and every run of
whitespace made one space (the same text transform in Python and in the SQL below, so a reformatted or re-commented
body passes and any other change does not). Functions are matched by schema, name and argument types.

Where the live side comes from (read-only either way):
  --service S   psql through the libpq service S (~/.pg_service.conf, the password in ~/.pgpass), in a read-only
                transaction, as scripts/migration_record_check.py.
  --json FILE   the answer of the query `--print-sql` prints, run by an agent with Supabase's `execute_sql` and saved
                as a file: [{"schema", "name", "args", "fingerprint"}, ...] (or {"result": [...]}).

Output: one line per difference, then `body check: N differences (M functions compared)`. Exit 0 for none, 1 for
one or more, 2 when the live functions could not be read. The record (docs/ops/migrations_pending.md) carries the
result of this check for every migration applied from 0090 on (O6-9, #1557).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
FILE_RE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

# The one normalisation, written twice: here (Python) and in LIVE_SQL (Postgres regular expressions). Block comments
# first (shortest match, across lines), then line comments, then whitespace runs; trimmed.
_BLOCK = re.compile(r"/\*.*?\*/", re.S)
_LINE = re.compile(r"--[^\n]*")
_SPACE = re.compile(r"[ \t\n\r\f\v]+")

LIVE_SQL = r"""select json_agg(json_build_object(
    'schema', n.nspname, 'name', p.proname, 'args', pg_get_function_identity_arguments(p.oid),
    'fingerprint', md5(btrim(regexp_replace(regexp_replace(regexp_replace(p.prosrc,
        '/\*.*?\*/', ' ', 'g'), '--[^\n]*', ' ', 'g'), '[ \t\n\r\f\v]+', ' ', 'g'))))
  order by n.nspname, p.proname, pg_get_function_identity_arguments(p.oid))
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname in ('kaibot', 'public') and p.prokind in ('f', 'p')"""


def normalise(body: str) -> str:
    return _SPACE.sub(" ", _LINE.sub(" ", _BLOCK.sub(" ", body))).strip()


def fingerprint(body: str) -> str:
    return hashlib.md5(normalise(body).encode()).hexdigest()


# ---------------------------------------------------------------- argument types

ALIASES = {"int": "integer", "int4": "integer", "int8": "bigint", "int2": "smallint", "bool": "boolean",
           "timestamptz": "timestamp with time zone", "timestamp": "timestamp without time zone",
           "varchar": "character varying", "float8": "double precision", "float4": "real", "decimal": "numeric",
           "timetz": "time with time zone", "time": "time without time zone"}
MULTI = ("double precision", "timestamp with time zone", "timestamp without time zone", "character varying",
         "time with time zone", "time without time zone", "bit varying")
MODES = {"in", "out", "inout", "variadic"}


def _split_top(s: str, sep: str = ",") -> list[str]:
    out, depth, cur, q = [], 0, [], False
    for ch in s:
        if ch == "'":
            q = not q
        elif not q and ch in "([":
            depth += 1
        elif not q and ch in ")]":
            depth -= 1
        if ch == sep and depth == 0 and not q:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur))
    return out


def _type_of(arg: str) -> str | None:
    """One argument as `pg_get_function_identity_arguments` gives it, reduced to its type; None for an OUT arg."""
    a = re.split(r"\s+default\s+|\s*=\s*", arg.strip(), maxsplit=1, flags=re.I)[0].strip()
    words = a.split()
    if words and words[0].lower() in MODES:
        if words[0].lower() == "out":
            return None
        words = words[1:]
    a = " ".join(words)
    low = a.lower()
    base = re.sub(r"(\[\])+$", "", low)
    if not (len(words) == 1 or base in MULTI or re.fullmatch(r"[a-z_.\"]+\s*\(.*\)", base)):
        a = " ".join(words[1:])  # the first word is the argument's name
    t = re.sub(r"\s+", " ", a.lower().replace('"', "")).strip()
    t = re.sub(r"\(\s*[0-9 ,]*\)", "", t).strip()  # typmods are not part of a function's identity
    arr = ""
    while t.endswith("[]"):
        t, arr = t[:-2].strip(), arr + "[]"
    for prefix in ("pg_catalog.", "public."):
        if t.startswith(prefix):
            t = t[len(prefix):]
    return ALIASES.get(t, t) + arr


def signature(args: str) -> str:
    return ", ".join(t for t in (_type_of(a) for a in _split_top(args)) if t is not None)


# ---------------------------------------------------------------- the files

@dataclass
class Definition:
    key: str          # schema.name(types)
    file: str
    line: int
    fingerprint: str


_TOKEN = re.compile(r"""
    (?P<line>--[^\n]*)
  | (?P<block>/\*.*?\*/)
  | (?P<dollar>\$(?P<tag>[A-Za-z_][A-Za-z_0-9]*)?\$)
  | (?P<quote>[EeUu]?'(?:[^']|'')*')
  | (?P<ident>"(?:[^"]|"")*")
  | (?P<word>[A-Za-z_][A-Za-z_0-9$]*)
  | (?P<semi>;)
  | (?P<other>.)
""", re.S | re.X)


def statements(text: str):
    """Top-level statements: (first line, tokens). A token is (kind, text); a dollar-quoted string is ('body', its
    content), so nothing inside a body or a DO block is read as a statement of its own."""
    toks: list[tuple[str, str]] = []
    start = None
    i = 0
    while i < len(text):
        m = _TOKEN.match(text, i)
        assert m is not None
        kind = m.lastgroup if m.lastgroup != "tag" else "dollar"
        if kind == "dollar":
            tag = m.group("dollar")
            end = text.find(tag, m.end())
            end = len(text) if end < 0 else end
            if start is None:
                start = text.count("\n", 0, m.start()) + 1
            toks.append(("body", text[m.end():end]))
            i = end + len(tag)
            continue
        i = m.end()
        if kind in ("line", "block") or (kind == "other" and m.group().isspace()):
            continue
        if kind == "semi":
            if toks:
                yield start, toks
            toks, start = [], None
            continue
        if start is None:
            start = text.count("\n", 0, m.start()) + 1
        toks.append((kind, m.group()))
    if toks:
        yield start, toks


def _name(toks: list[tuple[str, str]], i: int) -> tuple[str, int]:
    parts = [toks[i][1].strip('"').lower()]
    i += 1
    while i + 1 < len(toks) and toks[i][1] == ".":
        parts.append(toks[i + 1][1].strip('"').lower())
        i += 2
    name = ".".join(parts) if len(parts) > 1 else f"public.{parts[0]}"
    return name, i


def _parens(toks: list[tuple[str, str]], i: int) -> tuple[str, int]:
    """The text between the parentheses starting at toks[i] ('('), and the index after the ')'."""
    depth, out = 0, []
    while i < len(toks):
        k, t = toks[i]
        if t == "(":
            depth += 1
            if depth == 1:
                i += 1
                continue
        elif t == ")":
            depth -= 1
            if depth == 0:
                return " ".join(out).replace(" . ", ".").replace(" [ ] ", "[] ").replace(" [ ]", "[]"), i + 1
        out.append(t if k != "body" else "$$")
        i += 1
    return " ".join(out), i


def expected(folder: Path = MIGRATIONS, only: set[str] | None = None) -> dict[str, Definition]:
    """schema.name(types) -> the final definition the files give it, in number order. `only`: just these numbers."""
    out: dict[str, Definition] = {}
    for path in sorted(p for p in folder.iterdir() if FILE_RE.match(p.name)):
        if only is not None and path.name[:4] not in only:
            continue
        for line, toks in statements(path.read_text()):
            words = [t.lower() for k, t in toks[:6] if k == "word"]
            if words[:2] == ["create", "function"] or words[:4] == ["create", "or", "replace", "function"]:
                i = next(j for j, (k, t) in enumerate(toks) if k == "word" and t.lower() == "function") + 1
                name, i = _name(toks, i)
                args, i = _parens(toks, i)
                bodies = [t for k, t in toks[i:] if k == "body"]
                if not bodies:
                    continue  # a body in single quotes or `begin atomic`: none in this repo
                key = f"{name}({signature(args)})"
                out[key] = Definition(key, path.name, line, fingerprint(bodies[0]))
            elif words[:2] == ["drop", "function"]:
                i = next(j for j, (k, t) in enumerate(toks) if k == "word" and t.lower() == "function") + 1
                if i < len(toks) and toks[i][1].lower() == "if":
                    i += 2
                while i < len(toks):
                    name, i = _name(toks, i)
                    if i < len(toks) and toks[i][1] == "(":
                        args, i = _parens(toks, i)
                        out.pop(f"{name}({signature(args)})", None)
                    else:
                        for k in [k for k in out if k.startswith(name + "(")]:
                            out.pop(k)
                    if i < len(toks) and toks[i][1] == ",":
                        i += 1
                        continue
                    break
    return out


# ---------------------------------------------------------------- the database

def live_from_rows(rows: list[dict]) -> dict[str, str]:
    return {f"{r['schema']}.{r['name']}({signature(r['args'] or '')})": r["fingerprint"] for r in rows}


def rows_from_json(text: str) -> list[dict]:
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("result", data.get("rows", data))
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict) and "json_agg" in data[0]:
        data = data[0]["json_agg"]  # execute_sql's answer to LIVE_SQL as is
    if not isinstance(data, list) or not all(isinstance(r, dict) and {"schema", "name", "args", "fingerprint"}
                                             <= set(r) for r in data):
        raise ValueError("expected a list of {schema, name, args, fingerprint} rows")
    return data


def rows_from_psql(conn: list[str], timeout: float = 60) -> list[dict]:
    """psql read-only; `conn` is ["service=NAME"] (the Mac) or a scratch database's arguments (tests)."""
    env = dict(os.environ, PGOPTIONS="-c default_transaction_read_only=on")
    env.pop("PGPASSWORD", None)
    out = subprocess.run(["psql", *conn, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-c", LIVE_SQL],
                         capture_output=True, text=True, env=env, timeout=timeout, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"psql exited {out.returncode}: {out.stderr.strip()[:300]}")
    return rows_from_json(out.stdout.strip() or "[]")


def compare(files: dict[str, Definition], live: dict[str, str]) -> list[str]:
    diffs = []
    for key, d in sorted(files.items()):
        if key not in live:
            diffs.append(f"missing: {key} (defined last in {d.file}:{d.line}) is not in the database")
        elif live[key] != d.fingerprint:
            diffs.append(f"differs: {key} is not the body of {d.file}:{d.line} "
                         f"(live {live[key][:12]}, file {d.fingerprint[:12]})")
    for key in sorted(set(live) - set(files)):
        if key.startswith("kaibot.") or key.startswith("public.kb_"):
            diffs.append(f"extra: {key} is in the database but no migration defines it")
    return diffs


def check(rows: list[dict], folder: Path = MIGRATIONS, only: set[str] | None = None) -> tuple[list[str], int]:
    files = expected(folder, only)
    live = live_from_rows(rows)
    return compare(files, live), len(set(files) & set(live))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--service", help="libpq service name (password in ~/.pgpass)")
    src.add_argument("--json", type=Path, help="the answer of --print-sql's query, saved as a file")
    src.add_argument("--print-sql", action="store_true", help="print the read-only query for execute_sql")
    a = ap.parse_args(argv)
    if a.print_sql:
        print(LIVE_SQL + ";")
        return 0
    try:
        if a.service:
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", a.service):
                raise ValueError("the service must be a libpq service name, not a connection string")
            rows = rows_from_psql([f"service={a.service}"])
        else:
            rows = rows_from_json(a.json.read_text())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        print(f"body check: FAILED to read the functions: {e}")
        return 2
    diffs, n = check(rows)
    for d in diffs:
        print(d)
    print(f"body check: {len(diffs)} differences ({n} functions compared)")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
