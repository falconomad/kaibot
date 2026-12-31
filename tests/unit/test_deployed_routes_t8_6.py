"""Audit 8, T8-6: scripts/check_deployed_routes.py asks the deployed site's routes after each deployment."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_deployed_routes", ROOT / "scripts/check_deployed_routes.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
WF = yaml.safe_load((ROOT / ".github/workflows/deployed-routes.yml").read_text())


def play(over, tries=3):
    asked = []

    def ask(url):
        path = url.removeprefix(m.BASE)
        asked.append(path)
        v = over.get(path, m.ROUTES[path])
        return v.pop(0) if isinstance(v, list) else v

    code, lines = m.check(m.BASE, ask, lambda s: None, tries)
    return code, "\n".join(lines), asked


def test_every_route_of_the_site_is_asked_once_and_no_other():
    files = {p.stem for p in (ROOT / "apps/web/api").glob("*.ts") if not p.name.startswith("_")}
    asked = {re.sub(r"\?.*", "", p).removeprefix("/api/") for p in m.ROUTES if p != "/"}
    assert asked == files
    code, text, paths = play({})
    assert code == 0 and paths == list(m.ROUTES) and "WRONG" not in text


@pytest.mark.parametrize("got, code, says", [
    (500, 1, "WRONG: `/api/logo` answered 500, expected 400"),  # 22 Dec 2026
    (404, 1, "WRONG"), (200, 1, "WRONG"),  # the route is missing (the page answers instead)
    ([500, 400], 0, "ok: `/api/logo`"),  # the old version answered once more
    (403, 2, "not asked"), (0, 2, "answered nothing")])
def test_what_an_answer_means(got, code, says):
    c, text, _ = play({"/api/logo": got})
    assert c == code and says in text, text


def test_a_broken_route_counts_more_than_one_that_could_not_be_asked():
    assert play({"/api/logo": 500, "/api/marks": 403})[0] == 1


def test_it_runs_for_a_finished_deployment_of_main_only():
    on = WF.get(True, WF.get("on"))
    assert on["push"] == {"branches": ["main"], "paths": ["apps/web/**"]} and "status" not in on  # T9-5
    wait, ask = WF["jobs"]["ask"]["steps"][1:]
    assert "success Deployment has completed" in wait["run"] and "steps.vercel.outputs.ready == 'true'" in ask["if"]
    assert WF["jobs"]["report"]["needs"] == "ask"
    rewrites = json.loads((ROOT / "apps/web/vercel.json").read_text())["rewrites"]
    assert rewrites == [{"source": "/intel/", "destination": "/api/intel"},
                        {"source": "/intel/(.*)", "destination": "https://kaibo-intel.vercel.app/$1"},  # another app
                        {"source": "/((?!api/).*)", "destination": "/index.html"}]  # a missing /api route is a 404
