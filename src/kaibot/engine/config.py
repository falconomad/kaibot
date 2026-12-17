"""Engine settings: everything comes from environment variables (or one .env file), so the same container runs
unchanged on a laptop, Google Cloud, Oracle or anywhere else. Paper trading only: a live URL is refused."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

PAPER_TRADING_URL = "https://paper-api.alpaca.markets"
DATA_URL = "https://data.alpaca.markets"
DEFAULT_SUPABASE_URL = "https://dosdkdlxejqynbgkjhup.supabase.co"  # public project URL, not a secret
ROOT = Path(__file__).resolve().parents[3]


def load_env_file(path: str | Path | None) -> None:
    """Fill os.environ from a .env file without overriding variables that are already set."""
    if not path or not Path(path).exists():
        return
    for line in Path(path).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.split(" #")[0].strip().strip('"').strip("'"))


def _needs_fred(need: bool | None) -> bool:
    """E36-12: whether FRED_API_KEY is required (see `Settings.from_env`)."""
    if need is not None:
        return need
    try:
        from kaibot.risk import profiles

        return profiles.intraday_enabled()
    except Exception:
        return True


@dataclass(frozen=True)
class Settings:
    alpaca_key: str
    alpaca_secret: str
    supabase_url: str
    supabase_service_key: str
    fred_key: str  # "" when not needed (E36-12): read only by the retired intraday path's VIX loader
    data_dir: Path
    engine_name: str = "engine"

    @classmethod
    def from_env(cls, *, strict_switches: bool = True, need_fred: bool | None = None) -> Settings:
        """`strict_switches=False` (the watchdog only): a bad behaviour switch is logged, not fatal. The watchdog reads
        none of them, and a typo in one must not also stop the process that protects the open positions while the
        engine refuses to start (QA-Ops on #588). The two it does read, KAIBOT_DATA_DIR and KAIBOT_ENGINE_NAME, stay
        strict.

        Audit 6, E36-12 (#1592): FRED_API_KEY is read only by the intraday path's VIX loader. `need_fred`: False
        (the watchdog) never requires it; None (the engine) requires it only when config/profiles.yaml has
        `intraday.enabled: true` (an unreadable file: required, as before); True always."""
        from kaibot.common import switches  # M10 1.23 (#448)

        env_file = switches.get("KAIBOT_ENV_FILE")
        load_env_file(str(env_file) if env_file else None)
        os.environ.setdefault("SUPABASE_URL", DEFAULT_SUPABASE_URL)
        for alias, name in (
            ("SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY"),
            ("ALPACA_API_SECRET", "ALPACA_SECRET"),
        ):
            if os.environ.get(alias) and not os.environ.get(name):
                os.environ[name] = os.environ[alias]
        missing = [
            k
            for k in ("ALPACA_API_KEY", "ALPACA_SECRET", "SUPABASE_SERVICE_KEY",
                      *(("FRED_API_KEY",) if _needs_fred(need_fred) else ()))
            if not os.environ.get(k)
        ]
        if missing:
            raise SystemExit(f"missing settings: {', '.join(missing)} (put them in the .env file)")
        # M10 1.23 (#448): every KAIBOT_* switch parsed, validated and loaded once, here, at start (fail closed).
        # From here on every reader in this process answers from that one object (common/switches.py).
        try:
            sw = switches.start()
        except switches.SwitchError as e:
            if strict_switches:
                raise SystemExit(str(e)) from None
            sw = switches.start(strict=False)
            bad = switches.refused()
            own = [bad[n] for n in ("KAIBOT_DATA_DIR", "KAIBOT_ENGINE_NAME") if n in bad]
            if own:
                switches.reset()
                raise SystemExit(own[0]) from None
            logging.getLogger("kaibot.engine").error("%s (the watchdog starts anyway: it reads none of them)", e)
        data_dir, engine_name = sw.data_dir, sw.engine_name
        base = os.environ.get("ALPACA_BASE_URL", PAPER_TRADING_URL).rstrip("/")
        if base != PAPER_TRADING_URL:
            raise SystemExit("Kaibot is paper-only: ALPACA_BASE_URL must be the paper endpoint")
        return cls(
            alpaca_key=os.environ["ALPACA_API_KEY"],
            alpaca_secret=os.environ["ALPACA_SECRET"],
            supabase_url=os.environ["SUPABASE_URL"].rstrip("/"),
            supabase_service_key=os.environ["SUPABASE_SERVICE_KEY"],
            fred_key=os.environ.get("FRED_API_KEY", ""),
            data_dir=data_dir or ROOT / "data" / "live",
            engine_name=engine_name,
        )
