from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.assessment import Assessment
from extensions import db


class Attempt(db.Model):
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        db.ForeignKey("assessment.id"), nullable=False
    )
    responses: Mapped[dict[str, Any]] = mapped_column(
        db.JSON, nullable=False, default=dict
    )
    observations: Mapped[dict[str, Any]] = mapped_column(
        db.JSON, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    assessment: Mapped[Assessment] = relationship(back_populates="attempts")
