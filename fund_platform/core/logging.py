"""Structured logging with loguru (falls back to stdlib if not installed)."""

from __future__ import annotations

import sys

try:
    from loguru import logger

    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan> - <level>{message}</level>",
        level="INFO",
    )
    logger.add(
        "logs/fund_platform.log",
        rotation="100 MB",
        retention="30 days",
        level="DEBUG",
        serialize=True,
    )
except ImportError:
    import logging

    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("fund_platform")  # type: ignore
