"""Add eur_amount to finances

Revision ID: 0002
Revises: 0001
Create Date: 2024-04-10

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add eur_amount column to finances table
    op.add_column('finances', sa.Column('eur_amount', sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    # Remove eur_amount column
    op.drop_column('finances', 'eur_amount')