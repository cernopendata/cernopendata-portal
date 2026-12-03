"""Fix cold transfers without status."""

from alembic import op

# revision identifiers, used by Alembic.
revision = "1793809347"
down_revision = "1793712006"
branch_labels = ()
depends_on = None


def upgrade():
    """Upgrade database."""
    op.execute(
        "UPDATE cold_transfers_metadata"
        " SET status = 'FAILED', reason = 'Status could not be retrieved'"
        " WHERE status IS NULL AND finished IS NOT NULL"
    )


def downgrade():
    """Downgrade database."""
    op.execute(
        "UPDATE cold_transfers_metadata SET status = NULL, reason = NULL"
        " WHERE status = 'FAILED' AND reason = 'Status could not be retrieved'"
    )
