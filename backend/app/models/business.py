"""Business domain models: classification, parties, records, conversations."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, Time, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, utcnow


class DocumentClassification(Base):
    __tablename__ = "document_classifications"
    __table_args__ = (Index("ix_class_evidence_category", "evidence_id", "category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    reasons_json: Mapped[Optional[str]] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(32), default="rules")
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BusinessEntity(Base, TimestampMixin):
    __tablename__ = "business_entities"
    __table_args__ = (Index("ix_entity_name", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), default="party", index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64))
    address: Mapped[Optional[str]] = mapped_column(Text)
    business_identifier: Mapped[Optional[str]] = mapped_column(String(128))
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_code: Mapped[str] = mapped_column(String(32), unique=True)
    entity_id: Mapped[Optional[int]] = mapped_column(ForeignKey("business_entities.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    address: Mapped[Optional[str]] = mapped_column(Text)
    business_identifier: Mapped[Optional[str]] = mapped_column(String(128))
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Supplier(Base, TimestampMixin):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_code: Mapped[str] = mapped_column(String(32), unique=True)
    entity_id: Mapped[Optional[int]] = mapped_column(ForeignKey("business_entities.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    address: Mapped[Optional[str]] = mapped_column(Text)
    business_identifier: Mapped[Optional[str]] = mapped_column(String(128))
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Product(Base, TimestampMixin):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("brand", "model", "variant", "color", name="uq_product_identity"),
        Index("ix_product_model", "model"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(String(128))
    model: Mapped[Optional[str]] = mapped_column(String(128))
    variant: Mapped[Optional[str]] = mapped_column(String(128))
    color: Mapped[Optional[str]] = mapped_column(String(64))
    category: Mapped[Optional[str]] = mapped_column(String(64), default="smartphone")
    default_price_minor: Mapped[Optional[int]] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified")


class Sale(Base, TimestampMixin):
    __tablename__ = "sales"
    __table_args__ = (
        Index("ix_sales_date", "sale_date"),
        Index("ix_sales_invoice", "invoice_number"),
        Index("ix_sales_customer", "customer_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sale_code: Mapped[str] = mapped_column(String(32), unique=True)
    sale_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(128))
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    customer_name: Mapped[Optional[str]] = mapped_column(String(256))
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    product_text: Mapped[Optional[str]] = mapped_column(String(256))
    model: Mapped[Optional[str]] = mapped_column(String(128))
    variant: Mapped[Optional[str]] = mapped_column(String(128))
    quantity: Mapped[Optional[int]] = mapped_column(Integer)
    unit_price_minor: Mapped[Optional[int]] = mapped_column(Integer)
    discount_minor: Mapped[Optional[int]] = mapped_column(Integer)
    total_minor: Mapped[Optional[int]] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    payment_status: Mapped[str] = mapped_column(String(32), default="unknown")
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    extraction_method: Mapped[str] = mapped_column(String(32), default="rules")
    raw_json: Mapped[Optional[str]] = mapped_column(Text)
    original_values_json: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[Optional[str]] = mapped_column(String(64))


class Purchase(Base, TimestampMixin):
    __tablename__ = "purchases"
    __table_args__ = (
        Index("ix_purchases_date", "purchase_date"),
        Index("ix_purchases_invoice", "invoice_number"),
        Index("ix_purchases_supplier", "supplier_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_code: Mapped[str] = mapped_column(String(32), unique=True)
    purchase_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(128))
    supplier_id: Mapped[Optional[int]] = mapped_column(ForeignKey("suppliers.id", ondelete="SET NULL"))
    supplier_name: Mapped[Optional[str]] = mapped_column(String(256))
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    product_text: Mapped[Optional[str]] = mapped_column(String(256))
    model: Mapped[Optional[str]] = mapped_column(String(128))
    quantity: Mapped[Optional[int]] = mapped_column(Integer)
    unit_cost_minor: Mapped[Optional[int]] = mapped_column(Integer)
    total_minor: Mapped[Optional[int]] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    extraction_method: Mapped[str] = mapped_column(String(32), default="rules")
    raw_json: Mapped[Optional[str]] = mapped_column(Text)
    original_values_json: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[Optional[str]] = mapped_column(String(64))


class Transaction(Base, TimestampMixin):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_txn_date", "txn_date"),
        Index("ix_txn_reference", "reference_number"),
        Index("ix_txn_amount", "amount_minor"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    txn_code: Mapped[str] = mapped_column(String(32), unique=True)
    txn_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    txn_time: Mapped[Optional[str]] = mapped_column(String(16))
    sender: Mapped[Optional[str]] = mapped_column(String(256))
    receiver: Mapped[Optional[str]] = mapped_column(String(256))
    amount_minor: Mapped[Optional[int]] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    method: Mapped[Optional[str]] = mapped_column(String(64))
    reference_number: Mapped[Optional[str]] = mapped_column(String(128))
    account_description: Mapped[Optional[str]] = mapped_column(String(256))
    txn_status: Mapped[Optional[str]] = mapped_column(String(48))
    direction: Mapped[str] = mapped_column(String(16), default="unknown")
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    extraction_method: Mapped[str] = mapped_column(String(32), default="rules")
    raw_json: Mapped[Optional[str]] = mapped_column(Text)
    original_values_json: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[Optional[str]] = mapped_column(String(64))


class InventoryMovement(Base, TimestampMixin):
    __tablename__ = "inventory_movements"
    __table_args__ = (Index("ix_inv_date", "movement_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    movement_code: Mapped[str] = mapped_column(String(32), unique=True)
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    product_text: Mapped[Optional[str]] = mapped_column(String(256))
    brand: Mapped[Optional[str]] = mapped_column(String(128))
    model: Mapped[Optional[str]] = mapped_column(String(128))
    variant: Mapped[Optional[str]] = mapped_column(String(128))
    color: Mapped[Optional[str]] = mapped_column(String(64))
    quantity: Mapped[Optional[int]] = mapped_column(Integer)
    stock_location: Mapped[Optional[str]] = mapped_column(String(128))
    movement_type: Mapped[Optional[str]] = mapped_column(String(48))
    movement_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reference: Mapped[Optional[str]] = mapped_column(String(128))
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    raw_json: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class IMEIRecord(Base, TimestampMixin):
    __tablename__ = "imei_records"
    __table_args__ = (
        Index("ix_imei_imei1", "imei1"),
        Index("ix_imei_imei2", "imei2"),
        Index("ix_imei_serial", "serial_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    imei_code: Mapped[str] = mapped_column(String(32), unique=True)
    imei1: Mapped[Optional[str]] = mapped_column(Text)
    imei2: Mapped[Optional[str]] = mapped_column(Text)
    serial_number: Mapped[Optional[str]] = mapped_column(String(128))
    product_model: Mapped[Optional[str]] = mapped_column(String(128))
    invoice_reference: Mapped[Optional[str]] = mapped_column(String(128))
    stock_status: Mapped[Optional[str]] = mapped_column(String(48), default="unknown")
    transaction_reference: Mapped[Optional[str]] = mapped_column(String(128))
    checksum_valid: Mapped[Optional[bool]] = mapped_column(Boolean)
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    raw_json: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_code: Mapped[str] = mapped_column(String(32), unique=True)
    platform: Mapped[str] = mapped_column(String(48), default="unknown")
    participants_json: Mapped[Optional[str]] = mapped_column(Text)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    related_customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    related_supplier_id: Mapped[Optional[int]] = mapped_column(ForeignKey("suppliers.id", ondelete="SET NULL"))
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[Optional[str]] = mapped_column(Text)

    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="ConversationMessage.message_index"
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (Index("ix_msg_conversation", "conversation_id", "message_index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    message_index: Mapped[int] = mapped_column(Integer, default=0)
    message_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    sender: Mapped[Optional[str]] = mapped_column(String(128))
    content: Mapped[str] = mapped_column(Text, default="")
    related_record_type: Mapped[Optional[str]] = mapped_column(String(32))
    related_record_id: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
