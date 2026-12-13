"""agregar estado_gps a actividades

Revision ID: a3f1c9d27b10
Revises: 8746d90452a7
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a3f1c9d27b10'
down_revision: Union[str, Sequence[str], None] = '8746d90452a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Solo estructura. Los registros existentes se recalculan con
    # `python -m app.Scrips.recalcular_estado_gps` (ver README de la fase 3).
    op.add_column('actividades', sa.Column('estado_gps', sa.String(length=20), nullable=True))
    op.create_index(op.f('ix_actividades_estado_gps'), 'actividades', ['estado_gps'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_actividades_estado_gps'), table_name='actividades')
    op.drop_column('actividades', 'estado_gps')
