"""Root-logger setup for nightly_run.py, adapted from Strategy_Auto_Trader's
Strategy_Auto_Trader/core/cli_logging.py (same project family, same pattern:
one timestamped logfile per invocation under logs/, console mirrored).

Configures the ROOT logger so every module's `logging.getLogger(__name__)`
call -- in vftse_calculator.py or ib_async itself -- lands in the same file,
without each module needing its own handler.
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

# ib_async logs these at WARNING/ERROR for every candidate strike that
# doesn't exist at a given expiry -- expected and harmless (fetch_chain
# requests a fixed wide strike band up front and already reports the real
# qualify/drop count via its own "Qualified N/M contracts" line), not a
# problem worth an ERROR-level line per occurrence.
_IBKR_CHAIN_NOISE_PATTERNS = (
    "No security definition has been found",
    "Unknown contract",
)


class _IbkrChainNoiseFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return not any(p in msg for p in _IBKR_CHAIN_NOISE_PATTERNS)


def configure_logging(log_dir, cli_name):
    """Attach a per-invocation file handler + console handler to the root logger.

    Each call creates a new timestamped logfile under log_dir (e.g.
    logs/nightly_run_20261210T213000.log) rather than appending to one
    growing file, so each night's run is its own self-contained record.

    No-op if called more than once in the same process, so re-entrant calls
    (e.g. from tests importing nightly_run) don't pile up duplicate handlers.
    Returns the log file path, or None if already configured.
    """
    root = logging.getLogger()
    if any(isinstance(h, logging.FileHandler) for h in root.handlers):
        return None

    root.setLevel(logging.INFO)

    # ib_async logs its own INFO-level connection/request chatter; we want
    # our own "about to / received" narration instead, not a duplicate feed.
    logging.getLogger("ib_async").setLevel(logging.WARNING)

    noise_filter = _IbkrChainNoiseFilter()

    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    log_path = log_dir / f"{cli_name}_{timestamp}.log"

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    file_handler.addFilter(noise_filter)
    root.addHandler(file_handler)

    console_handler = logging.StreamHandler(stream=sys.stdout)
    console_handler.setFormatter(logging.Formatter("%(message)s"))
    console_handler.addFilter(noise_filter)
    root.addHandler(console_handler)

    return log_path
