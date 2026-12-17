"""Audit 6 S6-34 (#1597): on an early-close day (13:00 ET: 3 Jul, the day after Thanksgiving, 24 Dec) the minute
history still holds bars from 13:00 to 15:59 by the clock; they are after-hours prints. The readers took them for
session minutes: the noise band never saw an early close (pre-registered choice 3), the harness's daily close and
the 15:50 reader priced at an after-hours print. The readers now cut each session at the exchange calendar's close
(`ingest.nyse_sessions.close_utc`)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from kaibot.replay import minute_1550 as m1550
from kaibot.replay import spy_noise_band as nb
from kaibot.replay.data import from_frame
from kaibot.replay.multiday import daily_from_minutes


def frame(day: str) -> pd.DataFrame:
    """One session: regular minutes 09:30-12:59 at 100, then thin prints at 103 every 5 minutes to 15:55 and one at
    15:50 (after-hours on an early-close day)."""
    d = pd.Timestamp(f"{day} 09:30", tz="America/New_York")
    reg = pd.date_range(d, periods=210, freq="1min")
    aft = pd.date_range(d + pd.Timedelta(minutes=210), periods=36, freq="5min")
    ts = reg.append(aft).append(pd.DatetimeIndex([d + pd.Timedelta(minutes=380)])).sort_values().unique()
    px = np.where(ts < d + pd.Timedelta(minutes=210), 100.0, 103.0)
    return pd.DataFrame({"ts": ts.tz_convert("UTC"), "o": px, "h": px, "l": px, "c": px,
                         "v": np.where(px == 100.0, 1000.0, 50.0), "vw": px})


def test_s6_34_the_minute_readers_end_an_early_close_session_at_13_00(tmp_path):
    sd = from_frame("SPY", frame("2024-07-03"))  # Wednesday 3 Jul 2024: a 13:00 close
    assert sd.c[0, 389] == 100.0 and sd.v[0, 210:].sum() == 0, "no after-hours print is a session minute"
    assert int(nb.close_minute(sd)[0]) == 209, "the noise band sees the early close (prereg choice 3)"
    assert float(daily_from_minutes(sd)["c"][0]) == 100.0
    (tmp_path / "bars_1m" / "symbol=SPY").mkdir(parents=True)
    frame("2024-07-03").to_parquet(tmp_path / "bars_1m" / "symbol=SPY" / "2024-07.parquet")
    out = m1550.session_1550(tmp_path, "SPY", end="2024-07-31")
    assert float(out["c"][0]) == 100.0 and np.isnan(out["c1555"][0]), "no 15:50 price on a 13:00 close"


def test_s6_34_a_full_session_keeps_every_minute(tmp_path):
    sd = from_frame("SPY", frame("2024-07-02"))  # an ordinary session: the same bars are regular-hours bars
    assert sd.c[0, 389] == 103.0 and int(nb.close_minute(sd)[0]) == 389
    (tmp_path / "bars_1m" / "symbol=SPY").mkdir(parents=True)
    frame("2024-07-02").to_parquet(tmp_path / "bars_1m" / "symbol=SPY" / "2024-07.parquet")
    out = m1550.session_1550(tmp_path, "SPY", end="2024-07-31")
    assert float(out["c1555"][0]) == 103.0
