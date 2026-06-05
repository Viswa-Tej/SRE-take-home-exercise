import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime, String, Text, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    
    # optional — caller can pass this so we can deduplicate
    client_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    
    # pending -> running -> succeeded | failed
    status: Mapped[str] = mapped_column(String(20), default="pending")
    
    job_type: Mapped[str] = mapped_column(String(50))  # "url_fetch" or "text_stats"
    payload: Mapped[str] = mapped_column(Text)         # json string
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
