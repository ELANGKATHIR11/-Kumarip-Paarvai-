"""Initial PostgreSQL 16 + PostGIS schema with native RLS policies and audit immutability trigger.

Revision ID: 20261214_0001
Revises: None
Create Date: 2026-12-14 06:30:00
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20261214_0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA_SQL_PATH = Path(__file__).resolve().parents[2] / "db" / "schema.sql"


def upgrade() -> None:
    sql_text = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    op.execute(sql_text)


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
        DROP FUNCTION IF EXISTS prevent_audit_log_mutation();
        DROP TABLE IF EXISTS weather_observations CASCADE;
        DROP TABLE IF EXISTS model_registry CASCADE;
        DROP TABLE IF EXISTS security_events CASCADE;
        DROP TABLE IF EXISTS agent_runs CASCADE;
        DROP TABLE IF EXISTS audit_logs CASCADE;
        DROP TABLE IF EXISTS citizen_reports CASCADE;
        DROP TABLE IF EXISTS inspections_log CASCADE;
        DROP TABLE IF EXISTS works_ledger CASCADE;
        DROP TABLE IF EXISTS assets_master CASCADE;
        DROP TABLE IF EXISTS lgd_hierarchy CASCADE;
        DROP TABLE IF EXISTS refresh_tokens CASCADE;
        DROP TABLE IF EXISTS users CASCADE;
        DROP TABLE IF EXISTS reference_schemes CASCADE;
        DROP TABLE IF EXISTS tenant_scoring_policies CASCADE;
        DROP TABLE IF EXISTS tenants CASCADE;
        """
    )
