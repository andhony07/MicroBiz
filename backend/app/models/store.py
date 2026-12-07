"""Store profile and receiving bank/UPI account models."""

import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Store(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Merchant store profile."""

    __tablename__ = "stores"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    business_type: Mapped[str] = mapped_column(String(80), nullable=False, default="Grocery Store")
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    logo_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    demo_mode_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    receiving_accounts: Mapped[list["ReceivingAccount"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )


class ReceivingAccount(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Owner-configured receiving UPI/bank account (e.g., mother's bank account)."""

    __tablename__ = "receiving_accounts"

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_label: Mapped[str] = mapped_column(String(120), nullable=False)
    account_holder_name: Mapped[str] = mapped_column(String(150), nullable=False)
    upi_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    account_number_last4: Mapped[str] = mapped_column(String(4), nullable=False, default="")
    ifsc_code: Mapped[str] = mapped_column(String(15), nullable=False, default="")
    merchant_category_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    store: Mapped["Store"] = relationship(back_populates="receiving_accounts")
