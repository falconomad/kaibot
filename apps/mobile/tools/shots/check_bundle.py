#!/usr/bin/env python3
"""The app as each phone loads it (`expo export` for ios and android): it bundles, and it holds nothing that belongs to
the screenshots, the browser or the tests, no service key and no broker address.

    cd apps/mobile && python3 tools/shots/check_bundle.py [--platforms ios,android]"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

APP = pathlib.Path(__file__).resolve().parents[2]
ROOT = APP.parents[1]
# by the file's place in the repo (`place`)
FILES = {"react-native-web": r"^apps/mobile/node_modules/react-native-web/",
         "the screenshot tool": r"^apps/mobile/tools/",
         "a test or its made-up data": r"^(?!.*node_modules/).*(\.test\.tsx?$|/__tests__/|/testkit)",
         "the web app's own client": r"^apps/web/src/lib/(api|supa)\.ts$"}
# if these are not seen, the names are not read rightly and the check would pass whatever is in there
SEEN = ("apps/mobile/app/_layout.tsx", "apps/mobile/src/auth.tsx", "packages/shared/src/mfa.ts",
        "apps/web/src/lib/mfa.ts")
HERMESC = str(APP / "node_modules/hermes-compiler/hermesc" / ("osx-bin" if sys.platform == "darwin" else "linux64-bin")
              / "hermesc")
WORDS = {"a service key": r"service_role|sb_secret_", "a broker's address": r"(paper-)?api\.alpaca\.markets"}


def listed(m: dict) -> list[str]:
    """The files a source map names; Metro's may be a list of sections, each with a map of its own."""
    return [s for part in m["sections"] for s in listed(part["map"])] if "sections" in m else m["sources"]


def place(source: str) -> str:
    """Metro names a file from the app's folder, "/app/help.tsx" or "../web/src/lib/mfa.ts": its place in the repo."""
    path = pathlib.Path(os.path.normpath(APP / source.lstrip("/")))
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else source


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--platforms", default="ios,android")
    fails: list[str] = []
    env = {**os.environ, "EXPO_PUBLIC_SUPABASE_URL": "https://example.supabase.co", "EXPO_NO_TELEMETRY": "1", "CI": "1",
           "EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY": "bundle-check", "EXPO_OFFLINE": "1"}
    env.pop("EXPO_OVERRIDE_METRO_CONFIG", None)
    for platform in ap.parse_args().platforms.split(","):
        with tempfile.TemporaryDirectory(prefix="kb-bundle-") as tmp:
            cmd = ["npx", "expo", "export", "-p", platform, "--output-dir", tmp, "--no-bytecode", "--source-maps"]
            r = subprocess.run(cmd, cwd=APP, env=env, capture_output=True, text=True)
            if r.returncode:
                fails.append(f"{platform}: it does not bundle: {(r.stderr or r.stdout).strip()[:600]}")
                continue
            maps, code = list(pathlib.Path(tmp).rglob("*.map")), list(pathlib.Path(tmp).rglob("*.js"))
            sources = {place(s) for m in maps for s in listed(json.loads(m.read_text()))}
            unseen = [f for f in SEEN if f not in sources]
            if unseen or not code:
                fails.append(f"{platform}: nothing was checked: {len(code)} code files, not seen: {', '.join(unseen)}")
            for what, pattern in FILES.items():
                hit = sorted(s for s in sources if re.search(pattern, s))
                if hit:
                    fails.append(f"{platform}: {what} is in the bundle: {', '.join(hit[:3])}")
            text = "\n".join(p.read_text(errors="replace") for p in code)
            fails += [f"{platform}: {what} is in the bundle" for what, pat in WORDS.items() if re.search(pat, text)]
            # the phones' own engine takes it: its compiler reads the very bundle (it runs nothing: src/selfcheck.ts)
            for p in code:
                c = subprocess.run([HERMESC, "-emit-binary", "-O", "-w", "-out", f"{p}.hbc", str(p)],
                                   capture_output=True, text=True)
                if c.returncode:
                    fails.append(f"{platform}: Hermes does not compile it: {c.stderr.strip()[:600]}")
            print(f"{platform}: {len(sources)} files, {len(text) / 1e6:.1f} MB, and Hermes compiles it")
    print("\n".join("FAIL " + f for f in fails) or "PASS: both bundles hold the app and nothing else")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
