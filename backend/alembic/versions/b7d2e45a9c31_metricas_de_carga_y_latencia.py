"""metricas de carga y latencia

Revision ID: b7d2e45a9c31
Revises: a3f1c9d27b10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b7d2e45a9c31'
down_revision: Union[str, Sequence[str], None] = 'a3f1c9d27b10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('registros_carga', sa.Column('filas_leidas', sa.Integer(), nullable=True))
    op.add_column('registros_carga', sa.Column('duracion_ms', sa.Integer(), nullable=True))
    op.create_table(
        'metricas_endpoint',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('fecha', sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column('metodo', sa.String(length=10), nullable=False),
        sa.Column('ruta', sa.String(), nullable=False),
        sa.Column('estado_http', sa.Integer(), nullable=False),
        sa.Column('duracion_ms', sa.Float(), nullable=False),
    )
    op.create_index(op.f('ix_metricas_endpoint_fecha'), 'metricas_endpoint', ['fecha'])
    op.create_index(op.f('ix_metricas_endpoint_ruta'), 'metricas_endpoint', ['ruta'])
    op.create_index(op.f('ix_metricas_endpoint_id'), 'metricas_endpoint', ['id'])


def downgrade() -> None:
    op.drop_table('metricas_endpoint')
    op.drop_column('registros_carga', 'duracion_ms')
    op.drop_column('registros_carga', 'filas_leidas')
