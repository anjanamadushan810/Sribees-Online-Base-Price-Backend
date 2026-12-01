"""ORM mappings of the tables created in alembic/versions. The migrations are the source of
truth; mappings list only what the code uses."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Branch(Base):
    __tablename__ = "branches"

    branch_id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    online_branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_head_office: Mapped[bool] = mapped_column(Boolean, default=False)  # 0012
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(150))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    all_branches: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()

    branches: Mapped[list[Branch]] = relationship(secondary="user_branches", lazy="selectin")


class UserBranch(Base):
    __tablename__ = "user_branches"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), primary_key=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"), primary_key=True
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    session_id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"))
    refresh_hash: Mapped[str] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Supplier(Base):
    __tablename__ = "suppliers"

    supplier_id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(150))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    price_list_header: Mapped[str] = mapped_column(Text, default="")
    price_list_footer: Mapped[str] = mapped_column(Text, default="")
    # Master data Finance needs, entered once here (migration 0010).
    code: Mapped[str] = mapped_column(String(20))
    contact_name: Mapped[str | None] = mapped_column(String(150))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    credit_days: Mapped[int] = mapped_column(Integer, default=0)
    is_related_party: Mapped[bool] = mapped_column(Boolean, default=False)
    bank_name: Mapped[str | None] = mapped_column(String(100))
    bank_branch: Mapped[str | None] = mapped_column(String(100))
    bank_account_name: Mapped[str | None] = mapped_column(String(150))
    bank_account_no: Mapped[str | None] = mapped_column(String(40))
    # 0030: 'wholesale' | 'fulfilment_partner' (fills a branch's orders; plan fulfilment-partner)
    kind: Mapped[str] = mapped_column(String(20), default="wholesale")

    users: Mapped[list["SupplierUser"]] = relationship(
        back_populates="supplier", lazy="selectin", order_by="SupplierUser.created_at"
    )


class SupplierUser(Base):
    __tablename__ = "supplier_users"

    supplier_user_id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id")
    )
    phone: Mapped[str] = mapped_column(String(12))
    full_name: Mapped[str] = mapped_column(String(150))
    language: Mapped[str] = mapped_column(String(2), default="si")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    # Email + password sign-in (migration 0011); the hash is argon2, never the password.
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(Text)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    supplier: Mapped[Supplier] = relationship(back_populates="users", lazy="selectin")


class SupplierOtp(Base):
    __tablename__ = "supplier_otps"

    otp_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    phone: Mapped[str] = mapped_column(String(12))
    supplier_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id")
    )
    code_hash: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupplierSession(Base):
    __tablename__ = "supplier_sessions"

    session_id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id")
    )
    refresh_hash: Mapped[str] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Signed in with an email + password (not an SMS code): a temporary password applies.
    via_password: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_at: Mapped[datetime] = _created()
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    supplier_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id")
    )
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(64))


# ---------------------------------------------------------------- supplier catalogue (0002)
class SupplierSection(Base):
    __tablename__ = "supplier_sections"

    section_id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id")
    )
    title: Mapped[str] = mapped_column(String(150))
    notes: Mapped[list] = mapped_column(JSONB, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SupplierProduct(Base):
    __tablename__ = "supplier_products"

    product_id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    section_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    heading: Mapped[str] = mapped_column(String(200))
    notes_before: Mapped[list] = mapped_column(JSONB, default=list)
    notes_after: Mapped[list] = mapped_column(JSONB, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SupplierOffer(Base):
    __tablename__ = "supplier_offers"

    offer_id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    label: Mapped[str] = mapped_column(String(120), default="")
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    units_per_box: Mapped[int | None] = mapped_column(Integer)
    extra: Mapped[list] = mapped_column(JSONB, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    held_reason: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SupplierOfferPrice(Base):
    __tablename__ = "supplier_offer_prices"

    history_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    offer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    units_per_box: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(10))
    supplier_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    changed_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- matching (0003)
class OnlineProduct(Base):
    __tablename__ = "online_products"

    online_product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    sku: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(255))
    name_si: Mapped[str | None] = mapped_column(String(255))
    display_size: Mapped[str | None] = mapped_column(String(80))
    display_size_unit: Mapped[str | None] = mapped_column(String(32))
    size_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    size_kind: Mapped[str | None] = mapped_column(String(8))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    image_url: Mapped[str | None] = mapped_column(String(500))  # main photo (migration 0020)
    weight_grams: Mapped[int | None] = mapped_column(Integer)  # courier weight (0022)
    expiry_alert_days: Mapped[int | None] = mapped_column(Integer)  # from Online (0028)
    stock_mode: Mapped[str | None] = mapped_column(String(8))  # unit/loose/packed (0030)
    synced_at: Mapped[datetime] = _created()


class OnlineVariant(Base):
    __tablename__ = "online_variants"

    online_variant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    online_product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_products.online_product_id"))
    sku: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(120), default="")
    weight_grams: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class OfferMatch(Base):
    __tablename__ = "offer_matches"

    match_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    offer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_products.online_product_id"))
    online_variant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_variants.online_variant_id"))
    status: Mapped[str] = mapped_column(String(10))
    score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class SyncState(Base):
    __tablename__ = "sync_state"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------- orders (0004)
class SupplyOrder(Base):
    __tablename__ = "supply_orders"

    order_id: Mapped[uuid.UUID] = _uuid_pk()
    order_no: Mapped[str] = mapped_column(String(20), server_default=FetchedValue())
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    status: Mapped[str] = mapped_column(String(10), default="draft")
    note: Mapped[str | None] = mapped_column(Text)
    delivery_charge: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    supplier_note: Mapped[str | None] = mapped_column(Text)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    cancel_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supplier_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # 0006: Finance's answer (ORDER_APPROVAL=finance)
    finance_po_no: Mapped[str | None] = mapped_column(String(20))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_name: Mapped[str | None] = mapped_column(String(150))
    # 0012: back-order closed by hand (decision 31)
    rest_closed_reason: Mapped[str | None] = mapped_column(Text)
    rest_closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rest_closed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    is_quick_buy: Mapped[bool] = mapped_column(Boolean, default=False)  # 0017
    is_auto_draft: Mapped[bool] = mapped_column(Boolean, default=False)  # 0024

    lines: Mapped[list["SupplyOrderLine"]] = relationship(
        lazy="selectin", order_by="SupplyOrderLine.heading", cascade="all, delete-orphan")


class SupplyOrderLine(Base):
    __tablename__ = "supply_order_lines"

    line_id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supply_orders.order_id"))
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    offer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # old lines only
    added_at_receiving: Mapped[bool] = mapped_column(Boolean, default=False)  # migration 0023
    online_product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    online_variant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    heading: Mapped[str] = mapped_column(String(200))
    label: Mapped[str] = mapped_column(String(120), default="")
    boxes: Mapped[int] = mapped_column(Integer)
    units_per_box: Mapped[int] = mapped_column(Integer)
    units: Mapped[int] = mapped_column(Integer, Computed("boxes * units_per_box"))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    line_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), Computed("boxes * units_per_box * unit_price"))


class BasePrice(Base):
    __tablename__ = "base_prices"

    base_price_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    online_product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_variant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # FINAL: delivered to our store
    # the normal base price, before transport, over paid + free units (0033); empty on older rows
    pre_transport_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    bill_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # as billed (0022)
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    recorded_at: Mapped[datetime] = _created()
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OutboxEvent(Base):
    __tablename__ = "supply_outbox"

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), server_default=FetchedValue())


class FeedState(Base):
    __tablename__ = "feed_state"

    feed: Mapped[str] = mapped_column(String(20), primary_key=True)
    last_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    gaps: Mapped[dict] = mapped_column(JSONB, default=dict)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = _created()


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    feed: Mapped[str] = mapped_column(String(20))
    seq: Mapped[int] = mapped_column(BigInteger)
    event_type: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(12))
    processed_at: Mapped[datetime] = _created()


class SupplierDevice(Base):
    """0007: a phone's FCM token, tied to the supplier session that registered it."""

    __tablename__ = "supplier_devices"

    token: Mapped[str] = mapped_column(String(400), primary_key=True)
    supplier_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id"))
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_sessions.session_id"))
    platform: Mapped[str] = mapped_column(String(20), default="android")
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = _created()


