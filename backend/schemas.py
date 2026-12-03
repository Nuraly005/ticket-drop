
from pydantic import (
    BaseModel,
    Field,
    AwareDatetime,
    ConfigDict,
    model_validator,
)

from drop_service import DropStatus


class TicketTierCreate(BaseModel):
    """Ticket category creation model."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=100)

    price_cents: int = Field(
        ge=0,
        le=100_000_000,
    )

    total_qty: int = Field(
        gt=0,
        le=2147483647,
    )


class TicketTierResponse(TicketTierCreate):
    """Ticket category information."""

    id: int
    drop_id: int
    available_qty: int = Field(ge=0)


class DropCreate(BaseModel):
    """Request model for creating a ticket drop."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    max_per_user: int = Field(
        default=4,
        gt=0,
        le=2147483647,
    )

    tiers: list[TicketTierCreate] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def validate_drop(self):
        if self.starts_at >= self.ends_at:
            raise ValueError(
                "Start time must be before end time"
            )

        total_qty = sum(
            tier.total_qty for tier in self.tiers
        )

        if self.max_per_user > total_qty:
            raise ValueError(
                "User limit cannot exceed total ticket quantity"
            )

        names = [
            tier.name for tier in self.tiers
        ]

        if len(names) != len(set(names)):
            raise ValueError(
                "Ticket tier names must be unique"
            )

        return self


class DropResponse(DropCreate):
    """Response model for a ticket drop."""

    id: int
    status: DropStatus
    created_by: int
    created_at: AwareDatetime

    tiers: list[TicketTierResponse]


class QueueJoinResponse(BaseModel):
    """Response after joining a queue."""

    drop_id: int
    user_id: int
    position: int = Field(ge=1)
    message: str = "Successfully joined the queue"


class QueuePositionResponse(BaseModel):
    """Current queue position."""

    drop_id: int
    user_id: int
    position: int | None = Field(
        default=None,
        ge=1,
    )
    in_queue: bool
