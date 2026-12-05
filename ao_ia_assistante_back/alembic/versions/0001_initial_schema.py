"""initial schema: tenders + tender_files

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-15

Schéma initial reflétant les modèles actuels (models/tender.py, models/tender_file.py),
y compris le champ `status` (enum tender_file_status) ajouté à l'étape 1.
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("en_cours", "actif", "acheve", name="tender_status"),
            nullable=False,
        ),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "tender_files",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tender_id", sa.String(length=36), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("object_key", sa.String(length=500), nullable=False),
        sa.Column(
            "status",
            sa.Enum("pending", "indexed", "index_failed", name="tender_file_status"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("tender_files")
    op.drop_table("tenders")
    # Les types ENUM Postgres ne sont pas supprimés automatiquement avec les tables.
    sa.Enum(name="tender_file_status").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="tender_status").drop(op.get_bind(), checkfirst=True)
