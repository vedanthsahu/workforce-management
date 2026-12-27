"""add idempotent_operations

Revision ID: a1d4c7e2b905
Revises: 73c520b6e23a

The ledger behind the Idempotency-Key header (see
backend/services/idempotency_service.py). IF NOT EXISTS, because some
databases got this table by hand before it had a migration.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "a1d4c7e2b905"
down_revision: Union[str, Sequence[str], None] = "73c520b6e23a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE IF NOT EXISTS idempotent_operations (
	id BIGSERIAL NOT NULL,
	tenant_id BIGINT NOT NULL,
	user_id BIGINT NOT NULL,
	idempotency_key VARCHAR(255) NOT NULL,
	operation_type VARCHAR(50) NOT NULL,
	payload_hash VARCHAR(64) NOT NULL,
	payload_snapshot JSONB,
	status VARCHAR(20) DEFAULT 'PENDING' NOT NULL,
	resource_type VARCHAR(50),
	resource_id VARCHAR(100),
	response_snapshot JSONB,
	error_code VARCHAR(100),
	error_message TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_idempotent_operations_key UNIQUE (tenant_id, user_id, idempotency_key),
	CONSTRAINT chk_idempotent_operations_status CHECK (status IN ('PENDING', 'SUCCEEDED', 'FAILED')),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id),
	FOREIGN KEY(user_id) REFERENCES app_users (id)
)
""")
    op.execute("ALTER TABLE idempotent_operations ADD COLUMN IF NOT EXISTS payload_snapshot JSONB")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS idempotent_operations")
