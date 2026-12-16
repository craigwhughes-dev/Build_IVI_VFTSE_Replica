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
import time
from pathlib import Path

from logging_setup import configure_logging
from vftse_calculator import connect, fetch_and_compute_ftse

HERE = Path(__file__).resolve().parent
HISTORY_CSV = HERE / "history.csv"
LOG_DIR = HERE / "logs"
CLIENT_ID_NIGHTLY = 795  # distinct from interactive runs (vftse_calculator=779, validate_spx_vix=780)

# Gateway/IBC being down at the 18:00 trigger (restart, update, host reboot) used to burn through
# connect()'s own ~12s retry budget and give up for the whole night. Retry the whole run with a
# doubling backoff (10, 20, 40, 80, 160... min) instead, up to the next 07:00 -- well clear of the
# next 18:00 trigger, but stops before the trading day needs today's reading for anything else.
RETRY_CUTOFF_HOUR = 7
INITIAL_RETRY_SECONDS = 10 * 60


def _next_cutoff(now):
    cutoff_today = now.replace(hour=RETRY_CUTOFF_HOUR, minute=0, second=0, microsecond=0)
    return cutoff_today if now < cutoff_today else cutoff_today + datetime.timedelta(days=1)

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
    cutoff = _next_cutoff(datetime.datetime.now())
    wait_seconds = INITIAL_RETRY_SECONDS
    attempt = 0
    while True:
        attempt += 1
        try:
            row = run()
        except Exception as exc:
            now = datetime.datetime.now()
            if now >= cutoff:
                append_history(blank_row(str(exc)))
                logger.error(
                    "Nightly run FAILED after %d attempt(s), giving up at cutoff %s: %s",
                    attempt, cutoff, exc, exc_info=True,
                )
                sys.exit(1)
            sleep_for = min(wait_seconds, (cutoff - now).total_seconds())
            logger.warning(
                "Nightly run attempt %d failed (%s), retrying in %.0fmin (cutoff %s)",
                attempt, exc, sleep_for / 60, cutoff,
            )
            time.sleep(sleep_for)
            wait_seconds *= 2
            continue

        append_history(row)
        logger.info("Nightly run OK (attempt %d): vftse=%s", attempt, row["vftse"])
        return


if __name__ == "__main__":
    main()
