"""Add genres to movie and tv_season

Revision ID: c5e6f7a8b9c0
Revises: b4d5e6f7a8b9
Create Date: 2026-12-24 23:41:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c5e6f7a8b9c0'
down_revision = 'b4d5e6f7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('movie', schema=None) as batch_op:
        batch_op.add_column(sa.Column('genres', sa.Text(), nullable=True))

    with op.batch_alter_table('tv_season', schema=None) as batch_op:
        batch_op.add_column(sa.Column('genres', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('tv_season', schema=None) as batch_op:
        batch_op.drop_column('genres')

    with op.batch_alter_table('movie', schema=None) as batch_op:
        batch_op.drop_column('genres')
