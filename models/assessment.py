from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Mapped, mapped_column, relationship

from extensions import db

if TYPE_CHECKING:
    from models.attempt import Attempt


class Assessment(db.Model):
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(db.String(100), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(db.String(200), nullable=False)
    subject: Mapped[str] = mapped_column(db.String(100), nullable=False)
    description: Mapped[str] = mapped_column(db.Text, nullable=False, default="")
    content: Mapped[dict[str, Any]] = mapped_column(
        db.JSON, nullable=False, default=dict
    )

    attempts: Mapped[list[Attempt]] = relationship(back_populates="assessment")