# ======================================================================= stock (0012)
# Moved from Finance with the same columns (joint-go-live plan, phase B). journal_id
# columns hold the id of the journal.requested event Finance posts from.
class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    description: Mapped[str] = mapped_column(String(300))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocCounter(Base):
    __tablename__ = "doc_counters"

    prefix: Mapped[str] = mapped_column(String(10), primary_key=True)
    next_no: Mapped[int] = mapped_column(Integer, default=1)


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    sku: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(255))
    unit: Mapped[str] = mapped_column(String(10), default="each")
    track_expiry: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    category: Mapped[str | None] = mapped_column(String(100))
    # 0014: unit / loose (kg) / packed (this row is one pack size of parent_product_id)
    stock_mode: Mapped[str] = mapped_column(
        String(8),
        default=lambda ctx: "loose" if ctx.get_current_parameters().get("unit") == "kg" else "unit",
    )
    parent_product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.product_id")
    )
    weight_grams: Mapped[int | None] = mapped_column(Integer)
    online_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # 0016: sellable (Online's) / bulk (repacked only, kg) / material (bags, labels)
    kind: Mapped[str] = mapped_column(String(10), default="sellable")
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))


class StockBatch(Base):
    __tablename__ = "stock_batches"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    batch_no: Mapped[str] = mapped_column(String(30))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.product_id")
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id")
    )
    received_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    qty_received: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    qty_on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"))
    value_on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    status: Mapped[str] = mapped_column(String(12), default="available")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockMove(Base):
    __tablename__ = "stock_moves"

    move_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id")
    )
    move_date: Mapped[date] = mapped_column(Date)
    move_type: Mapped[str] = mapped_column(String(20))
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    doc_type: Mapped[str] = mapped_column(String(20))
    doc_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    journal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockTransfer(Base):
    __tablename__ = "stock_transfers"

    transfer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    transfer_no: Mapped[str] = mapped_column(String(20))
    from_branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id")
    )
    to_branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id")
    )
    status: Mapped[str] = mapped_column(String(20))
    shipped_date: Mapped[date] = mapped_column(Date)
    received_date: Mapped[date | None] = mapped_column(Date)
    value_shipped: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    value_received: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    shipped_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    received_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    ship_journal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )
    receive_journal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )
    adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_adjustments.adjustment_id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["TransferLine"]] = relationship(
        lazy="selectin", order_by="TransferLine.line_no"
    )


