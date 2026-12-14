"""Persist task status messages and alert node names

Revision ID: 015_task_status_and_alert_node
Revises: 014_edge_upgrade_status
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op


revision = '015_task_status_and_alert_node'
down_revision = '014_edge_upgrade_status'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table('tasks'):
        names = {col['name'] for col in insp.get_columns('tasks')}
        if 'status_message' not in names:
            with op.batch_alter_table('tasks') as batch:
                batch.add_column(sa.Column('status_message', sa.Text(), nullable=True))
    if insp.has_table('alerts'):
        names = {col['name'] for col in insp.get_columns('alerts')}
        if 'node_name' not in names:
            with op.batch_alter_table('alerts') as batch:
                batch.add_column(sa.Column('node_name', sa.String(length=100), nullable=True))


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table('alerts') and 'node_name' in {
        col['name'] for col in insp.get_columns('alerts')
    }:
        with op.batch_alter_table('alerts') as batch:
            batch.drop_column('node_name')
    if insp.has_table('tasks') and 'status_message' in {
        col['name'] for col in insp.get_columns('tasks')
    }:
        with op.batch_alter_table('tasks') as batch:
            batch.drop_column('status_message')
