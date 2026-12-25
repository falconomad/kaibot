"""Blocking import rules (engine audit A4, P3-1): live code does not import research code (`kaibot.replay`), and
research code does not import the live engine. `lint-imports` in CI states the same two rules but does not block.

Every way across the line today (34 import chains) goes through one of the imports in ALLOWED. The list may only
shrink: an import that is not on it fails here, and so does an entry that is no longer needed (delete it). Never add
one: move the shared type or loader to a neutral package (`ingest`, `common`) instead.

Imports inside functions count, as they do for `lint-imports`. A live module may cross the line directly, or by a
shared package (`evaluation`, `ingest`, `common`) that itself reaches the other side: then the import that enters the
shared package is the one listed. A chain through another live module is that module's entry, not a second one."""

from __future__ import annotations

import ast
from pathlib import Path

from kaibot.engine.config import ROOT

LIVE = ("engine", "risk", "broker", "agents", "strategies", "features", "news")  # as [tool.importlinter] has them
RULES = {"live -> research": (LIVE, "replay"), "research -> engine": (("replay",), "engine")}
ALLOWED = {
    "live -> research": {
        "broker.sim -> replay.history",
        "engine.bookkeeping -> evaluation.gate_report",
        "engine.core -> evaluation.gate_report",
        "engine.daily -> replay.history",
        "engine.daily_report -> replay.multiday",
        "engine.daily_report -> replay.multiday_core",
        "engine.intraday_legacy -> replay.sim",
        "engine.market -> replay.data",
        "engine.market -> replay.features",
        "engine.research -> replay.corporate_actions",
        "engine.research -> replay.data",
        "engine.roomflow -> replay.sim",
        "engine.runner -> replay.data",
        "engine.runner -> replay.history",
        "engine.shadow -> replay.data",
        "engine.shadow -> replay.sim",
        "engine.tickercheck -> replay.data",
        "strategies.news_continuation -> replay.data",
        "strategies.noise_band -> replay.data",
        "strategies.noise_band -> replay.spy_noise_band",
        "strategies.orb -> replay.data",
        "strategies.spy_momentum -> replay.data",
        "strategies.spy_momentum -> replay.features",
    },
    "research -> engine": {
        "replay.config_replay -> engine.events",
        "replay.config_replay -> engine.userconfig",
        "replay.corporate_actions -> engine.ledger",
        "replay.sim -> engine.events",
    },
}
AT_MOST = {"live -> research": 23, "research -> engine": 4}  # lower it with every entry deleted, never raise it


def modules(src: Path) -> dict[str, Path]:
    return {".".join(p.relative_to(src).with_suffix("").parts).removesuffix(".__init__"): p
            for p in (src / "kaibot").rglob("*.py")}


def imported(name: str, path: Path, known: dict[str, Path]) -> set[str]:
    """The kaibot modules `name` imports, anywhere in the file (a function's own imports and relative ones too)."""
    out = set()
    package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            names = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            up = package[:len(package) - n.level + 1] if n.level else []
            base = ".".join([*up, *([n.module] if n.module else [])])
            names = [f"{base}.{a.name}" if f"{base}.{a.name}" in known else base for a in n.names]
        else:
            continue
        for got in names:
            while got and got not in known:  # `import kaibot.a.b` of a folder without __init__, or a name in a module
                got = got.rpartition(".")[0]
            if got.startswith("kaibot.") and got != name:
                out.add(got)
    return out


def import_graph(src: Path) -> dict[str, set[str]]:
    known = modules(src)
    return {m: imported(m, p, known) for m, p in known.items()}


def crossings(graph: dict[str, set[str]], sources: tuple[str, ...], target: str) -> set[str]:
    """"importer -> imported" for every import by which a module of `sources` leaves them towards `target`."""
    def package(m: str) -> str:
        return m.split(".")[1]

    def reaches(m: str) -> bool:
        seen, todo = set(), [m]
        while todo:
            x = todo.pop()
            if package(x) == target:
                return True
            if x in seen or package(x) in sources:  # that source module's own entry
                continue
            seen.add(x)
            todo += graph.get(x, ())
        return False

    return {f"{a} -> {b}".replace("kaibot.", "") for a, to in graph.items() if a != "kaibot" and package(a) in sources
            for b in to if package(b) not in sources and reaches(b)}


def test_no_new_import_crosses_between_live_and_research_code_and_the_list_only_shrinks():
    graph = import_graph(ROOT / "src")
    for rule, (sources, target) in RULES.items():
        found, allowed = crossings(graph, sources, target), ALLOWED[rule]
        assert not found - allowed, f"{rule}: new forbidden import, move what it needs to a neutral package"
        assert not allowed - found, f"{rule}: no longer imported, delete it from ALLOWED and lower AT_MOST"
        assert len(allowed) == AT_MOST[rule], f"{rule}: ALLOWED may only shrink (AT_MOST goes down with it)"


def test_every_way_across_is_an_entry(tmp_path):
    """Direct, inside a function, relative, and through a shared package; research importing research is fine."""
    files = {"engine/a.py": "from kaibot.replay import sim\n",
             "engine/b.py": "def f():\n    import kaibot.replay.sim\n",
             "engine/c.py": "from ..common.shared import x\n",
             "engine/d.py": "from kaibot.engine import a\nfrom kaibot.common import plain\n",
             "common/shared.py": "from .deeper import y\n", "common/deeper.py": "from kaibot.replay.sim import y\n",
             "common/plain.py": "import json\n",
             "replay/sim.py": "from kaibot.replay import other\n", "replay/other.py": "from kaibot.engine.a import z\n"}
    for name, text in files.items():
        p = tmp_path / "kaibot" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    graph = import_graph(tmp_path)
    assert crossings(graph, *RULES["live -> research"]) == {
        "engine.a -> replay.sim", "engine.b -> replay.sim", "engine.c -> common.shared"}
    assert crossings(graph, *RULES["research -> engine"]) == {"replay.other -> engine.a"}
