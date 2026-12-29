"""测试公共夹具。"""

import asyncio
import sys

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.repositories.mock_repo import MockPathGuardRepository


@pytest.fixture
def anyio_backend() -> str | tuple[str, dict[str, object]]:
    """将 anyio 异步后端固定为 asyncio。"""
    if sys.platform == "win32":
        return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}
    return "asyncio"


@pytest.fixture
def mock_repo() -> MockPathGuardRepository:
    """提供独立的内存 Mock 仓储实例。"""
    return MockPathGuardRepository()


@pytest.fixture
def app():
    """创建隔离的 FastAPI 测试应用。"""
    return create_app()


@pytest.fixture
async def async_client(app):
    """创建异步 HTTP 测试客户端。"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
