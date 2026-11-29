"""#833 (third engine audit, ticket 10A.9, finding O-18): the ticket's drill, played on every pull request.

The simulated broker refuses a sale to the end of the send window; the engine's log goes to a file; the real alarm
pinger (`scripts/healthcheck.py watch`, its own process) follows the file; a failure ping for the critical event
reaches a stand-in for Healthchecks.io on this machine. The weekly `drills` workflow plays the same drill with the
others (scripts/run_drills.py); it is quick enough (a few seconds) to be played here too."""

from __future__ import annotations

import drills


def test_a_sale_the_simulated_broker_refuses_produces_a_failure_ping_at_the_alarm_server(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONHASHSEED", "0")
    rec = drills.run("refused sale alarm", tmp_path)
    assert rec.ok, "\n".join([rec.error or "", *map(str, rec.checks)])
    assert len(rec.checks) == 8
