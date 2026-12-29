"""针对 Windows 一次性演示库的无界面 Chrome 验收。"""

import os
import re
import sys

from playwright.sync_api import expect, sync_playwright


def main(port: int) -> None:
    """通过实际页面验证四人并行、独立控制、围栏和告警显示。"""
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
        page.on("dialog", lambda dialog: dialog.accept())
        page.get_by_text("演示控制", exact=True).click()
        scene = page.get_by_label("工作台场景")
        person = page.get_by_label("选择老人", exact=True)
        panel = page.get_by_label("运行与权限操作面板")
        expect(person.locator("option")).to_have_count(4)
        scenario = scene.get_by_label("选择场景")
        if scenario.input_value() != "0":
            scenario.select_option("0")
        expect(scenario).to_have_value("0")
        scene.get_by_text("全部运行").click()
        fleet = panel.locator("button.fleet")
        expect(fleet).to_have_count(4)
        expect(fleet.filter(has_text=re.compile(r"[1-9]\d*%"))).to_have_count(4)
        with page.expect_response(re.compile(r"/tracks\?trip_id=6&limit=12$")) as tail:
            page.get_by_text("返回单人").click()
        assert len(tail.value.json()["points"]["features"]) == 12
        with page.expect_response(re.compile(r"/simulation/control$")):
            scene.get_by_text("全部暂停").click()
        expect(scene.get_by_text("全部运行")).to_be_enabled()

        def deviation():
            person.select_option("3")
            expect(panel.get_by_text("上城区", exact=True)).to_be_visible()
            scenario = scene.get_by_label("选择场景")
            if scenario.input_value() != "1":
                scenario.select_option("1")
            jump = scene.get_by_label("跳转里程碑")
            option = jump.locator("option").filter(has_text="偏离终点")
            expect(option).to_have_count(1)
            jump.select_option(value=option.get_attribute("value"))
            expect(panel.get_by_text("确认平安", exact=True)).to_be_visible()

        deviation()
        page.get_by_label("展开习惯走廊与圆形围栏对比").click()
        card = page.get_by_label("习惯走廊与圆形围栏实时对比", exact=True)
        expect(card).to_contain_text("已出对照圆")
        expect(card).to_contain_text("已偏离走廊")
        page.get_by_label("重置回放至 08:00").click()
        expect(card).to_contain_text("暂无定位")
        expect(card).to_contain_text("暂无圆形围栏判断")
        person.select_option("2")
        expect(panel.get_by_text("拱墅区", exact=True)).to_be_visible()
        expect(scene.get_by_label("选择场景")).to_have_value("0")
        for width in [390, 768, 1024, 1440]:
            page.set_viewport_size({"width": width, "height": 900})
            expect(panel).to_be_visible()
            assert page.locator(".mast,.panel,.demo-bar").evaluate_all(
                "(els) => els.every(el => el.scrollWidth <= el.clientWidth + 1)"
            )
        if os.getenv("PATHGUARD_ROUTING") == "1":
            deviation()
            api = f"http://127.0.0.1:{port}/api"
            family = {"Authorization": "Bearer " + page.request.post(f"{api}/auth/login", data={"user_id":201}).json()["access_token"]}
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
        print("Chrome PASS: 四人并行、个人重置、出圆、空状态、拱墅区日常行程")
        browser.close()


if __name__ == "__main__":
    main(int(sys.argv[1]))
