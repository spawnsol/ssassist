from datetime import date, datetime
from decimal import Decimal
from typing import Optional, List
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Integer,
    Numeric, String, Text, func, ARRAY, JSON
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector

Base = declarative_base()


class Task(Base):
    __tablename__ = "tasks"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    title = Column(Text, nullable=False)
    description = Column(Text)
    category = Column(String(50))
    priority = Column(Integer)  # 1-5
    status = Column(String(20), default="pending", nullable=False)
    due_date = Column(DateTime(timezone=True))
    project = Column(String(100))
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    completed_at = Column(DateTime(timezone=True))
    source = Column(String(20))
    raw_input = Column(Text)
    
    # Relationships
    reminders = relationship("Reminder", back_populates="task", cascade="all, delete-orphan")


class Reminder(Base):
    __tablename__ = "reminders"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    task_id = Column(PG_UUID(as_uuid=True), ForeignKey("tasks.id"), nullable=True)
    message = Column(Text, nullable=False)
    remind_at = Column(DateTime(timezone=True), nullable=False)
    recurrence = Column(String(50), default="none", nullable=False)
    recurrence_rule = Column(Text)
    status = Column(String(20), default="pending", nullable=False)
    sent_at = Column(DateTime(timezone=True))
    retry_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    
    # Relationships
    task = relationship("Task", back_populates="reminders")


class Note(Base):
    __tablename__ = "notes"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    content = Column(Text, nullable=False)
    tags = Column(ARRAY(Text))
    project = Column(String(100))
    source = Column(String(20))
    audio_s3_key = Column(Text)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)


class Contact(Base):
    __tablename__ = "contacts"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    name = Column(Text, nullable=False)
    relationship = Column(String(100))
    birthday = Column(Date)
    company = Column(String(100))
    notes = Column(Text)
    last_interaction = Column(Date)
    importance = Column(Integer)  # 1-5


class Finance(Base):
    __tablename__ = "finances"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    type = Column(String(20), nullable=False)  # income, expense, investment, etc.
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(3), nullable=False)
    eur_amount = Column(Numeric(12, 2), nullable=True)  # EUR equivalent for reporting
    description = Column(Text)
    category = Column(String(50))
    project = Column(String(100))
    counterparty = Column(Text)
    date = Column(Date, default=func.current_date(), nullable=False)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)


class MemoryProfile(Base):
    __tablename__ = "memory_profile"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False)
    key = Column(String(200), nullable=False)
    value = Column(Text, nullable=False)
    category = Column(String(50))
    confidence = Column(Numeric(3, 2), default=Decimal('1.00'), nullable=False)
    last_updated = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    source = Column(Text)
    
    __table_args__ = (
        {"schema": None},
    )


class MarketResearch(Base):
    __tablename__ = "market_research"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    topic = Column(Text, nullable=False)
    summary = Column(Text)
    sources = Column(JSON)
    tags = Column(ARRAY(Text))
    depth = Column(String(20), default="quick", nullable=False)
    requested_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True))


class ConversationLog(Base):
    __tablename__ = "conversation_log"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    role = Column(String(20), nullable=False)  # user, assistant, system
    content = Column(Text, nullable=False)
    message_type = Column(String(20))  # text, voice, photo, document
    timestamp = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    session_id = Column(PG_UUID(as_uuid=True))


class DailyBriefing(Base):
    __tablename__ = "daily_briefings"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(BigInteger, nullable=False, index=True)
    date = Column(Date, nullable=False)
    content = Column(Text, nullable=False)
    sent_at = Column(DateTime(timezone=True))
    acknowledged = Column(Boolean, default=False, nullable=False)


class DocumentIndex(Base):
    __tablename__ = "document_index"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    drive_file_id = Column(Text, unique=True, nullable=False)
    name = Column(Text, nullable=False)
    mime_type = Column(Text)
    folder_path = Column(Text)
    last_modified = Column(DateTime(timezone=True))
    last_indexed = Column(DateTime(timezone=True))
    chunk_count = Column(Integer)
    size_bytes = Column(BigInteger)
    status = Column(String(20), default="pending", nullable=False)
    error_message = Column(Text)
    
    # Relationships
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    document_id = Column(PG_UUID(as_uuid=True), ForeignKey("document_index.id"), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(Vector(1536))
    token_count = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    
    # Relationships
    document = relationship("DocumentIndex", back_populates="chunks")