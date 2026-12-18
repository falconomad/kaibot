"""#1593 E46-8 (audit 6). Written before the fix.

When the broker's positions did not list a symbol the ledger holds, `_flatten_md` skipped it without adding it to
`failed` and without an event: one empty or partial positions answer made "sell everything" report complete while
that sleeve was not sold (the caller then writes the halt and ends the run). Now a second read decides: listed there,
the sale goes out; absent again, nothing to sell and a `ledger_mismatch` event; unreadable, the flatten is not
complete."""

from __future__ import annotations

from test_flatten_via_om import _held, _sales


def _positions_answers(a, monkeypatch, *answers):
    real = a.broker.positions
    seq = list(answers)

    def positions():
        x = seq.pop(0) if seq else "real"
        if isinstance(x, Exception):
            raise x
        return real() if x == "real" else x

    monkeypatch.setattr(a.broker, "positions", positions)


def _md(a):
    failed: dict = {}
    a.eng._flatten_md("book_drawdown", failed, a.eng.monotonic())
    return failed


def _mismatch(a):
    return [e for e in a.store.tables["event"] if e["type"] == "ledger_mismatch"]


def test_e46_8_an_empty_first_read_does_not_skip_the_sale(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _positions_answers(a, monkeypatch, {})  # the first read lists nothing; the second is the venue's
    failed = _md(a)
    assert len(_sales(a)) == 1 and not failed
    assert not _mismatch(a)


def test_e46_8_absent_twice_is_said(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _positions_answers(a, monkeypatch, {}, {})
    failed = _md(a)
    assert not _sales(a) and not failed
    (e,) = _mismatch(a)
    assert "B" in e["payload"]["positions"] and e["payload"]["positions"]["B"]["broker"] == 0.0


def test_e46_8_a_failed_second_read_leaves_the_flatten_incomplete(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _positions_answers(a, monkeypatch, {}, RuntimeError("timeout"))
    failed = _md(a)
    assert not _sales(a) and "B" in failed
