"""
Unattended nightly run: computes FTSE VFTSE and appends one row to
history.csv, building up a daily series over time.

Meant for a Windows Scheduled Task, shortly after the FTSE 100 closes
(~17:30 UK). Assumes IB Gateway is already up on 127.0.0.1:4002 and
logged in -- IBC keeps the paper account's Gateway session alive
overnight, this script doesn't start or log it in.

Never crashes with a raw traceback: a failed night still gets a row in
history.csv (empty VFTSE, error message) so the series stays complete
and gaps are visible, and a full step-by-step log under logs/ (one
timestamped file per run) for debugging. It does exit non-zero on
failure, so Task Scheduler's own history still shows the run failed.
"""

import csv
import datetime
import logging
import sys
from pathlib import Path

from logging_setup import configure_logging
from vftse_calculator import connect, fetch_and_compute_ftse

HERE = Path(__file__).resolve().parent
HISTORY_CSV = HERE / "history.csv"
LOG_DIR = HERE / "logs"
CLIENT_ID_NIGHTLY = 795  # distinct from interactive runs (vftse_calculator=779, validate_spx_vix=780)

HISTORY_FIELDS = [
    "timestamp", "vftse", "near_days", "near_F", "near_K0", "near_n",
    "next_days", "next_F", "next_K0", "next_n", "error",
]

logger = logging.getLogger(__name__)


def append_history(row):
    is_new = not HISTORY_CSV.exists()
    with open(HISTORY_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def blank_row(error):
    row = {field: "" for field in HISTORY_FIELDS}
    row["timestamp"] = datetime.datetime.now().isoformat(timespec="seconds")
    row["error"] = error
    return row


def run():
    ib = connect(client_id=CLIENT_ID_NIGHTLY)
    try:
        result = fetch_and_compute_ftse(ib)
    finally:
        ib.disconnect()
        logger.info("Disconnected from IB Gateway")

    return {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "vftse": result["vftse"],
        "near_days": result["near_term"]["days"],
        "near_F": round(result["near_term"]["F"], 2),
        "near_K0": result["near_term"]["K0"],
        "near_n": result["near_term"]["n_strikes"],
        "next_days": result["next_term"]["days"],
        "next_F": round(result["next_term"]["F"], 2),
        "next_K0": result["next_term"]["K0"],
        "next_n": result["next_term"]["n_strikes"],
        "error": "",
    }


def main():
    configure_logging(LOG_DIR, "nightly_run")

    if datetime.date.today().weekday() >= 5:  # Sat=5, Sun=6
        logger.info("Nightly run skipped: FTSE 100 doesn't trade on weekends")
        return

    logger.info("Nightly run starting")
    try:
        row = run()
    except Exception as exc:
        append_history(blank_row(str(exc)))
        logger.error("Nightly run FAILED: %s", exc, exc_info=True)
        sys.exit(1)

    append_history(row)
    logger.info("Nightly run OK: vftse=%s", row["vftse"])


if __name__ == "__main__":
    main()
