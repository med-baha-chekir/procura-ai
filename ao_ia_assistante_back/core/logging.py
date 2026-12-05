# core/logging.py

import logging
import sys


def configure_logging(debug: bool) -> None:
    """Configure le logging structuré de l'application (une seule fois, au démarrage)."""
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
