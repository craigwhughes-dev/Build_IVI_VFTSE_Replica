"""Generic exponential-backoff retry wrapper for flaky network calls
(IBKR requests, the BoE OIS curve download).

Retries only a call that raises -- never a logically-incomplete result
(e.g. ib_async returning None for a contract that doesn't exist, or a
partially-filled ticker batch), since retrying the same call wouldn't
change which contracts exist. This project fails a run loudly when
retries are exhausted: nothing here swallows an error into a default.
"""

import logging
import time

logger = logging.getLogger(__name__)


def retry_with_backoff(fn, retries=3, backoff=1.0, retry_on=Exception, label=None):
    """Call fn() (a zero-arg callable) up to `retries` times total, waiting
    backoff * 2**(attempt-1) seconds between attempts (1x, 2x, 4x, ...).
    Re-raises the last exception if every attempt fails.
    """
    tag = f"{label}: " if label else ""
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except retry_on as exc:
            if attempt == retries:
                raise
            wait = backoff * (2 ** (attempt - 1))
            logger.warning(
                "%sattempt %d/%d failed (%s), retrying in %.0fs",
                tag, attempt, retries, exc, wait,
            )
            time.sleep(wait)


def retry_with_reconnect(
    fn, reconnect, retries=3, backoff=1.0, retry_on=Exception, reconnect_on=ConnectionError, label=None
):
    """Like retry_with_backoff, but calls reconnect() before retrying an
    exception matching reconnect_on.

    Use for a call whose underlying connection can die mid-run (ib_async
    raises ConnectionError("Not connected") once the socket's gone, per
    ib_async/client.py) -- plain retry_with_backoff just re-invokes fn()
    on the same dead connection and every attempt fails instantly instead
    of recovering. retry_on stays Exception by default (same as
    retry_with_backoff) so other transient errors -- a slow response
    timing out, say -- still retry without reconnecting a connection
    that was never actually dead.
    """
    tag = f"{label}: " if label else ""
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except retry_on as exc:
            if attempt == retries:
                raise
            wait = backoff * (2 ** (attempt - 1))
            if isinstance(exc, reconnect_on):
                logger.warning(
                    "%sattempt %d/%d failed (%s), reconnecting and retrying in %.0fs",
                    tag, attempt, retries, exc, wait,
                )
                reconnect()
            else:
                logger.warning(
                    "%sattempt %d/%d failed (%s), retrying in %.0fs",
                    tag, attempt, retries, exc, wait,
                )
            time.sleep(wait)
