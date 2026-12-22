"""DEV ONLY: the answers of another account, for shoot.py ("mock": "tools/shots/gate_mock.py:Member")."""
import mock_data


class Stranger(mock_data.Mock):
    member = False

    def rpc(self, fn, a=None):
        if fn == "kb_claim_owner":
            return False
        if fn == "kb_me":
            return {"owner": False, "member": self.member, "helper": False, "name": "Sam", "can_invite": False}
        if fn == "kb_profile_repair":
            return False
        return super().rpc(fn, a or {})


class Member(Stranger):
    member = True
