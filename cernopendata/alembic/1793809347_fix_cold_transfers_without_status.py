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
    op.execute(
        "UPDATE cold_requests_metadata AS requests"
        " SET num_failed_transfers = coalesce(totals.failed, 0), size = coalesce(totals.done_size, 0)"
        " FROM cold_requests_metadata AS all_requests"
        " LEFT JOIN (SELECT request_id, count(*) FILTER (WHERE status = 'FAILED') AS failed,"
        " sum(size) FILTER (WHERE status = 'DONE') AS done_size"
        " FROM cold_transfers_metadata GROUP BY request_id) AS totals"
        " ON totals.request_id = all_requests.id"
        " WHERE requests.id = all_requests.id"
    )


def downgrade():
    """Downgrade database."""
    op.execute(
        "UPDATE cold_transfers_metadata SET status = NULL, reason = NULL"
        " WHERE status = 'FAILED' AND reason = 'Status could not be retrieved'"
    )
