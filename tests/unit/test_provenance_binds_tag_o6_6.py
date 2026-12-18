"""Audit 6 O6-6 (#1554): provenance() checked that the release run a tag names is green and from the tag's date, and
that the soak it names is green on the tag's commit, but not that THIS run made THIS tag. A second same-day tag that
named the real release run, `soak-seeds: 1000 (0 failed)` and `required-migration: 0001` (all its own text, the
tagger e-mail included) was accepted. Now the release workflow's tag job records `<tag> <tag object> <commit>` in a
`release-tag` annotation on its own check run, and provenance requires it (runs from before it: the tag must be the
only rel-<day>-* tag on GitHub). GitHub is a dict here."""

from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("kaibot_auto_release_o6_6", ROOT / "scripts" / "auto_release.py")
ar = importlib.util.module_from_spec(_spec)
sys.modules["kaibot_auto_release_o6_6"] = ar
_spec.loader.exec_module(ar)

SHA, OTHER = "a" * 40, "b" * 40
OBJ, OBJ2 = "1" * 40, "2" * 40
BOT = "<41898282+github-actions[bot]@users.noreply.github.com>"
RUN_SHA = "f" * 40
NEW_YML = (ROOT / ".github/workflows/release.yml").read_bytes()  # writes the note
OLD_YML = b"name: release\n"


def msg(sha=SHA, name="rel-20261213-1", required="0066"):
    return (f"kaibot release {name}\n\ncommit: {sha}\nsoak-run: 500 (u)\nsoak-seeds: 1302 (0 failed)\n"
            f"required-migration: {required}\nmade-by: release workflow run 600 (u)\n")


def github(sha=SHA, yml=NEW_YML, tags=("rel-20261213-1",), notes=(("rel-20261213-1", OBJ, SHA),)):
    return {
        "actions/runs/600": {"path": ".github/workflows/release.yml", "head_branch": "main", "event": "schedule",
                             "status": "completed", "conclusion": "success", "created_at": "2026-12-13T13:47:00Z",
                             "head_sha": RUN_SHA},
        "actions/runs/600/jobs": {"jobs": [{"name": "tag", "id": 9600, "status": "completed",
                                            "conclusion": "success"}]},
        "actions/runs/500": {"path": ".github/workflows/dst.yml", "head_branch": "main", "event": "workflow_dispatch",
                             "status": "completed", "conclusion": "success", "head_sha": sha,
                             "created_at": "2026-12-13T02:41:00Z"},
        f"contents/.github/workflows/release.yml?ref={RUN_SHA}": {"content": base64.b64encode(yml).decode()},
        "git/matching-refs/tags/rel-20261213-": [{"ref": f"refs/tags/{t}"} for t in tags],
        "check-runs/9600/annotations": [{"title": "release-tag", "message": " ".join(n)} for n in notes]
                                       + [{"title": "other", "message": "x"}],
    }


def check(api, tag="rel-20261213-1", target=SHA, obj=OBJ, message=None):
    return ar.provenance(tag, message or msg(target, tag), target, BOT, lambda p: api.get(p), obj)


def test_o6_6_the_tag_the_run_recorded_passes():
    assert check(github()) is None


def test_o6_6_a_second_same_day_tag_borrowing_the_real_run_is_refused():
    """The audit's scenario: rel-20261213-2 on another commit with a green dispatched soak, naming run 600."""
    api = github(sha=OTHER, tags=("rel-20261213-1", "rel-20261213-2"))
    why = check(api, tag="rel-20261213-2", target=OTHER, obj=OBJ2, message=msg(OTHER, "rel-20261213-2", "0001"))
    assert why and "one release a day" in why, why
    # even were it alone on GitHub (the real one deleted), the run recorded another tag object
    api = github(sha=OTHER, tags=("rel-20261213-2",))
    why = check(api, tag="rel-20261213-2", target=OTHER, obj=OBJ2)
    assert why and "not this tag object" in why, why


def test_o6_6_a_remade_tag_of_the_same_name_is_refused():
    """The real tag deleted and pushed again by hand with another message (seeds, required migration): a new object."""
    why = check(github(), obj=OBJ2, message=msg(required="0001"))
    assert why and "not this tag object" in why, why


def test_o6_6_a_run_whose_tag_job_made_no_tag_is_refused():
    """release.yml's tag job ends green without a tag when the day already has one: it records nothing."""
    why = check(github(notes=()))
    assert why and "recorded no tag" in why, why


def test_o6_6_a_run_from_before_the_note_needs_the_one_tag_of_its_day():
    assert check(github(yml=OLD_YML, notes=())) is None
    why = check(github(yml=OLD_YML, notes=(), tags=("rel-20261213-1", "rel-20261213-2")))
    assert why and "one release a day" in why, why


def test_o6_6_unreadable_github_fails_closed():
    for gone in ("git/matching-refs/tags/rel-20261213-", f"contents/.github/workflows/release.yml?ref={RUN_SHA}",
                 "check-runs/9600/annotations"):
        api = github()
        api.pop(gone)
        why = check(api)
        assert why and "could not read" in why, (gone, why)


def test_o6_6_the_workflow_writes_the_note_provenance_reads():
    text = (ROOT / ".github/workflows/release.yml").read_text()
    assert f'echo "::notice title={ar.RELEASE_NOTE}::$name $tag $SHA"' in text
    assert text.index('-f sha="$tag" --silent') < text.index(f"title={ar.RELEASE_NOTE}::")
    assert ar.release_yml_writes_note(RUN_SHA, lambda p: github().get(p)) is True