class TransferLine(Base):
    __tablename__ = "transfer_lines"

    transfer_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    transfer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_transfers.transfer_id")
    )
    line_no: Mapped[int] = mapped_column(SmallInteger)
    from_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id")
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    qty_received: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    to_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id")
    )


class StockAdjustment(Base):
    __tablename__ = "stock_adjustments"

    adjustment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    adjustment_no: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id")
    )
    kind: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(20))
    adjustment_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_reason: Mapped[str | None] = mapped_column(String(500))
    journal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["AdjustmentLine"]] = relationship(
        lazy="selectin", order_by="AdjustmentLine.line_no"
    )


class AdjustmentLine(Base):
    __tablename__ = "adjustment_lines"

    adjustment_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    adjustment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_adjustments.adjustment_id")
    )
    line_no: Mapped[int] = mapped_column(SmallInteger)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id")
    )
    qty_change: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # 0034: counted by scanning this box QR; posting moves the box's units_out
    label: Mapped[str | None] = mapped_column(String(10), ForeignKey("labels.number"))


class StockCount(Base):
    __tablename__ = "stock_counts"

    count_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    count_no: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id")
    )
    count_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id")
    )
    adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_adjustments.adjustment_id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["CountLine"]] = relationship(lazy="selectin")


class CountLine(Base):
    __tablename__ = "count_lines"

    count_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_counts.count_id"), primary_key=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"), primary_key=True
    )
    system_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    counted_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))


# ---------------------------------------------------------------- online feed (0007)


class Receipt(Base):
    """0012: goods received against an order (replaces Finance's GRN)."""

    __tablename__ = "receipts"

    receipt_id: Mapped[uuid.UUID] = _uuid_pk()
    receipt_no: Mapped[str] = mapped_column(String(20))
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supply_orders.order_id"))
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    received_date: Mapped[date] = mapped_column(Date)
    invoice_no: Mapped[str | None] = mapped_column(String(60))
    invoice_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    transport_charge: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    # the bill's discount spread over its lines (0032): printed prices minus the invoice total
    bill_discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    journal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    received_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()

    lines: Mapped[list["ReceiptLine"]] = relationship(
        lazy="selectin", order_by="ReceiptLine.line_no")


