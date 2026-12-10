"""
Regenerate data/isf_l_daily.csv and data/vix_daily.csv -- the bundled
snapshot ftse_vol_sanity_check.py actually reads.

Those are trimmed (Date,Close only) copies of the sibling Strategy_Auto_Trader
repo's real IBKR daily data. They're bundled *in this repo* so anyone cloning
it from GitHub can run the sanity check and its tests without that sibling
repo -- which isn't public and wouldn't be reachable at the relative path
ftse_vol_sanity_check.py used to read from directly.

Only useful to re-run if you have that sibling repo locally (same skills/
root as this one) and want to refresh the snapshot with more recent data.
Nobody else needs this script to use ftse_vol_sanity_check.py -- the data
it needs is already committed.
"""

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
STRATEGY_AUTO_TRADER_DATA = (
    HERE.parent / "Strategy_Auto_Trader" / "data" / "cache" / "ibkr_daily"
)

SOURCES = {
    "ISF.L.csv": ("data/isf_l_daily.csv", 0, 4),  # date_col, close_col
    "VIX.csv": ("data/vix_daily.csv", 0, 1),
}


def trim_to_date_close(src_path, date_col, close_col):
    with open(src_path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    out = [("date", "close")]
    for row in rows[1:]:
        if not row or not row[close_col]:
            continue
        out.append((row[date_col][:10], row[close_col]))
    return out


def main():
    for filename, (dest, date_col, close_col) in SOURCES.items():
        src = STRATEGY_AUTO_TRADER_DATA / filename
        rows = trim_to_date_close(src, date_col, close_col)
        dest_path = HERE / dest
        with open(dest_path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
        print(f"{src} -> {dest_path} ({len(rows) - 1} rows)")


if __name__ == "__main__":
    main()
