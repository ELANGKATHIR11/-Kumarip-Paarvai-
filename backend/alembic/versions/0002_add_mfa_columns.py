"""Add MFA persistence columns to users table.

Revision ID: 0002_add_mfa_columns
Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_add_mfa_columns"
down_revision = "20261214_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "users",
        sa.Column("mfa_secret_enc", sa.Text(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("mfa_recovery_hashes", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "mfa_recovery_hashes")
    op.drop_column("users", "mfa_secret_enc")
    op.drop_column("users", "mfa_enabled")
