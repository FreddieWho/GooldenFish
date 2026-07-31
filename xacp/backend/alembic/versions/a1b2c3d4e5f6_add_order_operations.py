"""add order_operations table

Revision ID: a1b2c3d4e5f6
Revises: 4b74667b41c3
Create Date: 2026-07-30 11:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import Text
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '4b74667b41c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('order_operations',
    sa.Column('order_id', sa.String(length=26), nullable=False),
    sa.Column('operation_type', sa.String(length=30), nullable=False),
    sa.Column('idempotency_key', sa.String(length=64), nullable=False),
    sa.Column('request_jsonb', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('response_jsonb', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('initiated_by', sa.String(length=50), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('order_id', 'idempotency_key', name='uq_orderop_order_idem')
    )
    op.create_index(op.f('ix_order_operations_idempotency_key'), 'order_operations', ['idempotency_key'], unique=False)
    op.create_index(op.f('ix_order_operations_order_id'), 'order_operations', ['order_id'], unique=False)
    op.create_index(op.f('ix_order_operations_operation_type'), 'order_operations', ['operation_type'], unique=False)
    op.create_index(op.f('ix_order_operations_status'), 'order_operations', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_order_operations_status'), table_name='order_operations')
    op.drop_index(op.f('ix_order_operations_operation_type'), table_name='order_operations')
    op.drop_index(op.f('ix_order_operations_order_id'), table_name='order_operations')
    op.drop_index(op.f('ix_order_operations_idempotency_key'), table_name='order_operations')
    op.drop_table('order_operations')
