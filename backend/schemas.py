
from datetime import datetime
from decimal import Decimal

from pydantic import (
    BaseModel,
    Field,
    AwareDatetime,
    ConfigDict,
    model_validator,
)

from drop_service import DropStatus


class DropCreate(BaseModel):
    """Request model for creating a ticket drop."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)

    event_at: AwareDatetime
    start_at: AwareDatetime
    end_at: AwareDatetime

    total_tickets: int = Field(gt=0)
    max_per_user: int = Field(gt=0)

    price: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
    )

    @model_validator(mode="after")
    def validate_drop(self):
        if self.start_at >= self.end_at:
            raise ValueError(
                "Start time must be before end time"
            )

        if self.end_at > self.event_at:
            raise ValueError(
                "Ticket sales must end before or at the event time"
            )

        if self.max_per_user > self.total_tickets:
            raise ValueError(
                "User ticket limit cannot exceed total tickets"
            )

        return self


class DropResponse(DropCreate):
    """Response model for ticket drop information."""

    id: int
    status: DropStatus
    created_at: AwareDatetime


class QueueJoinResponse(BaseModel):
    """Response returned after joining the queue."""

    drop_id: int
    user_id: int
    position: int = Field(ge=1)
    message: str = "Successfully joined the queue"


class QueuePositionResponse(BaseModel):
    """Current queue position of a user."""

    drop_id: int
    user_id: int
    position: int | None = Field(default=None, ge=1)
    in_queue: bool
