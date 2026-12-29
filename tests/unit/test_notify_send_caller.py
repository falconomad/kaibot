"""Owner's audit, Dec 2026: supabase/functions/notify-send answers only the database. Without its secret it refuses
every call (before, it answered anyone until the secret was set). The function itself runs here, in Node, with a
stand-in `Deno` and no network."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FN = Path(__file__).resolve().parents[2] / "supabase/functions/notify-send/index.ts"
RUN = """
const [file, secret, header] = process.argv.slice(1);
const env = { SUPABASE_URL: "https://db.example", SUPABASE_SERVICE_ROLE_KEY: "k", NOTIFY_SEND_SECRET: secret };
let handler, asked = 0;
globalThis.fetch = async () => { asked += 1; throw new Error("no network"); };
globalThis.Deno = { env: { get: (k) => env[k] || undefined }, serve: (h) => { handler = h; } };
console.error = () => {};
await import(file);
const headers = header ? { "x-kaibot-notify-secret": header } : {};
const r = await handler(new Request("https://db.example/functions/v1/notify-send", { method: "POST", headers }));
console.log(JSON.stringify({ status: r.status, asked }));
"""


def node() -> str | None:
    """A Node that reads TypeScript, or None."""
    n = shutil.which("node")
    if n is None:
        return None
    x = subprocess.run([n, "--experimental-strip-types", "--version"], capture_output=True, text=True)
    return n if x.returncode == 0 else None


def call(secret: str, header: str) -> dict:
    x = subprocess.run([node(), "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", RUN, "--",
                        FN.as_uri(), secret, header], capture_output=True, text=True, timeout=60)
    assert x.returncode == 0, x.stderr
    return json.loads(x.stdout)


@pytest.mark.skipif(node() is None, reason="no Node that reads TypeScript here")
@pytest.mark.parametrize(("secret", "header", "status"), [
    ("", "", 401), ("", "anything", 401), ("  ", "", 401), ("right", "", 401), ("right", "wrong", 401),
    ("right", "right", 500)])  # 500: let in, and no push keys are set in this test
def test_only_a_call_with_the_secret_gets_in(secret, header, status):
    assert call(secret, header) == {"status": status, "asked": 0}


def test_the_code_says_so_too():
    src = FN.read_text()
    assert "if (!secret) return false;" in src and "if (!secret) return true" not in src
