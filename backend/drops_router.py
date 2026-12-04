
from datetime import date

import psycopg
import redis

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
)

import drops_repo

from drop_service import (
    DropStatus,
    validate_queue_join,
)

from queue_service import QueueService
from redis_client import get_redis

from schemas import (
    DropCreate,
    DropResponse,
    QueueJoinResponse,
    QueuePositionResponse,
)


def get_queue_service() -> QueueService:
    return QueueService(get_redis())


def create_drops_router(
    current_user,
    require_admin,
) -> APIRouter:

    router = APIRouter(
        prefix="/drops",
        tags=["Drops and Queue"],
    )

    @router.post(
        "",
        response_model=DropResponse,
        status_code=201,
        summary="Create a ticket drop",
        responses={
            401: {"description": "Unauthorized"},
            403: {"description": "Admin access required"},
            503: {"description": "Database unavailable"},
        },
    )
    def create_drop(
        data: DropCreate,
        user: dict = Depends(require_admin),
    ):
        try:
            return drops_repo.create_drop(
                data,
                created_by=user["id"],
            )

        except psycopg.OperationalError as exc:
            raise HTTPException(
                status_code=503,
                detail="Database unavailable",
            ) from exc

    @router.get(
        "",
        response_model=list[DropResponse],
        summary="List ticket drops",
        responses={
            503: {"description": "Database unavailable"},
        },
    )
    def list_drops(
        city: str | None = Query(
            default=None,
            min_length=1,
            max_length=100,
        ),
        status: DropStatus | None = Query(
            default=None,
        ),
        drop_date: date | None = Query(
            default=None,
            alias="date",
        ),
    ):
        try:
            return drops_repo.list_drops(
                city=city,
                status=status,
                drop_date=drop_date,
            )

        except psycopg.OperationalError as exc:
            raise HTTPException(
                status_code=503,
                detail="Database unavailable",
            ) from exc

    @router.post(
        "/{drop_id}/queue/join",
        response_model=QueueJoinResponse,
        summary="Join the ticket queue",
        responses={
            401: {"description": "Unauthorized"},
            404: {"description": "Drop not found"},
            409: {"description": "Drop is not open"},
            503: {"description": "Service unavailable"},
        },
    )
    def join_queue(
        drop_id: int = Path(gt=0),
        user: dict = Depends(current_user),
        queue: QueueService = Depends(get_queue_service),
    ):
        try:
            drop = drops_repo.get_drop_by_id(drop_id)

            if drop is None:
                raise HTTPException(
                    status_code=404,
                    detail="Ticket drop not found",
                )

            try:
                validate_queue_join(
                    DropStatus(drop["status"])
                )

            except ValueError as exc:
                raise HTTPException(
                    status_code=409,
                    detail=str(exc),
                ) from exc

            position = queue.join_queue(
                drop_id,
                user["id"],
            )

            return QueueJoinResponse(
                drop_id=drop_id,
                user_id=user["id"],
                position=position,
            )

        except psycopg.OperationalError as exc:
            raise HTTPException(
                status_code=503,
                detail="Database unavailable",
            ) from exc

        except (
            redis.exceptions.ConnectionError,
            redis.exceptions.TimeoutError,
        ) as exc:
            raise HTTPException(
                status_code=503,
                detail="Queue service unavailable",
            ) from exc

    @router.get(
        "/{drop_id}/queue/position",
        response_model=QueuePositionResponse,
        summary="Get current queue position",
        responses={
            401: {"description": "Unauthorized"},
            404: {"description": "Drop not found"},
            503: {"description": "Service unavailable"},
        },
    )
    def get_queue_position(
        drop_id: int = Path(gt=0),
        user: dict = Depends(current_user),
        queue: QueueService = Depends(get_queue_service),
    ):
        try:
            drop = drops_repo.get_drop_by_id(drop_id)

            if drop is None:
                raise HTTPException(
                    status_code=404,
                    detail="Ticket drop not found",
                )

            position = queue.get_position(
                drop_id,
                user["id"],
            )

            return QueuePositionResponse(
                drop_id=drop_id,
                user_id=user["id"],
                position=position,
                in_queue=position is not None,
            )

        except psycopg.OperationalError as exc:
            raise HTTPException(
                status_code=503,
                detail="Database unavailable",
            ) from exc

        except (
            redis.exceptions.ConnectionError,
            redis.exceptions.TimeoutError,
        ) as exc:
            raise HTTPException(
                status_code=503,
                detail="Queue service unavailable",
            ) from exc

    return router
