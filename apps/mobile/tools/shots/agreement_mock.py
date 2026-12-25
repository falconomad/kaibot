"""DEV ONLY: the agreements at sign-up (docs/legal/, migration 0122) for shoot.py, with made-up names in the texts."""
import pathlib
import re

import gate_mock

LEGAL = pathlib.Path(__file__).resolve().parents[4] / "docs/legal"
AT = "2026-12-28T10:00:00+00:00"


def doc(name, version="1.0", changes=()):
    body = re.sub(r"\{\{(\w+)\}\}", lambda m: f"[{m[1]}, made up]", (LEGAL / f"{name}.md").read_text())
    return {"version": version, "published_at": AT, "body": body, "sha256": f"{name}-{version}",
            "changes": list(changes)}


DOCS = {n: doc(n) for n in ("terms", "privacy", "statements")}
CHANGE = {"title": "13. Ending it", "before": "We tell you 14 days before.", "after": "We tell you 30 days before."}
NEW = {**DOCS, "terms": doc("terms", "1.1", [CHANGE])}


class SignUp(gate_mock.Stranger):
    def rpc(self, fn, a=None):
        if fn == "kb_agreement_for_invite":
            return {"required": True, "ok": True, "docs": DOCS}
        if fn == "kb_legal":
            return {"terms": DOCS["terms"], "privacy": DOCS["privacy"]}
        if fn == "kb_my_agreement":
            return self.mine()
        return super().rpc(fn, a)

    def mine(self):
        return None


class Agreed(SignUp):
    member = True

    def mine(self):
        return {"required": True, "ask": False, "agreed": {**DOCS["terms"], "at": AT}, "privacy": DOCS["privacy"],
                "docs": DOCS}


class Changed(Agreed):
    def mine(self):
        return {**super().mine(), "ask": True, "docs": NEW}
