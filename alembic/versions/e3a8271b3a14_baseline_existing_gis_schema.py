"""baseline existing GIS schema

Revision ID: e3a8271b3a14
Revises: 
Create Date: 2026-12-23 22:25:53.701745
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = 'e3a8271b3a14'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    pass

def downgrade() -> None:
    pass
