# models/__init__.py
#
# Importe tous les modèles ORM pour qu'ils soient enregistrés sur Base.metadata
# dès l'import du package (nécessaire à Alembic et à create_all).

from models.tender import Tender
from models.tender_file import TenderFile
from models.user import User

__all__ = ["Tender", "TenderFile", "User"]
