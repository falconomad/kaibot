"""#1238 (audit 4, D4-4): compare the committed S&P 500 membership with an index fund's daily holdings, report only.

python scripts/fetch_index_holdings.py                 download IVV's holdings file and compare (#1494: old URL as fallback)
python scripts/fetch_index_holdings.py --file x.csv    compare a saved file (offline)

One request a night to the fund's public holdings CSV under the `ishares_holdings` budget of config/sources.yaml
(no key). The file is kept as <data>/universe/ivv_holdings.csv; the report is <data>/universe/holdings_check.json
(src/kaibot/ingest/index_holdings.py). The last line printed is the verdict: OK, WARN (a difference seen on two
sessions or more: check the index provider's press releases and type the change into
src/kaibot/ingest/sp500/supplement.csv) or UNREADABLE. Exit 0 whatever the verdict (report only: nothing is
blocked); 1 when the file could not be downloaded. The night job (scripts/fetch_daily.sh) runs it after the
download and never lets it change its own exit code.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.common.http import HttpError, get  # noqa: E402
from kaibot.ingest import index_holdings as ih  # noqa: E402
from kaibot.ingest.sp500_pit import Membership  # noqa: E402

SAVED = Path("universe") / "ivv_holdings.csv"


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(ROOT / "data"), help="the folder holding daily/ and universe/")
    ap.add_argument("--file", help="compare this saved holdings CSV instead of downloading")
    a = ap.parse_args(argv)
    data, now = Path(a.data), now or datetime.now(UTC)
    if a.file:
        text = Path(a.file).read_text(encoding="utf-8-sig", errors="replace")
    else:
        # #1494: the holdings file's URL first, the old download as the fallback; the first answer that is a full
        # holdings file is kept (at most one request per URL, under the source's budget)
        text, failed = "", []
        for url in ih.URLS:
            try:
                r = get(url, source=ih.SOURCE, headers={"User-Agent": "kaibot-data/1.0", "Accept": "text/csv"},
                        attempts=3, max_bytes=5_000_000)
            except HttpError as e:
                failed.append(f"HTTP {e.status}")
                continue
            text = r.body.decode("utf-8-sig", errors="replace")
            asof, lines = ih.parse_holdings(text)
            if asof is not None and len(lines) >= ih.MIN_LINES:
                break
            failed.append("a web page" if ih.is_web_page(text) else f"{len(lines)} equity lines")
        if not text:
            print(f"Holdings file not downloaded ({', '.join(failed)}): no comparison tonight.")
            print("UNREADABLE: download failed")
            return 1
        if failed:
            print(f"Holdings: {len(failed)} URL(s) gave no full file first ({', '.join(failed)}).")
        p = data / SAVED
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    rep = ih.run(Membership.load(today=now.date()), text, data, now)
    for d in rep.get("differences", []):
        what = "in our list, not held by the fund" if d["kind"] == "not_held" else "held by the fund, not in our list"
        print(f"  {d['ticker']}: {what} (first seen {d['first_seen']}, {d['sessions']} session(s))")
    print(f"{rep['verdict']}: holdings of {rep.get('asof')} against the committed membership: {rep['why']} "
          f"({data / ih.REPORT})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