class ReceiptLine(Base):
    __tablename__ = "receipt_lines"

    receipt_line_id: Mapped[uuid.UUID] = _uuid_pk()
    receipt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipts.receipt_id"))
    line_no: Mapped[int] = mapped_column(SmallInteger)
    order_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supply_order_lines.line_id"))
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.product_id"))
    units: Mapped[int] = mapped_column(Integer)
    free_units: Mapped[int] = mapped_column(Integer, default=0)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    line_value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    expiry_date: Mapped[date | None] = mapped_column(Date)
    mfg_date: Mapped[date | None] = mapped_column(Date)
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    landed_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))  # 0018
    # prices staff set for the shop at receiving (0022); empty = Online keeps its own
    listed_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    selling_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    hold: Mapped[bool] = mapped_column(Boolean, default=False)  # 0029: kept aside without QR
    damaged: Mapped[bool] = mapped_column(Boolean, default=False)  # 0031: set aside, no QR


class StockRelease(Base):
    """0029: QR labels stuck on held units; that many go into the shop and Online."""

    __tablename__ = "stock_releases"

    release_id: Mapped[uuid.UUID] = _uuid_pk()
    receipt_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_lines.receipt_line_id"))
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    units: Mapped[int] = mapped_column(Integer)
    send_status: Mapped[str] = mapped_column(String(10), default="off")
    send_reason: Mapped[str | None] = mapped_column(String(300))
    send_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class OnlineStockSend(Base):
    """0022: whether SRIBEESonline holds a received line's stock yet."""

    __tablename__ = "online_stock_sends"

    receipt_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_lines.receipt_line_id"), primary_key=True)
    receipt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipts.receipt_id"))
    status: Mapped[str] = mapped_column(String(10), default="pending")
    reason: Mapped[str | None] = mapped_column(String(300))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class FinancePeriod(Base):
    """0013: a Finance month and whether it is closed (from Finance's events)."""

    __tablename__ = "finance_periods"

    period_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10))
    updated_at: Mapped[datetime] = _created()


# ======================================================================= QR labels (0014)
class LabelRange(Base):
    """A printed run of label numbers (one PDF of A4 sticker sheets)."""

    __tablename__ = "label_ranges"

    range_id: Mapped[uuid.UUID] = _uuid_pk()
    range_no: Mapped[str] = mapped_column(String(20))
    first_body: Mapped[int] = mapped_column(BigInteger)
    last_body: Mapped[int] = mapped_column(BigInteger)
    count: Mapped[int] = mapped_column(Integer)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    cols: Mapped[int] = mapped_column(Integer)
    rows: Mapped[int] = mapped_column(Integer)
    printed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()


class Label(Base):
    """One sticker: printed -> linked (to one batch, for ever) -> used (packed) / void."""

    __tablename__ = "labels"

    number: Mapped[str] = mapped_column(String(10), primary_key=True)
    range_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("label_ranges.range_id"))
    status: Mapped[str] = mapped_column(String(8), default="printed")
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    linked_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_ref: Mapped[str | None] = mapped_column(String(80))
    # 0034: one QR per box -- pieces this QR covers, and pieces gone from it
    units: Mapped[int] = mapped_column(Integer, default=1)
    units_out: Mapped[int] = mapped_column(Integer, default=0)


class Pick(Base):
    """0015: one scanned label on one Online order line (pack scan, phase E)."""

    __tablename__ = "picks"

    pick_id: Mapped[uuid.UUID] = _uuid_pk()
    online_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    order_number: Mapped[str | None] = mapped_column(String(40))
    order_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.product_id"))
    label: Mapped[str] = mapped_column(String(10), ForeignKey("labels.number"))
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    by_weight: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="picked")
    picked_by: Mapped[str | None] = mapped_column(String(120))
    picked_at: Mapped[datetime] = _created()
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    move_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("stock_moves.move_id"))
    return_move_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("stock_moves.move_id"))
    journal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    qty_returned: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"))
    from_box: Mapped[bool] = mapped_column(Boolean, default=False)  # 0034: a box QR pick


class OnlineEventFailure(Base):
    """0016: an Online order event Supply could not apply (kept for staff to retry)."""

    __tablename__ = "online_event_failures"

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(String(40))
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    error: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))


class ReceiptPhoto(Base):
    """0023: the supplier's bill, photographed at receiving."""

    __tablename__ = "receipt_photos"

    receipt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipts.receipt_id"), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(20))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    uploaded_at: Mapped[datetime] = _created()


class ProductBarcode(Base):
    """0025: a pack's printed EAN/UPC -> one of our Online pack sizes."""

    __tablename__ = "product_barcodes"

    barcode: Mapped[str] = mapped_column(String(14), primary_key=True)
    online_variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_variants.online_variant_id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    updated_at: Mapped[datetime] = _created()


