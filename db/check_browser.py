"""针对 Windows 一次性演示库的无界面 Chrome 验收。"""

import os
import re
import sys

from playwright.sync_api import expect, sync_playwright


def main(port: int) -> None:
    """通过实际页面验证五人并行、独立控制、围栏和告警显示。"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda r: errors.append(r.url) if "/api/" in r.url and r.status >= 400 else None)
        page.route(re.compile(r"^https?://(?!127\.0\.0\.1:)"), lambda route: route.abort())
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
        scene = page.get_by_label("工作台场景")
        expect(scene).to_contain_text("李爷爷")
        scene.get_by_text("全部运行").click()
        expect(scene.get_by_role("button", name=re.compile("行走"))).to_have_count(5)
        with page.expect_response(re.compile(r"/tracks\?trip_id=6&limit=12$")) as tail:
            scene.get_by_text("返回单人").click()
        assert len(tail.value.json()["points"]["features"]) == 12
        scene.get_by_text("全部暂停").click()
        expect(scene.get_by_role("button", name=re.compile("暂停 .*%"))).to_have_count(5)
        scene.get_by_role("button", name=re.compile("李爷爷")).click()
        page.get_by_role("button", name=re.compile("偏离终点")).click()
        expect(scene.get_by_role("button", name=re.compile("李爷爷"))).to_contain_text("结束")
        page.get_by_label("展开习惯走廊与圆形围栏对比").click()
        card = page.get_by_label("习惯走廊与圆形围栏实时对比", exact=True)
        expect(card).to_contain_text("已出对照圆")
        expect(card).to_contain_text("已偏离走廊")
        page.get_by_label("重置回放至 08:00").click()
        expect(card).to_contain_text("暂无定位")
        expect(card).to_contain_text("暂无圆形围栏判断")
        expect(scene.get_by_role("button", name=re.compile("暂停 .*%"))).to_have_count(4)
        scene.get_by_role("button", name=re.compile("王奶奶")).click()
        page.get_by_role("button", name=re.compile("三级临水")).click()
        expect(scene.get_by_role("button", name=re.compile("王奶奶"))).to_contain_text("L3")
        page.get_by_label("展开习惯走廊与圆形围栏对比").click()
        expect(card).to_contain_text("在对照圆内")
        expect(card).to_contain_text("615")
        panel = page.get_by_label("运行与权限操作面板")
        expect(panel).to_have_count(1)
        page.set_viewport_size({"width": 900, "height": 900})
        expect(panel).to_be_visible()
        page.set_viewport_size({"width": 1600, "height": 1000})
        expect(panel).to_be_visible()
        if os.getenv("PATHGUARD_ROUTING") == "1":
            scene.get_by_role("button", name=re.compile("李爷爷")).click()
            expect(scene.get_by_label("选择场景")).to_be_visible()
            page.get_by_role("button", name=re.compile("偏离终点")).click()
            expect(scene.get_by_role("button", name=re.compile("李爷爷"))).to_contain_text("结束")
            api = f"http://127.0.0.1:{port}/api"
            family = {"X-User-Id": "201"}
            event = page.request.post(f"{api}/simulation/inject", data={"elder_id": 3, "type": "sos"}, headers=family)
            assert event.ok, event.text()
            tasks = page.request.get(f"{api}/tasks", headers=family).json()
            task = next(item for item in tasks if item["elder_id"] == 3)
            uid = task["candidate_ids"][0]
            page.get_by_label("切换演示账号与角色").click()
            page.get_by_role("option", name=re.compile(f"#{uid}")).click()
            page.get_by_text("立即接单", exact=True).click()
            route = page.get_by_text(re.compile("绿色道路参考段约"))
            expect(route).to_be_visible()
            assert page.request.post(f"{api}/alerts/{task['alert_id']}/confirm-safe", headers=family).ok
            expect(route).not_to_be_visible()
            print("Chrome PASS: 四区网格员接单后显示路网，结单后收回")
        assert not errors, errors
        print("Chrome PASS: 五人并行、个人重置、出圆、空状态、王奶奶 615 米与临水告警")
        browser.close()


if __name__ == "__main__":
    main(int(sys.argv[1]))
