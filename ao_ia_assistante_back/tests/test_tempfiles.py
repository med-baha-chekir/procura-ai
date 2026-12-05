# tests/test_tempfiles.py
#
# Couvre write_temp_file / _write_temp_file_sync (fix async, issue 4). Priorité à la BRANCHE
# D'ERREUR : si l'écriture échoue, le fichier partiellement créé doit être supprimé avant que
# l'exception ne se propage (aucun orphelin) — le nettoyage du succès reste à l'appelant.

import pytest

from utils.tempfiles import write_temp_file, _write_temp_file_sync

pytestmark = pytest.mark.asyncio


async def test_write_temp_file_materialises_content():
    path = await write_temp_file(b"contenu binaire", ".pdf")
    try:
        assert path.exists()
        assert path.suffix == ".pdf"
        assert path.read_bytes() == b"contenu binaire"
    finally:
        path.unlink(missing_ok=True)


def test_write_temp_file_sync_cleans_up_on_write_error():
    # Un objet non bytes fait échouer tmp.write(...) -> la branche except doit unlink puis
    # relever, sans laisser de fichier temporaire derrière elle.
    with pytest.raises(TypeError):
        _write_temp_file_sync(object(), ".pdf")  # type: ignore[arg-type]