# ======================================================================= receipt drafts (0026)
class ReceiptDraft(Base):
    __tablename__ = "receipt_drafts"

    draft_id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supply_orders.order_id"))
    status: Mapped[str] = mapped_column(String(10), default="open")
    receipt_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipts.receipt_id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()
    closed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReceiptDraftLine(Base):
    __tablename__ = "receipt_draft_lines"

    draft_line_id: Mapped[uuid.UUID] = _uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_drafts.draft_id"))
    order_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supply_order_lines.line_id"))
    online_variant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_variants.online_variant_id"))
    barcode: Mapped[str | None] = mapped_column(String(14))
    units: Mapped[int] = mapped_column(Integer)
    free_units: Mapped[int] = mapped_column(Integer, default=0)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    expiry_date: Mapped[date | None] = mapped_column(Date)  # 0031: optional when damaged
    mfg_date: Mapped[date | None] = mapped_column(Date)
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    listed_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    selling_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    hold: Mapped[bool] = mapped_column(Boolean, default=False)  # 0029: kept aside without QR
    damaged: Mapped[bool] = mapped_column(Boolean, default=False)  # 0031: set aside, no QR
    box_size: Mapped[int | None] = mapped_column(Integer)  # 0034: pieces per box QR
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()


class ReceiptDraftLabel(Base):
    __tablename__ = "receipt_draft_labels"

    number: Mapped[str] = mapped_column(String(10), ForeignKey("labels.number"),
                                        primary_key=True)
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_drafts.draft_id"))
    draft_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_draft_lines.draft_line_id", ondelete="SET NULL"))
    reserved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    reserved_at: Mapped[datetime] = _created()
    units: Mapped[int] = mapped_column(Integer, default=1)  # 0034: a box QR covers several


class PriceReview(Base):
    """0027: a delivered batch's new shop price, waiting for the branch manager."""

    __tablename__ = "price_reviews"

    receipt_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_lines.receipt_line_id"), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    online_batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_variant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    base_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    old_listed_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    old_selling_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    listed_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    selling_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    final_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reason: Mapped[str | None] = mapped_column(String(300))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class MainSupplier(Base):
    """0024: the supplier staff chose for an item's automatic orders."""

    __tablename__ = "main_suppliers"

    online_variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_variants.online_variant_id"), primary_key=True)
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    set_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"))
    set_at: Mapped[datetime] = _created()


class ReorderRun(Base):
    """0024: one reorder run for a branch and what it did."""

    __tablename__ = "reorder_runs"

    run_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    ran_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    ran_at: Mapped[datetime] = _created()
    result: Mapped[dict] = mapped_column(JSONB)



# ================================================================ fulfilment partner (0030)
class SupplierBranch(Base):
    """The branch a fulfilment partner serves (one partner per branch)."""

    __tablename__ = "supplier_branches"

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"), primary_key=True)
    # F2: an Our Store product the branch has run out of goes to the partner too. Off until
    # the branch's stock in Supply is complete (go-live count), else it would send goods
    # the shelf still holds.
    fills_store_shortfall: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = _created()


class OnlineBranchListing(Base):
    """An Online product a branch sells, and how it gets it (Online's sourcing_group:
    'store' | 'external_daily' | 'external_slow' | None = unclassified)."""

    __tablename__ = "online_branch_listings"

    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"), primary_key=True)
    online_product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_products.online_product_id"), primary_key=True)
    sourcing_group: Mapped[str | None] = mapped_column(String(20))
    synced_at: Mapped[datetime] = _created()


class PartnerItem(Base):
    """A partner's price to us and stock count for one pack size at one branch. The
    partner's own cost is never asked for (F5)."""

    __tablename__ = "partner_items"

    item_id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    online_product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_products.online_product_id"))
    online_variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("online_variants.online_variant_id"))
    price_to_us: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    stock_qty: Mapped[int] = mapped_column(Integer, default=0)
    online_stock_sent: Mapped[int | None] = mapped_column(Integer)  # last count Online took
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PartnerPriceChange(Base):
    """A price change by the partner: applies at once, staff see it as an alert (F10)."""

    __tablename__ = "partner_price_changes"

    change_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("partner_items.item_id"))
    kind: Mapped[str] = mapped_column(String(10), default="to_us")  # to_us | customer
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    old_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    new_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id"))
    changed_at: Mapped[datetime] = _created()
    seen_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FulfilmentRequest(Base):
    """What one Online order needs from the branch's fulfilment partner (FR-000001)."""

    __tablename__ = "fulfilment_requests"

    request_id: Mapped[uuid.UUID] = _uuid_pk()
    request_no: Mapped[str] = mapped_column(String(20))
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    online_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    order_number: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(10), default="new")
    customer_name: Mapped[str | None] = mapped_column(String(200))
    customer_phone: Mapped[str | None] = mapped_column(String(30))
    alternate_phone: Mapped[str | None] = mapped_column(String(30))
    delivery_address: Mapped[str | None] = mapped_column(Text)
    order_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    booked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # P4
    supply_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supply_orders.order_id"))
    order_closed: Mapped[str | None] = mapped_column(String(12))  # cancelled | rto
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unscanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    excluded_reason: Mapped[str | None] = mapped_column(String(300))

    lines: Mapped[list["FulfilmentLine"]] = relationship(
        lazy="selectin", order_by="FulfilmentLine.name", cascade="all, delete-orphan")


