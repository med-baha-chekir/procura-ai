# utils/tempfiles.py
#
# Écriture de fichiers temporaires depuis du code asynchrone, sans bloquer la boucle
# d'événements. Le parser Docling lit depuis un chemin sur disque : le contenu d'un upload
# doit être matérialisé dans un fichier temporaire avant l'ingestion RAG (POST /ingest et
# POST /tenders/{id}/files). L'écriture disque est bloquante, donc déportée en threadpool,
# conformément à la convention asyncio.to_thread déjà utilisée pour MinIO et Qdrant.

import asyncio
import tempfile
from pathlib import Path


def _write_temp_file_sync(contents: bytes, suffix: str) -> Path:
    """Écrit `contents` dans un NamedTemporaryFile (delete=False) et renvoie son chemin.

    En cas d'échec de l'écriture, le fichier partiellement créé est supprimé avant que
    l'exception ne soit propagée : l'appelant ne reçoit alors aucun chemin, donc aucun
    fichier orphelin ne subsiste. Le nettoyage du fichier renvoyé en cas de succès reste,
    lui, à la charge de l'appelant (unlink dans un finally).
    """
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp_path = Path(tmp.name)
        try:
            tmp.write(contents)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
    return tmp_path


async def write_temp_file(contents: bytes, suffix: str) -> Path:
    """Version asynchrone de l'écriture d'un fichier temporaire, déportée en threadpool.

    Cohérent avec la convention asyncio.to_thread du projet (cf. appels MinIO/Qdrant),
    sans introduire de dépendance de fichier async (aiofiles). Le nettoyage du fichier
    renvoyé reste à la charge de l'appelant (unlink dans un finally).
    """
    return await asyncio.to_thread(_write_temp_file_sync, contents, suffix)
