"""请求身份解析与角色辅助函数。"""

from fastapi import Header, HTTPException, Query, Request

from app.constants import DEFAULT_USER_ID
from app.schemas import DemoUserOut
from app.seed_data import get_demo_users

_DEMO_USER_MAP: dict[int, DemoUserOut] = {u.user_id: u for u in get_demo_users()}


def get_user_by_id(user_id: int, request: Request | None = None) -> DemoUserOut:
    """根据用户编号查找演示用户。

    Raises:
        HTTPException: 用户不存在时抛出 401。
    """
    accounts: dict[int, DemoUserOut] = getattr(request.app.state, "walk_accounts", _DEMO_USER_MAP) if request else _DEMO_USER_MAP
    user = accounts.get(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail=f"未知用户编号: {user_id}")
    return user


def resolve_current_user(
    request: Request,
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> DemoUserOut:
    """从请求头 X-User-Id 解析当前操作用户，缺省为 201（王女士）。"""
    if x_user_id is None or x_user_id.strip() == "":
        return get_user_by_id(DEFAULT_USER_ID)
    try:
        user_id = int(x_user_id.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="X-User-Id 必须为整数") from exc
    return get_user_by_id(user_id, request)


def resolve_stream_user(
    request: Request,
    user_id: int | None = Query(default=None, description="SSE 订阅用户编号"),
) -> DemoUserOut:
    """从 SSE 查询参数 user_id 解析订阅用户，缺省为 201。"""
    return get_user_by_id(DEFAULT_USER_ID if user_id is None else user_id, request)
