"""
Pre-market digest entry point (08:30 IST Mon–Fri).

Currently a clean stub that validates paper trading mode and exits 0.
"""
from __future__ import annotations

import logging
import os
import sys

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> int:
    raw = os.environ.get("PAPER_TRADING_MODE", "true").lower()
    if raw not in ("1", "true", "yes"):
        logger.critical("PAPER_TRADING_MODE must be true. Aborting.")
        return 1
    logger.info("Pre-market digest stub: nothing scheduled yet. Exiting cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
