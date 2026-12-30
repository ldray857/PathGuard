"""短期签名会话。演示快速登录仅在 Mock 或显式回放模式可用。"""

import hashlib
import hmac
import secrets
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import DemoUserOut
from app.seed_data import get_demo_users

router = APIRouter(prefix="/api/auth", tags=["auth"])
_KEY = secrets.token_bytes(32)
_TTL = 3600
_REVOKED: dict[str, int] = {}


def session_active(request: Request) -> bool:
    return request.state.expires > time.time() and request.state.session_id not in _REVOKED


_MOCK = {u.user_id: u for u in get_demo_users()}


class Login(BaseModel):
    user_id: int = Field(gt=0, lt=2**63)
    credential: SecretStr | None = None


def issue(uid: int) -> str:
    body = f"{uid}.{int(time.time()) + _TTL}.{secrets.token_hex(12)}"
    return body + "." + hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()


async def lookup(request: Request, uid: int) -> DemoUserOut:
    repo = request.app.state.container.repo
    user = await repo.lookup_user(uid) if isinstance(repo, PostgresPathGuardRepository) else _MOCK.get(uid)
    if not user:
        raise HTTPException(401, "账号或凭据无效")
    return user


@router.get("/mode")
async def mode(request: Request) -> dict[str, bool]:
    settings = request.app.state.container.settings
    return {"demo": settings.demo_replay or settings.data_mode == "mock"}


@router.post("/login", summary="登录（仅演示模式可按编号快速登录）")
async def login(data: Login, request: Request, response: Response) -> dict[str, str | int | bool]:
    settings = request.app.state.container.settings
    demo = settings.demo_replay or settings.data_mode == "mock"
    if not demo:
        expected = settings.user_credentials.get(data.user_id)
        if (
            not expected
            or not expected.get_secret_value()
            or not data.credential
            or not secrets.compare_digest(
                expected.get_secret_value().encode(), data.credential.get_secret_value().encode()
            )
        ):
            raise HTTPException(401, "账号或凭据无效")
    await lookup(request, data.user_id)
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": issue(data.user_id), "expires_in": _TTL, "demo": demo}


async def verified(request: Request, token: str) -> DemoUserOut:
    try:
        body, signature = token.rsplit(".", 1)
        expected = hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature.encode(), expected.encode()):
            raise ValueError
        uid, expires, nonce = body.split(".")
        if not (uid.isascii() and uid.isdigit() and expires.isascii() and expires.isdigit() and nonce):
            raise ValueError
        expires_int = int(expires)
        if expires_int <= time.time() or nonce in _REVOKED:
            raise ValueError
    except ValueError as exc:
        raise HTTPException(401, "请重新登录") from exc
    request.state.expires = expires_int
    request.state.session_id = nonce
    return await lookup(request, int(uid))


async def resolve_current_user(request: Request) -> DemoUserOut:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(401, "需要登录")
    return await verified(request, header[7:])


@router.post("/stream", summary="为浏览器事件流设置限定路径的会话")
async def stream_cookie(
    request: Request, response: Response, user: Annotated[DemoUserOut, Depends(resolve_current_user)]
) -> dict[str, bool]:
    remaining = max(1, int(request.state.expires - time.time()))
    response.set_cookie(
        f"pg_stream_{user.user_id}",
        request.headers["authorization"][7:],
        path="/api/stream",
        max_age=remaining,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"ok": True}


@router.post("/logout")
async def logout(
    request: Request, response: Response, user: Annotated[DemoUserOut, Depends(resolve_current_user)]
) -> dict[str, bool]:
    for key, ttl in list(_REVOKED.items()):
        if ttl <= time.time():
            del _REVOKED[key]
    _REVOKED[request.state.session_id] = request.state.expires
    response.delete_cookie(f"pg_stream_{user.user_id}", path="/api/stream")
    return {"ok": True}


async def resolve_stream_user(request: Request, user_id: int) -> DemoUserOut:
    user = await verified(request, request.cookies.get(f"pg_stream_{user_id}", ""))
    if user.user_id != user_id:
        raise HTTPException(401, "订阅账号不匹配")
    return user