class FulfilmentLine(Base):
    __tablename__ = "fulfilment_lines"

    line_id: Mapped[uuid.UUID] = _uuid_pk()
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fulfilment_requests.request_id"))
    order_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    online_variant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(255))
    variant_name: Mapped[str | None] = mapped_column(String(120))
    qty: Mapped[int] = mapped_column(Integer)
    price_to_us: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    stock_taken: Mapped[int] = mapped_column(Integer, default=0)
    ticked_qty: Mapped[int] = mapped_column(Integer, default=0)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    returned_qty: Mapped[int] = mapped_column(Integer, default=0)
    expiry_date: Mapped[date | None] = mapped_column(Date)  # typed at handover (optional)
    out_qty: Mapped[int] = mapped_column(Integer, default=0)  # dispatched to the order
    stock_per_unit: Mapped[Decimal] = mapped_column(Numeric(10, 3), default=Decimal("1"))
    out_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    back_qty: Mapped[int] = mapped_column(Integer, default=0)  # of those, taken back
    back_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))


class PartnerReturn(Base):
    """Goods sent back after the handover: they go back to the partner (owner 2026-11-28)."""

    __tablename__ = "partner_returns"

    return_id: Mapped[uuid.UUID] = _uuid_pk()
    return_no: Mapped[str] = mapped_column(String(20))
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fulfilment_requests.request_id"))
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    reason: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    in_books: Mapped[bool] = mapped_column(Boolean)
    event_ref: Mapped[str] = mapped_column(String(120))
    credit_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    created_at: Mapped[datetime] = _created()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id"))

    lines: Mapped[list["PartnerReturnLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan")


class PartnerReturnLine(Base):
    __tablename__ = "partner_return_lines"

    line_id: Mapped[uuid.UUID] = _uuid_pk()
    return_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("partner_returns.return_id"))
    fr_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fulfilment_lines.line_id"))
    qty: Mapped[int] = mapped_column(Integer)
    value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))


class PartnerEventFailure(Base):
    __tablename__ = "partner_event_failures"

    failure_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    seq: Mapped[int | None] = mapped_column(BigInteger)
    event_type: Mapped[str | None] = mapped_column(String(40))
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    payload: Mapped[dict] = mapped_column(JSONB)
    error: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))


class PartnerStatementConfirm(Base):
    __tablename__ = "partner_statement_confirms"

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    confirmed_at: Mapped[datetime] = _created()
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("supplier_users.supplier_user_id"))


# ======================================================================= damaged goods (0031)
class DamagePhoto(Base):
    """A photo of damaged goods taken at receiving (on the draft line, then the receipt line)."""

    __tablename__ = "damage_photos"

    photo_id: Mapped[uuid.UUID] = _uuid_pk()
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_drafts.draft_id"))
    draft_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_draft_lines.draft_line_id", ondelete="CASCADE"))
    receipt_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_lines.receipt_line_id"))
    content_type: Mapped[str] = mapped_column(String(20))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    uploaded_at: Mapped[datetime] = _created()


class DamagedGoods(Base):
    """Damaged units of one receipt line, waiting for (or carrying) the owner's decision."""

    __tablename__ = "damaged_goods"

    receipt_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("receipt_lines.receipt_line_id"), primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.branch_id"))
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.supplier_id"))
    units: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str | None] = mapped_column(String(10))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(500))
    adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_adjustments.adjustment_id"))
    replacement_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_batches.batch_id"))
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"))
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    send_status: Mapped[str] = mapped_column(String(10), default="off")
    send_reason: Mapped[str | None] = mapped_column(String(300))
    send_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
