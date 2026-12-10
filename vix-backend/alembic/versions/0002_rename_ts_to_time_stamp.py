"""rename vix_observations.ts to time_stamp

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rename(old: str, new: str) -> None:
    op.alter_column('vix_observations', old, new_column_name=new)
    # Keep the constraint name in line with the naming convention.
    op.execute(
        f'ALTER TABLE vix_observations RENAME CONSTRAINT '
        f'uq_vix_observations_{old} TO uq_vix_observations_{new}'
    )


def upgrade() -> None:
    """Upgrade schema."""
    _rename('ts', 'time_stamp')


def downgrade() -> None:
    """Downgrade schema."""
    _rename('time_stamp', 'ts')
