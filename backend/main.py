import socket
from pathlib import Path

import psycopg
import redis
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, EmailStr, Field, field_validator

import orders_api
import admin_api
import security
import users_repo
from deps import current_user, require_admin
from drops_router import create_drops_router


app = FastAPI(title="Ticket Drop")

app.include_router(orders_api.router)
app.include_router(admin_api.router)

app.include_router(
    create_drops_router(
        current_user=current_user,
        require_admin=require_admin
    )
)


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(
    request: Request,
    exc: psycopg.OperationalError
):
    return JSONResponse(
        status_code=503,
        content={"detail": "Database unavailable"}
    )


@app.exception_handler(redis.exceptions.RedisError)
def queue_unavailable(
    request: Request,
    exc: redis.exceptions.RedisError
):
    return JSONResponse(
        status_code=503,
        content={"detail": "Queue unavailable"}
    )


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode()) > 72:
            raise ValueError("password is too long")
        return value


@app.get("/", include_in_schema=False)
def demo_ui():
    # Static demo client (no build step): open http://localhost:8080/
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "instance": socket.gethostname()}


@app.post("/auth/register", status_code=201)
def register(data: Credentials):
    user = users_repo.create_user(
        data.email.lower(),
        security.hash_password(data.password)
    )

    if user is None:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    return user


@app.post("/auth/login")
def login(data: Credentials):
    user = users_repo.get_by_email(data.email.lower())

    if user is None or not security.verify_password(
        data.password,
        user["password_hash"]
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    token = security.create_token(user["id"], user["role"])

    return {"access_token": token, "token_type": "bearer"}


@app.get("/me")
def me(user: dict = Depends(current_user)):
    return {
        "id": user["id"],
        "email": user["email"],
        "role": user["role"]
    }


@app.get("/admin/ping")
def admin_ping(user: dict = Depends(require_admin)):
    return {"status": "ok", "admin": user["email"]}