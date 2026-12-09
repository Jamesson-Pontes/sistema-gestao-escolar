"""Add performance B-Tree indexes on enrollments, guardians, and notifications

Revision ID: a1b2c3d4e5f6
Revises: 1e87321be26b
Create Date: 2026-12-09 16:40:00.000000

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = '1e87321be26b'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        'ix_enrollments_student_status',
        'enrollments',
        ['student_id', 'status'],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        'ix_enrollments_class_status',
        'enrollments',
        ['school_class_id', 'status'],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        'ix_student_guardians_student_primary',
        'student_guardians',
        ['student_id', 'is_primary'],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        'ix_notifications_user_read',
        'notifications',
        ['user_id', 'read_at'],
        unique=False,
        if_not_exists=True,
    )


def downgrade():
    op.drop_index('ix_notifications_user_read', table_name='notifications', if_exists=True)
    op.drop_index('ix_student_guardians_student_primary', table_name='student_guardians', if_exists=True)
    op.drop_index('ix_enrollments_class_status', table_name='enrollments', if_exists=True)
    op.drop_index('ix_enrollments_student_status', table_name='enrollments', if_exists=True)
