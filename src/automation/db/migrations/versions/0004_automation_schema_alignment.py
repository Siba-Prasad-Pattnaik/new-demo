"""Automation schema alignment

Revision ID: 9b1a2c3d4e5f
Revises: 0002_initial_schema_tables
Create Date: 2024-01-15 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '9b1a2c3d4e5f'
down_revision = '0002_initial_schema_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add missing columns, tables, constraints and indexes."""
    
    # 1. First check if processes table exists, if not create it
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    
    tables = inspector.get_table_names()
    
    # Create processes table if it doesn't exist
    if 'processes' not in tables:
        op.create_table('processes',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('name', sa.String(length=255), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('created_by_id', sa.Integer(), nullable=True),
            sa.Column('organization_id', sa.String(length=36), nullable=True),
            sa.Column('template_id', sa.String(length=36), nullable=True),
            sa.Column('status', sa.String(length=50), server_default='draft', nullable=False),
            sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
    
    # Create users table if it doesn't exist (for foreign keys)
    if 'users' not in tables:
        op.create_table('users',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('email', sa.String(length=255), nullable=False),
            sa.Column('first_name', sa.String(length=100), nullable=True),
            sa.Column('last_name', sa.String(length=100), nullable=True),
            sa.Column('role', sa.String(length=50), server_default='user', nullable=False),
            sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('email')
        )
    
    # Create process_versions table if it doesn't exist
    if 'process_versions' not in tables:
        op.create_table('process_versions',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('process_id', sa.String(length=36), nullable=False),
            sa.Column('version_number', sa.Integer(), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('created_by_id', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['process_id'], ['processes.id'], ),
            sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('process_id', 'version_number', name='uq_process_version')
        )
    
    # 2. Enhance existing tables with missing columns
    # Process table enhancements
    with op.batch_alter_table('processes', schema=None) as batch_op:
        # Add new columns with default values first
        batch_op.add_column(sa.Column('natural_language_description', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('release_mode', sa.String(length=20), nullable=False, server_default='private'))
        batch_op.add_column(sa.Column('template_based', sa.Boolean(), nullable=False, server_default='false'))
        batch_op.add_column(sa.Column('last_released_version_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('metrics_summary', postgresql.JSONB() if op.get_bind().dialect.name == 'postgresql' else sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('plan_completed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('bind_completed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('test_completed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('release_completed_at', sa.DateTime(), nullable=True))
        
        # Add foreign key constraint (after table creation)
        if 'last_released_version_id' in [col['name'] for col in inspector.get_columns('processes')]:
            batch_op.create_foreign_key(
                'fk_processes_last_released_version_id',
                'process_versions',
                ['last_released_version_id'],
                ['id']
            )
    
    # WorkQueueItem table enhancements
    with op.batch_alter_table('work_queue_items', schema=None) as batch_op:
        # Add new columns with default values
        batch_op.add_column(sa.Column('reference_number', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('status', sa.String(length=20), nullable=False, server_default='new'))
        batch_op.add_column(sa.Column('channel', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('processing_started_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('processing_completed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('error_message', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('sla_deadline', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('assignee_id', sa.Integer(), nullable=True))
        
        # Add unique constraint on reference_number
        batch_op.create_unique_constraint('uq_work_queue_items_reference_number', ['reference_number'])
        
        # Add foreign key constraint
        if 'users' in tables:
            batch_op.create_foreign_key(
                'fk_work_queue_items_assignee_id',
                'users',
                ['assignee_id'],
                ['id']
            )
    
    # EvidenceRecord table enhancements
    with op.batch_alter_table('evidence_records', schema=None) as batch_op:
        # Add new columns with default values
        batch_op.add_column(sa.Column('reference_number', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('document_type', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('file_path', sa.String(length=512), nullable=True))
        batch_op.add_column(sa.Column('file_mime_type', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('file_size_bytes', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('page_count', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('md5_hash', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('extraction_confidence', sa.Numeric(precision=3, scale=2), nullable=True))
        batch_op.add_column(sa.Column('validation_status', sa.String(length=20), nullable=False, server_default='pending'))
        batch_op.add_column(sa.Column('requires_review_reason', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('reviewed_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('reviewed_at', sa.DateTime(), nullable=True))
        
        # Add unique constraint on reference_number
        batch_op.create_unique_constraint('uq_evidence_records_reference_number', ['reference_number'])
        
        # Add foreign key constraint
        if 'users' in tables:
            batch_op.create_foreign_key(
                'fk_evidence_records_reviewed_by_id',
                'users',
                ['reviewed_by_id'],
                ['id']
            )
    
    # Create process_configurations table if not exists (from 0002)
    if 'process_configurations' in tables:
        with op.batch_alter_table('process_configurations', schema=None) as batch_op:
            batch_op.add_column(sa.Column('version', sa.Integer(), server_default='1', nullable=False))
            batch_op.add_column(sa.Column('is_template', sa.Boolean(), server_default='false', nullable=False))
            batch_op.add_column(sa.Column('complexity_level', sa.String(length=50), nullable=True))
            batch_op.add_column(sa.Column('estimated_hours', sa.Numeric(precision=5, scale=2), nullable=True))
    
    # 3. Create new tables
    
    # CaseAction table
    if 'case_actions' not in tables:
        op.create_table('case_actions',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('reference_number', sa.String(length=64), nullable=False),
            sa.Column('action_type', sa.String(length=50), nullable=False),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('due_date', sa.DateTime(), nullable=False),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.Column('assigned_to_id', sa.Integer(), nullable=True),
            sa.Column('created_by_id', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], ),
            sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('reference_number')
        )
    
    # FollowUp table
    if 'follow_ups' not in tables:
        op.create_table('follow_ups',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('reference_number', sa.String(length=64), nullable=False),
            sa.Column('follow_up_type', sa.String(length=50), nullable=False),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('due_date', sa.DateTime(), nullable=False),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.Column('recurring', sa.Boolean(), nullable=False, server_default='false'),
            sa.Column('recurrence_interval', sa.String(length=20), nullable=True),
            sa.Column('assigned_to_id', sa.Integer(), nullable=True),
            sa.Column('created_by_id', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], ),
            sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('reference_number')
        )
    
    # EmailThread table
    if 'email_threads' not in tables:
        op.create_table('email_threads',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('thread_id', sa.String(length=255), nullable=False),
            sa.Column('subject', sa.String(length=512), nullable=False),
            sa.Column('from_address', sa.String(length=255), nullable=False),
            sa.Column('to_addresses', sa.Text(), nullable=False),
            sa.Column('cc_addresses', sa.Text(), nullable=True),
            sa.Column('bcc_addresses', sa.Text(), nullable=True),
            sa.Column('body_html', sa.Text(), nullable=False),
            sa.Column('body_text', sa.Text(), nullable=False),
            sa.Column('received_at', sa.DateTime(), nullable=False),
            sa.Column('sent_at', sa.DateTime(), nullable=False),
            sa.Column('has_attachments', sa.Boolean(), nullable=False, server_default='false'),
            sa.Column('processed', sa.Boolean(), nullable=False, server_default='false'),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('thread_id')
        )
    
    # ExternalDataSource table
    if 'external_data_sources' not in tables:
        op.create_table('external_data_sources',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=255), nullable=False),
            sa.Column('source_type', sa.String(length=50), nullable=False),
            sa.Column('api_endpoint', sa.String(length=512), nullable=False),
            sa.Column('api_key_encrypted', sa.Text(), nullable=True),
            sa.Column('retry_count', sa.Integer(), nullable=False, server_default='3'),
            sa.Column('timeout_seconds', sa.Integer(), nullable=False, server_default='30'),
            sa.Column('circuit_breaker_enabled', sa.Boolean(), nullable=False, server_default='true'),
            sa.Column('circuit_breaker_threshold', sa.Integer(), nullable=False, server_default='5'),
            sa.Column('circuit_breaker_timeout', sa.Integer(), nullable=False, server_default='60'),
            sa.Column('last_successful_call', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
    
    # Dashboard table
    if 'dashboards' not in tables:
        op.create_table('dashboards',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=255), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('dashboard_type', sa.String(length=50), nullable=False),
            sa.Column('config_json', postgresql.JSONB() if op.get_bind().dialect.name == 'postgresql' else sa.JSON(), nullable=False),
            sa.Column('is_default', sa.Boolean(), nullable=False, server_default='false'),
            sa.Column('created_by_id', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ),
            sa.PrimaryKeyConstraint('id')
        )
    
    # 4. Create indexes
    
    # Composite index for work queue
    op.create_index('ix_work_queue_status_assignee_sla', 'work_queue_items', ['status', 'assignee_id', 'sla_deadline'])
    
    # Unique index on evidence_records.reference_number (already done with constraint, create index for performance)
    op.create_index('ix_evidence_records_reference_number', 'evidence_records', ['reference_number'], unique=True)
    
    # PostgreSQL-specific GIN/JSONB indexes
    if op.get_bind().dialect.name == 'postgresql':
        # GIN index for processes.metrics_summary
        op.create_index('ix_processes_metrics_summary', 'processes', ['metrics_summary'], postgresql_using='gin')
        
        # GIN index for dashboards.config_json
        op.create_index('ix_dashboards_config_json', 'dashboards', ['config_json'], postgresql_using='gin')
    
    # 5. Backfill any data if needed
    # Update all existing processes with default values
    if 'processes' in tables:
        op.execute("UPDATE processes SET release_mode = 'private' WHERE release_mode IS NULL")
        op.execute("UPDATE processes SET template_based = false WHERE template_based IS NULL")
    
    # Update all existing work_queue_items with default status
    if 'work_queue_items' in tables:
        op.execute("UPDATE work_queue_items SET status = 'new' WHERE status IS NULL")
    
    # Update all existing evidence_records with default validation_status
    if 'evidence_records' in tables:
        op.execute("UPDATE evidence_records SET validation_status = 'pending' WHERE validation_status IS NULL")


def downgrade() -> None:
    """Remove added columns, tables, constraints and indexes in reverse order."""
    
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()
    
    # 1. Drop indexes first
    if 'ix_evidence_records_reference_number' in [idx['name'] for idx in inspector.get_indexes('evidence_records')]:
        op.drop_index('ix_evidence_records_reference_number', table_name='evidence_records')
    
    if op.get_bind().dialect.name == 'postgresql':
        if 'ix_dashboards_config_json' in [idx['name'] for idx in inspector.get_indexes('dashboards')]:
            op.drop_index('ix_dashboards_config_json', table_name='dashboards')
        if 'ix_processes_metrics_summary' in [idx['name'] for idx in inspector.get_indexes('processes')]:
            op.drop_index('ix_processes_metrics_summary', table_name='processes')
    
    op.drop_index('ix_work_queue_status_assignee_sla', table_name='work_queue_items')
    
    # 2. Drop new tables
    if 'dashboards' in tables:
        op.drop_table('dashboards')
    if 'external_data_sources' in tables:
        op.drop_table('external_data_sources')
    if 'email_threads' in tables:
        op.drop_table('email_threads')
    if 'follow_ups' in tables:
        op.drop_table('follow_ups')
    if 'case_actions' in tables:
        op.drop_table('case_actions')
    
    # 3. Remove columns from evidence_records
    if 'evidence_records' in tables:
        with op.batch_alter_table('evidence_records', schema=None) as batch_op:
            if 'fk_evidence_records_reviewed_by_id' in [fk['name'] for fk in inspector.get_foreign_keys('evidence_records')]:
                batch_op.drop_constraint('fk_evidence_records_reviewed_by_id', type_='foreignkey')
            if 'uq_evidence_records_reference_number' in [con['name'] for con in inspector.get_unique_constraints('evidence_records')]:
                batch_op.drop_constraint('uq_evidence_records_reference_number', type_='unique')
            
            # Only drop columns that exist
            existing_columns = [col['name'] for col in inspector.get_columns('evidence_records')]
            for col_name in ['reviewed_at', 'reviewed_by_id', 'requires_review_reason', 'validation_status', 
                           'extraction_confidence', 'md5_hash', 'page_count', 'file_size_bytes', 
                           'file_mime_type', 'file_path', 'document_type', 'reference_number']:
                if col_name in existing_columns:
                    batch_op.drop_column(col_name)
    
    # 4. Remove columns from work_queue_items
    if 'work_queue_items' in tables:
        with op.batch_alter_table('work_queue_items', schema=None) as batch_op:
            if 'fk_work_queue_items_assignee_id' in [fk['name'] for fk in inspector.get_foreign_keys('work_queue_items')]:
                batch_op.drop_constraint('fk_work_queue_items_assignee_id', type_='foreignkey')
            if 'uq_work_queue_items_reference_number' in [con['name'] for con in inspector.get_unique_constraints('work_queue_items')]:
                batch_op.drop_constraint('uq_work_queue_items_reference_number', type_='unique')
            
            existing_columns = [col['name'] for col in inspector.get_columns('work_queue_items')]
            for col_name in ['assignee_id', 'sla_deadline', 'error_message', 'processing_completed_at', 
                           'processing_started_at', 'channel', 'status', 'reference_number']:
                if col_name in existing_columns:
                    batch_op.drop_column(col_name)
    
    # 5. Remove columns from processes
    if 'processes' in tables:
        with op.batch_alter_table('processes', schema=None) as batch_op:
            if 'fk_processes_last_released_version_id' in [fk['name'] for fk in inspector.get_foreign_keys('processes')]:
                batch_op.drop_constraint('fk_processes_last_released_version_id', type_='foreignkey')
            
            existing_columns = [col['name'] for col in inspector.get_columns('processes')]
            for col_name in ['release_completed_at', 'test_completed_at', 'bind_completed_at', 
                           'plan_completed_at', 'metrics_summary', 'last_released_version_id', 
                           'template_based', 'release_mode', 'natural_language_description']:
                if col_name in existing_columns:
                    batch_op.drop_column(col_name)
    
    # 6. Remove columns from process_configurations
    if 'process_configurations' in tables:
        with op.batch_alter_table('process_configurations', schema=None) as batch_op:
            existing_columns = [col['name'] for col in inspector.get_columns('process_configurations')]
            for col_name in ['estimated_hours', 'complexity_level', 'is_template', 'version']:
                if col_name in existing_columns:
                    batch_op.drop_column(col_name)
    
    # 7. Drop tables we created if they exist
    if 'process_versions' in tables:
        op.drop_table('process_versions')
    if 'users' in tables:
        op.drop_table('users')
    if 'processes' in tables and 'processes' not in ['process_configurations', 'work_queue_items', 'evidence_records']:
        # Only drop processes if it was created by us (not one of the original tables)
        original_tables = ['process_configurations', 'work_queue_items', 'evidence_records']
        if 'processes' not in original_tables:
            op.drop_table('processes')