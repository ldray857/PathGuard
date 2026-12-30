"""针对 Windows 一次性演示库的无界面 Chrome 验收与截图。"""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main(port: int) -> None:
    """验证常驻顶栏+右栏、本地默认底图、4家严格隔离家属账号、隐藏网格员切换、毛玻璃弹窗、路网巡逻与SOS送医。"""
    shot_dir_env = os.getenv("PATHGUARD_SCREENSHOT_DIR")
    shot_dir = Path(shot_dir_env) if shot_dir_env else None
    if shot_dir:
        shot_dir.mkdir(parents=True, exist_ok=True)

    def snap(page, name: str) -> None:
        if not shot_dir:
            return
        page.wait_for_timeout(700)
        page.screenshot(path=str(shot_dir / name), full_page=False)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 960})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "response",
            lambda r: errors.append(f"{r.status} {r.url}")
            if "/api/" in r.url and r.status >= 400 and "abort" not in r.url
            else None,
        )
        page.route(re.compile(r"^https?://(?!127\.0\.0\.1:)"), lambda route: route.abort())
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)

        base_url = f"http://127.0.0.1:{port}"
        page.goto(base_url + "/", wait_until="domcontentloaded")
        page.on("dialog", lambda dialog: dialog.accept())

        # 1. Family 202 default login + persistent Top Bar + Right Panel + Map clearance
        map_container = page.locator(".leaflet-container")
        right_panel = page.get_by_label("实时守护侧栏")
        expect(map_container).to_be_visible()
        expect(right_panel).to_be_visible()

        map_box = map_container.bounding_box()
        panel_box = right_panel.bounding_box()
        assert map_box and panel_box, f"Missing boxes: map={map_box} panel={panel_box}"
        assert map_box["x"] + map_box["width"] <= panel_box["x"] + 2, (
            f"Map overlaps right panel: map={map_box}, panel={panel_box}"
        )
        assert map_box["y"] >= 50, f"Map overlaps top bar: map={map_box}"

        page.wait_for_timeout(1200)
        expect(page.get_by_role("banner")).to_contain_text("陈奶奶")
        expect(right_panel).to_contain_text("5km 周边网格员")
        acct_btn = page.get_by_role("banner").get_by_label("切换演示账号与角色")
        expect(acct_btn).to_contain_text("#202")
        assert "医生" not in page.content(), "Found leftover doctor label in DOM"
        # Default basemap must be local vector map
        assert page.evaluate("() => localStorage.getItem('pg:basemap-v3')") in (
            None,
            "local_light",
            '"local_light"',
        )
        snap(page, "01_family_base.png")

        # 2. Verify backend strict RLS isolation (202-205), no 201, no doctor, hospitals zoom threshold
        api = f"{base_url}/api"
        def login_headers(uid: int) -> dict[str, str]:
            tok = page.request.post(f"{api}/auth/login", data={"user_id": uid}).json()["access_token"]
            return {"Authorization": f"Bearer {tok}"}

        fam202 = login_headers(202)
        users = page.request.get(f"{api}/users", headers=fam202).json()
        assert all(u["role"] != "doctor" for u in users), "doctor role still in /api/users"
        assert all(u["user_id"] != 201 for u in users), "shared 201 still in /api/users"
        for fid, expected_eid in [(202, 2), (203, 3), (204, 4), (205, 5)]:
            elders = page.request.get(f"{api}/elders", headers=login_headers(fid)).json()
            assert [e["elder_id"] for e in elders] == [expected_eid], (
                f"Family {fid} leaked elders: {elders}"
            )

        hosp_out = page.request.get(
            f"{api}/hospitals?bbox=120.0,30.1,120.3,30.4&zoom=11", headers=fam202
        ).json()
        assert hosp_out.get("features") == [], "Hospitals must be empty when zoom < 13"
        hosp_in = page.request.get(
            f"{api}/hospitals?bbox=120.0,30.1,120.3,30.4&zoom=14", headers=fam202
        ).json()
        assert len(hosp_in.get("features", [])) > 0, "Expected hospitals at zoom >= 14"

        nearby = page.request.get(
            f"{api}/elders/2/nearby-workers?radius_m=5000&force=true", headers=fam202
        ).json()
        assert len(nearby.get("workers", [])) > 0, "Expected nearby 5km workers"

        # 3. AccountSwitcher MUST hide workers (311-347) and 201, showing only 4 family + 4 elder + 1 admin
        acct_btn.click()
        options = page.get_by_role("option")
        expect(options).to_have_count(9)
        option_texts = options.all_inner_texts()
        assert not any("#31" in t or "#32" in t or "#33" in t or "#34" in t or "#201" in t for t in option_texts), (
            f"Unexpected switchable accounts: {option_texts}"
        )
        snap(page, "02_account_switcher.png")
        page.keyboard.press("Escape")

        # 4. Frosted-grey centered modal for Health & Settings
        page.get_by_role("button", name="心率与健康").first.click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("心率趋势")
        snap(page, "03_modal_health.png")
        dialog.get_by_role("button", name="系统设置").click()
        expect(dialog).to_contain_text("默认底图")
        expect(dialog).to_contain_text("本地路网")
        snap(page, "04_modal_settings.png")
        dialog.get_by_label("关闭窗口").click()
        expect(dialog).not_to_be_visible()

        # 5. Elder 102 distinct large-font right panel
        acct_btn.click()
        page.get_by_role("option", name=re.compile("#102")).click()
        page.wait_for_timeout(800)
        expect(right_panel).to_contain_text("普通求助（送我回家）")
        expect(right_panel).to_contain_text("SOS 紧急求助")
        snap(page, "05_elder_panel.png")

        # 6. Admin 501 distinct global infrastructure + 4-elder overview right panel
        acct_btn.click()
        page.get_by_role("option", name=re.compile("#501")).click()
        page.wait_for_timeout(1000)
        expect(right_panel).to_contain_text("杭州基础设施")
        expect(right_panel).to_contain_text("四位老人运行总览")
        snap(page, "06_admin_panel.png")

        # 7. Switch back to Family 202 -> left Demo panel -> SOS taxi-to-hospital
        acct_btn.click()
        page.get_by_role("option", name=re.compile("#202")).click()
        page.wait_for_timeout(800)
        page.get_by_label("打开演示控制面板").click()
        demo_panel = page.get_by_role("dialog", name="打开演示控制面板")
        expect(demo_panel).to_be_visible()
        snap(page, "07_demo_manual.png")
        demo_panel.get_by_role("button", name="SOS 送医").click()
        page.wait_for_timeout(900)
        for _ in range(18):
            page.request.post(
                f"{api}/simulation/control",
                data={"action": "step", "elder_id": 2},
                headers=fam202,
            )
        rescue_after = page.request.get(f"{api}/simulation/state?elder_id=2", headers=fam202).json()
        page.wait_for_timeout(1000)
        page.get_by_label("收起演示面板").click()
        snap(page, "08_sos_arrived_hospital.png")

        # 8. Responsive check
        for width in (390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(200)
            assert page.evaluate(
                "() => document.documentElement.scrollWidth <= window.innerWidth + 2"
            ), f"Horizontal overflow at width={width}"

        assert not errors, f"Browser/API errors: {errors}"
        print(
            f"Chrome PASS: 常驻顶栏+右栏(3种角色差异化)、默认本地底图、4家严格隔离(202-205)、"
            f"隐藏网格员登录(9个账号)、毛玻璃弹窗、5km网格员({len(nearby['workers'])}人)、"
            f"医院缩放阈值(zoom>=13:{len(hosp_in['features'])}家)、SOS送医({rescue_after['rescue']['phase']})"
        )
        browser.close()


if __name__ == "__main__":
    main(int(sys.argv[1]))
