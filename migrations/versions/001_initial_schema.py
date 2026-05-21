"""001 — Initial schema.

Tables:
- users          : authentication (bcrypt passwords, JWT)
- projects       : analytics projects with API keys
- events         : raw event log (CQRS write model)
- metric_buckets : pre-aggregated time-series (CQRS read model)
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── users ────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), unique=True, nullable=False, index=True),
        sa.Column("password_hash", sa.String(128), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ── projects ─────────────────────────────────────────────────
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), unique=True, nullable=False, index=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("api_key", sa.String(64), unique=True, nullable=False, index=True),
        sa.Column("api_key_prefix", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ── events ───────────────────────────────────────────────────
    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_name", sa.String(200), nullable=False),
        sa.Column("actor_id", sa.String(200), nullable=True),
        sa.Column("properties", postgresql.JSONB(), server_default="{}"),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_events_project_ts", "events", ["project_id", "timestamp"])
    op.create_index("ix_events_project_name_ts", "events", ["project_id", "event_name", "timestamp"])

    # ── metric_buckets ───────────────────────────────────────────
    op.create_table(
        "metric_buckets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_name", sa.String(200), nullable=False),
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), server_default="0"),
        sa.Column("unique_actors", sa.Integer(), server_default="0"),
        sa.Column("property_counts", postgresql.JSONB(), server_default="{}"),
    )
    op.create_index(
        "ix_metric_buckets_lookup",
        "metric_buckets",
        ["project_id", "event_name", "bucket_start"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("metric_buckets")
    op.drop_table("events")
    op.drop_table("projects")
    op.drop_table("users")
