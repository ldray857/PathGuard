"""数据仓储抽象协议定义。"""

from datetime import datetime
from typing import Any, Protocol

from app.schemas import (
    AccessScope,
    AlertHistoryOut,
    AlertOut,
    AssistTaskOut,
    CareAccessGrantCreate,
    CareAccessOut,
    ConcurrentAcceptDemoResponse,
    DemoUserOut,
    ElderOverviewOut,
    ElderSummaryOut,
    FamiliarPlaceCreate,
    FamiliarPlaceOut,
    HealthEventOut,
    MapLayersResponse,
    TracksResponse,
)


class PathGuardRepository(Protocol):
    """知归 PathGuard 仓储接口，由 Mock 与 PostGIS 两种实现共同遵循。"""

    async def list_users(self) -> list[DemoUserOut]:
        """列出全部演示账号。"""
        ...

    async def get_user_effective_permissions(self, user: DemoUserOut) -> list[str]:
        """计算指定用户的有效权限标签列表。"""
        ...

    async def list_elders(self, user: DemoUserOut) -> list[ElderSummaryOut]:
        """按当前用户角色过滤可访问的老人列表。"""
        ...

    async def get_elder_overview(self, user: DemoUserOut, elder_id: int) -> ElderOverviewOut:
        """获取老人总览信息（严格按角色与授权裁剪字段）。"""
        ...

    async def get_elder_tracks(
        self,
        user: DemoUserOut,
        elder_id: int,
        trip_id: int | None = None,
        limit: int = 500,
    ) -> TracksResponse:
        """获取老人轨迹点、连线与统计（未授权抛出 403）。"""
        ...

    async def get_map_layers(self, user: DemoUserOut) -> MapLayersResponse:
        """获取公共地图图层（危险区、步道、网格员位置）。"""
        ...

    async def create_familiar_place(
        self,
        user: DemoUserOut,
        elder_id: int,
        payload: FamiliarPlaceCreate,
    ) -> FamiliarPlaceOut:
        """新增常去地点。"""
        ...

    async def delete_familiar_place(self, user: DemoUserOut, place_id: int) -> None:
        """删除自建常去地点。"""
        ...

    async def update_elder_settings(
        self,
        user: DemoUserOut,
        elder_id: int,
        auto_assist_enabled: bool,
    ) -> ElderSummaryOut:
        """更新老人设置（仅老人本人）。"""
        ...

    async def list_care_access(self, user: DemoUserOut, elder_id: int) -> list[CareAccessOut]:
        """查看照护授权列表。"""
        ...

    async def grant_care_access(
        self,
        user: DemoUserOut,
        elder_id: int,
        payload: CareAccessGrantCreate,
    ) -> CareAccessOut:
        """授予照护权限（仅老人本人）。"""
        ...

    async def revoke_care_access(
        self,
        user: DemoUserOut,
        elder_id: int,
        target_user_id: int,
        scope: AccessScope,
    ) -> None:
        """撤销照护权限（仅老人本人）。"""
        ...

    async def list_alerts(self, user: DemoUserOut, elder_id: int | None = None) -> list[AlertOut]:
        """按权限查询告警列表。"""
        ...

    async def get_alert_history(self, user: DemoUserOut, alert_id: int) -> list[AlertHistoryOut]:
        """按权限查询告警时间线。"""
        ...

    async def confirm_safe(self, user: DemoUserOut, alert_id: int) -> AlertOut:
        """确认平安并同步关闭关联任务。"""
        ...

    async def list_health_events(self, user: DemoUserOut, elder_id: int) -> list[HealthEventOut]:
        """查询心率、跌倒、SOS 等健康事件（对医生不含坐标）。"""
        ...

    async def trigger_device_event(
        self,
        user: DemoUserOut | None,
        elder_id: int,
        event_type: str,
        recorded_at: datetime | None = None,
        note: str | None = None,
    ) -> AlertOut:
        """触发 SOS 或跌倒事件并升级为三级告警。"""
        ...

    async def list_tasks(self, user: DemoUserOut, *, alert_id: int | None = None) -> list[AssistTaskOut]:
        """查询任务列表（网格员仅见受邀/本人任务；接单前与结单后不含老人位置）。"""
        ...

    async def request_assist(self, user: DemoUserOut, alert_id: int) -> AssistTaskOut:
        """针对活动告警人工申请社区协助。"""
        ...

    async def accept_task(self, user: DemoUserOut, task_id: int) -> AssistTaskOut:
        """原子抢单，仅一名候选网格员成功。"""
        ...

    async def concurrent_accept_demo(self, task_id: int) -> ConcurrentAcceptDemoResponse:
        """模拟受邀网格员 并发抢单竞争。"""
        ...

    async def submit_task_feedback(self, user: DemoUserOut, task_id: int, result: str) -> AssistTaskOut:
        """接单人提交处置反馈。"""
        ...

    async def build_sse_tick_payload(self, user_id: int, sim_state: dict[str, Any]) -> dict[str, Any]:
        """按订阅者实时权限构建 SSE tick 事件载荷。"""
        ...

    async def build_sse_alert_payload(self, user_id: int, alert_id: int) -> dict[str, Any] | None:
        """按订阅者实时权限构建 SSE alert 事件载荷。"""
        ...

    async def build_sse_task_payload(self, user_id: int, task_id: int) -> dict[str, Any] | None:
        """按订阅者实时权限构建 SSE task 事件载荷。"""
        ...
