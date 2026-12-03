import os
import socket
from contextlib import asynccontextmanager
from drops_router import create_drops_router

import jwt
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field, field_validator

import security
import users_repo
from db import init_db

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin12345!")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # TEMPORARY admin seed (storage module will replace it with a proper seed script)
    users_repo.create_user(
        ADMIN_EMAIL, security.hash_password(ADMIN_PASSWORD), "admin"
    )
    yield


app = FastAPI(title="Ticket Drop", lifespan=lifespan)
bearer = HTTPBearer()


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode()) > 72:
            raise ValueError("password is too long")
        return value


def current_user(creds: HTTPAuthorizationCredentials = Depends(bearer)):
    try:
        payload = security.decode_token(creds.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = users_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def require_admin(user: dict = Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    return user


@app.get("/health")
def health():
    return {"status": "ok", "instance": socket.gethostname()}


@app.post("/auth/register", status_code=201)
def register(data: Credentials):
    user = users_repo.create_user(
        data.email.lower(), security.hash_password(data.password)
    )
    if user is None:
        raise HTTPException(status_code=409, detail="Email already registered")
    return user


@app.post("/auth/login")
def login(data: Credentials):
    user = users_repo.get_by_email(data.email.lower())
    if user is None or not security.verify_password(
        data.password, user["password_hash"]
    ):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = security.create_token(user["id"], user["role"])
    return {"access_token": token, "token_type": "bearer"}


@app.get("/me")
def me(user: dict = Depends(current_user)):
    return {"id": user["id"], "email": user["email"], "role": user["role"]}


@app.get("/admin/ping")
def admin_ping(user: dict = Depends(require_admin)):
    return {"status": "ok", "admin": user["email"]}
app.include_router(
    create_drops_router(
        current_user=current_user,
        require_admin=require_admin,
    )
)