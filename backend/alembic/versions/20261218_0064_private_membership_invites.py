"""Private membership invitation codes, limited quotas, invite redemptions, bonus points and no-threshold coupons."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261218_0064"
down_revision = "20261213_0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "member_invite_codes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.String(24), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="platform"),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("label", sa.String(80), nullable=False, server_default=""),
        sa.Column("max_uses", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reward_points", sa.Integer(), nullable=False, server_default="200"),
        sa.Column("inviter_reward_points", sa.Integer(), nullable=False, server_default="300"),
        sa.Column("welcome_coupon_campaign_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("coupon_campaigns.id", ondelete="SET NULL"), nullable=True),
        sa.Column("inviter_coupon_campaign_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("coupon_campaigns.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("code", name="uq_member_invite_codes_code"),
        sa.CheckConstraint("kind IN ('platform','member')", name="ck_member_invite_codes_kind"),
        sa.CheckConstraint("max_uses >= 1 AND used_count >= 0", name="ck_member_invite_codes_uses"),
        sa.CheckConstraint("reward_points >= 0 AND inviter_reward_points >= 0", name="ck_member_invite_codes_points"),
    )
    op.create_index("ix_member_invite_codes_kind_created", "member_invite_codes", ["kind", "created_at"])
    op.create_index(
        "uq_member_invite_codes_personal_owner",
        "member_invite_codes",
        ["owner_user_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'member' AND owner_user_id IS NOT NULL"),
    )

    op.create_table(
        "member_invite_redemptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("invite_code_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("member_invite_codes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("inviter_user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invitee_user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invitee_points_granted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("inviter_points_granted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invitee_coupon_claim_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("inviter_coupon_claim_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("invitee_user_id", name="uq_member_invite_redemptions_invitee"),
    )
    op.create_index("ix_member_invite_redemptions_inviter", "member_invite_redemptions", ["inviter_user_id", "created_at"])
    op.create_index("ix_member_invite_redemptions_code", "member_invite_redemptions", ["invite_code_id", "created_at"])

    op.add_column("consumer_memberships", sa.Column("status", sa.String(16), nullable=False, server_default="active"))
    op.add_column("consumer_memberships", sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("consumer_memberships", sa.Column("invite_code_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("consumer_memberships", sa.Column("invite_quota", sa.Integer(), nullable=False, server_default="5"))
    op.add_column("consumer_memberships", sa.Column("invites_used", sa.Integer(), nullable=False, server_default="0"))
    op.create_foreign_key(
        "fk_consumer_memberships_invited_by",
        "consumer_memberships",
        "users",
        ["invited_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_consumer_memberships_invite_code",
        "consumer_memberships",
        "member_invite_codes",
        ["invite_code_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_consumer_memberships_status",
        "consumer_memberships",
        "status IN ('active','suspended')",
    )
    op.create_check_constraint(
        "ck_consumer_memberships_quota",
        "consumer_memberships",
        "invite_quota >= 0 AND invites_used >= 0",
    )
    op.create_index("ix_consumer_memberships_invited_by", "consumer_memberships", ["invited_by_user_id"])

    # Allow bonus point grants (welcome / referral) without tying to a merchant order.
    op.alter_column("consumer_point_grants", "merchant_order_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column("consumer_point_grants", sa.Column("source_kind", sa.String(24), nullable=False, server_default="order"))
    op.add_column("consumer_point_grants", sa.Column("source_ref_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index(
        "uq_point_grants_source_ref",
        "consumer_point_grants",
        ["user_id", "source_kind", "source_ref_id"],
        unique=True,
        postgresql_where=sa.text("source_ref_id IS NOT NULL"),
    )

    # Allow no-threshold fixed-amount coupons (minimum_cents = 0, discount_cents > 0) for private invite rewards.
    op.drop_constraint("ck_coupon_campaign_rules", "coupon_campaigns", type_="check")
    op.create_check_constraint(
        "ck_coupon_campaign_rules",
        "coupon_campaigns",
        "quantity_limit > 0 AND minimum_cents >= 0 AND ends_at > starts_at AND ("
        "(discount_bps IS NULL AND discount_cents > 0 AND max_discount_cents IS NULL AND (minimum_cents = 0 OR (minimum_cents > 1 AND minimum_cents > discount_cents))) OR "
        "(discount_bps BETWEEN 100 AND 9900 AND discount_cents = 0 AND max_discount_cents > 0 AND minimum_cents > 1))",
    )


def downgrade() -> None:
    op.drop_constraint("ck_coupon_campaign_rules", "coupon_campaigns", type_="check")
    op.create_check_constraint(
        "ck_coupon_campaign_rules",
        "coupon_campaigns",
        "quantity_limit > 0 AND minimum_cents > 1 AND ends_at > starts_at AND ("
        "(discount_bps IS NULL AND discount_cents > 0 AND minimum_cents > discount_cents AND max_discount_cents IS NULL) OR "
        "(discount_bps BETWEEN 100 AND 9900 AND discount_cents = 0 AND max_discount_cents > 0))",
    )

    op.drop_index("uq_point_grants_source_ref", table_name="consumer_point_grants")
    op.drop_column("consumer_point_grants", "source_ref_id")
    op.drop_column("consumer_point_grants", "source_kind")
    op.alter_column("consumer_point_grants", "merchant_order_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    op.drop_index("ix_consumer_memberships_invited_by", table_name="consumer_memberships")
    op.drop_constraint("ck_consumer_memberships_quota", "consumer_memberships", type_="check")
    op.drop_constraint("ck_consumer_memberships_status", "consumer_memberships", type_="check")
    op.drop_constraint("fk_consumer_memberships_invite_code", "consumer_memberships", type_="foreignkey")
    op.drop_constraint("fk_consumer_memberships_invited_by", "consumer_memberships", type_="foreignkey")
    op.drop_column("consumer_memberships", "invites_used")
    op.drop_column("consumer_memberships", "invite_quota")
    op.drop_column("consumer_memberships", "invite_code_id")
    op.drop_column("consumer_memberships", "invited_by_user_id")
    op.drop_column("consumer_memberships", "status")

    op.drop_index("ix_member_invite_redemptions_code", table_name="member_invite_redemptions")
    op.drop_index("ix_member_invite_redemptions_inviter", table_name="member_invite_redemptions")
    op.drop_table("member_invite_redemptions")

    op.drop_index("uq_member_invite_codes_personal_owner", table_name="member_invite_codes")
    op.drop_index("ix_member_invite_codes_kind_created", table_name="member_invite_codes")
    op.drop_table("member_invite_codes")
