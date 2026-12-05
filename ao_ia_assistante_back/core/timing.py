# core/timing.py
#
# Utilitaire d'instrumentation : mesure la durée d'un bloc et l'écrit dans le logger fourni.
# Générique (aucune dépendance à Ollama/Qdrant) : chaque module passe SON logger, de sorte
# que la source (`%(name)s` du format core.logging) reste exacte dans les traces.

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

# Préfixe commun à toutes les lignes de timing : `grep "\[perf\]"` isole le diagnostic.
PERF_LOG_PREFIX = "[perf]"


@contextmanager
def log_duration(logger: logging.Logger, label: str, **context: object) -> Iterator[None]:
    """
    Chronomètre le bloc `with` et journalise sa durée en millisecondes (niveau INFO).

    La durée est loguée même si le bloc lève (mesure partielle avant l'exception), ce qui
    permet de diagnostiquer les étapes qui échouent en cours de route (ex. génération LLM
    interrompue). `context` ajoute des paires clé=valeur au message (ex. top_k=20).

    Utilisable autour d'un `await` ou d'une boucle `async for` : le bloc ne se ferme qu'à la
    fin de l'opération asynchrone, donc la mesure englobe bien toute sa durée.
    """
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000
        suffix = ""
        if context:
            suffix = " (" + ", ".join(f"{key}={value}" for key, value in context.items()) + ")"
        logger.info("%s %s: %.1f ms%s", PERF_LOG_PREFIX, label, elapsed_ms, suffix)
