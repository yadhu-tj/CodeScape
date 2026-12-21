"""Keep legacy snapshots readable without assuming their analysis inputs."""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("source_locator", "import_root", "analysis_version"):
        op.add_column("repos", sa.Column(name, sa.Text(), nullable=True))
    op.create_table(
        "snapshot_cleanup",
        sa.Column("repo_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("local_path", sa.String(500), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("snapshot_cleanup")
    for name in ("analysis_version", "import_root", "source_locator"):
        op.drop_column("repos", name)
