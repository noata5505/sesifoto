"""expand pesanan gaya to 255

Revision ID: b8f4c12a9e31
Revises: 61c3122bbcb7
Create Date: 2026-12-12 22:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b8f4c12a9e31'
down_revision = '61c3122bbcb7'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('pesanan', schema=None) as batch_op:
        batch_op.alter_column(
            'gaya',
            existing_type=sa.String(length=120),
            type_=sa.String(length=255),
            existing_nullable=True,
        )


def downgrade():
    with op.batch_alter_table('pesanan', schema=None) as batch_op:
        batch_op.alter_column(
            'gaya',
            existing_type=sa.String(length=255),
            type_=sa.String(length=120),
            existing_nullable=True,
        )
