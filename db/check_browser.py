"""针对 Windows 一次性演示库的无界面 Chrome 验收与截图。"""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main(port: int) -> None:
    """验证纯白+浙大蓝主题、清爽顶栏+右栏功能入口、地图控件分组间距、左下角可拖动演示面板、4家严格隔离、路网巡逻与SOS送医。"""
    shot_dir_env = os.getenv("PATHGUARD_SCREENSHOT_DIR")
    shot_dir = Path(shot_dir_env) if shot_dir_env else None
    if shot_dir:
        shot_dir.mkdir(parents=True, exist_ok=True)

    def snap(page, name: str) -> None:
        if not shot_dir:
            return
        page.wait_for_timeout(700)
        page.screenshot(path=str(shot_dir / name), full_page=False)

    def assert_no_green_in_panels(page, label: str, selectors: list[str]) -> None:
        hits = page.evaluate(
            """(sels) => {
                const parseRgba = (s) => {
                    if (!s) return null;
                    const m = s.match(/rgba?\\(\\s*(\\d+(?:\\.\\d+)?)\\s*,\\s*(\\d+(?:\\.\\d+)?)\\s*,\\s*(\\d+(?:\\.\\d+)?)(?:\\s*,\\s*(\\d+(?:\\.\\d+)?))?\\s*\\)/i);
                    if (!m) return null;
                    return [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), m[4] === undefined ? 1 : parseFloat(m[4])];
                };
                const isGreen = (c) => {
                    if (!c) return false;
                    const [r, g, b, a] = c;
                    return a > 0.1 && g >= 60 && (g - r) >= 15 && (g - b) >= 15;
                };
                const results = [];
                const props = ['backgroundColor', 'color', 'borderTopColor', 'borderRightColor', 'borderBottomColor', 'borderLeftColor'];
                for (const sel of sels) {
                    const roots = document.querySelectorAll(sel);
                    for (const root of roots) {
                        const els = [root, ...root.querySelectorAll('*')];
                        for (const el of els) {
                            const rect = el.getBoundingClientRect();
                            if (rect.width === 0 && rect.height === 0) continue;
                            const cs = getComputedStyle(el);
                            if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) continue;
                            for (const prop of props) {
                                const val = cs[prop];
                                if (prop.startsWith('border') && parseFloat(cs[prop.replace('Color', 'Width')]) === 0) continue;
                                const rgba = parseRgba(val);
                                if (isGreen(rgba)) {
                                    results.push({
                                        sel,
                                        tag: el.tagName,
                                        cls: String(el.className || '').slice(0, 80),
                                        text: (el.textContent || '').trim().slice(0, 24),
                                        prop,
                                        val,
                                    });
                                }
                            }
                        }
                    }
                }
                return results.slice(0, 20);
            }""",
            selectors,
        )
        assert not hits, f"Found green-dominant panel style(s) in [{label}]: {hits}"

    panel_selectors = [
        "header",
        'aside[aria-label="实时守护工作台"]',
        '[data-testid="map-control-rail"]',
        '[data-testid="demo-trigger"]',
        '[data-testid="demo-panel"]',
        "[data-sonner-toast]",
    ]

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

        # 1. Family 202 default login + clean Top Bar + Right Panel + Map clearance
        map_container = page.locator(".leaflet-container")
        right_panel = page.get_by_label("实时守护工作台")
        header = page.get_by_role("banner")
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
        expect(header).to_contain_text("陈奶奶")
        expect(right_panel).to_contain_text("5km 周边网格员")
        acct_btn = header.get_by_label("切换演示账号与角色")
        expect(acct_btn).to_contain_text("#202")
        assert "医生" not in page.content(), "Found leftover doctor label in DOM"

        # 1a. Top bar must NOT contain moved secondary function buttons
        header_text = header.inner_text()
        removed_nav_labels = [
            "心率与健康",
            "行程与走廊",
            "常去地点",
            "围栏对比",
            "系统设置",
            "告警详情",
            "协助工单",
            "授权管理",
            "空间绘制",
            "设备绑定",
            "账号管理",
            "多人总览",
        ]
        for label in removed_nav_labels:
            assert label not in header_text, f"Top bar still contains moved button: {label}"

        # 1b. Right panel MUST contain Family function menu
        family_nav = right_panel.get_by_role("navigation", name="家属功能菜单")
        expect(family_nav).to_be_visible()
        expect(family_nav).to_contain_text("心率与健康")
        expect(family_nav).to_contain_text("系统设置")

        # 1c. Theme & typography token computed style check (Pure White + ZJU Blue #003F88 + unified rem font scale)
        theme_info = page.evaluate(
            """() => {
                const root = getComputedStyle(document.documentElement);
                const header = document.querySelector('header');
                const aside = document.querySelector('aside[aria-label="实时守护工作台"]');
                const brandBadge = header?.querySelector('span');
                const minFontViolations = [];
                for (const sel of ['header', 'aside[aria-label="实时守护工作台"]']) {
                    const container = document.querySelector(sel);
                    if (!container) continue;
                    for (const el of container.querySelectorAll('*')) {
                        const txt = Array.from(el.childNodes).filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim()).join('');
                        if (!txt) continue;
                        const rect = el.getBoundingClientRect();
                        if (rect.width === 0 || rect.height === 0) continue;
                        const fs = parseFloat(getComputedStyle(el).fontSize);
                        if (fs < 11.5) minFontViolations.push({ sel, txt: txt.slice(0, 20), fs });
                    }
                }
                return {
                    zjuBlueVar: root.getPropertyValue('--zju-blue').trim().toLowerCase(),
                    textXsVar: root.getPropertyValue('--pg-text-xs').trim(),
                    textSmVar: root.getPropertyValue('--pg-text-sm').trim(),
                    textBaseVar: root.getPropertyValue('--pg-text-base').trim(),
                    textLgVar: root.getPropertyValue('--pg-text-lg').trim(),
                    textXlVar: root.getPropertyValue('--pg-text-xl').trim(),
                    minFontViolations: minFontViolations.slice(0, 10),
                    headerBg: header ? getComputedStyle(header).backgroundColor : '',
                    asideBg: aside ? getComputedStyle(aside).backgroundColor : '',
                    brandBg: brandBadge ? getComputedStyle(brandBadge).backgroundColor : '',
                };
            }"""
        )
        assert theme_info["zjuBlueVar"] == "#003f88", f"Unexpected --zju-blue: {theme_info}"
        assert theme_info["textXsVar"] == "0.75rem" and theme_info["textSmVar"] == "0.8125rem", (
            f"Missing unified font tokens: {theme_info}"
        )
        assert not theme_info["minFontViolations"], f"Found sub-12px panel text: {theme_info['minFontViolations']}"
        assert theme_info["headerBg"] == "rgb(255, 255, 255)", f"Header not white: {theme_info}"
        assert theme_info["asideBg"] == "rgb(255, 255, 255)", f"Right panel not white: {theme_info}"
        assert theme_info["brandBg"] == "rgb(0, 63, 136)", f"Brand badge not ZJU blue: {theme_info}"

        # Ensure Leaflet tile pane fix & no dynamic :class wiping leaflet-container
        assert "leaflet-container" in (map_container.get_attribute("class") or "")
        assert_no_green_in_panels(page, "family_base", panel_selectors)
        snap(page, "01_family_base.png")

        rail = page.get_by_test_id("map-control-rail")
        expect(rail).to_be_visible()
        rail_btns = rail.evaluate(
            """el => Array.from(el.querySelectorAll('button')).map(b => ({
                label: b.getAttribute('aria-label'),
                testid: b.getAttribute('data-testid'),
                group: b.closest('[data-map-group]')?.getAttribute('data-map-group'),
                rect: b.getBoundingClientRect().toJSON(),
            }))"""
        )
        print("RAIL_BUTTONS:", rail_btns)

        view_group = rail.locator('[data-map-group="view"]')
        content_group = rail.locator('[data-map-group="content"]')
        zoom_group = rail.locator('[data-map-group="zoom"]')
        expect(view_group).to_be_visible()
        expect(content_group).to_be_visible()
        expect(zoom_group).to_be_visible()

        view_box = view_group.bounding_box()
        content_box = content_group.bounding_box()
        zoom_box = zoom_group.bounding_box()
        assert view_box and content_box and zoom_box
        assert len(rail_btns) >= 5, f"Expected at least 5 visible map controls, got {len(rail_btns)}: {rail_btns}"
        for btn in rail_btns:
            r = btn["rect"]
            assert r["width"] >= 38 and r["height"] >= 38, f"Control {btn['testid']} too small: {r}"

        by_group: dict[str, list[dict]] = {}
        for btn in rail_btns:
            by_group.setdefault(btn["group"], []).append(btn)
        for gname in ("view", "content"):
            items = sorted(by_group.get(gname, []), key=lambda b: b["rect"]["y"])
            for a, b in zip(items, items[1:]):
                gap = b["rect"]["y"] - (a["rect"]["y"] + a["rect"]["height"])
                assert gap >= 6, f"Group {gname} inner gap too tight ({gap}px): {a['testid']} -> {b['testid']}"
        zoom_items = sorted(by_group.get("zoom", []), key=lambda b: b["rect"]["y"])
        assert len(zoom_items) == 2, f"Expected 2 zoom buttons, got {zoom_items}"
        gap_zoom_inner = zoom_items[1]["rect"]["y"] - (zoom_items[0]["rect"]["y"] + zoom_items[0]["rect"]["height"])
        assert gap_zoom_inner >= -2, f"Zoom buttons overlap: {gap_zoom_inner}px"

        gap_view_content = content_box["y"] - (view_box["y"] + view_box["height"])
        gap_content_zoom = zoom_box["y"] - (content_box["y"] + content_box["height"])
        assert gap_view_content >= 12, f"Gap view->content too tight: {gap_view_content}px"
        assert gap_content_zoom >= 12, f"Gap content->zoom too tight: {gap_content_zoom}px"

        # Default basemap must be local vector map
        assert page.evaluate("() => localStorage.getItem('pg:basemap-v3')") in (
            None,
            "local_light",
            '"local_light"',
        )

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
        assert not any(
            "#31" in t or "#32" in t or "#33" in t or "#34" in t or "#201" in t for t in option_texts
        ), f"Unexpected switchable accounts: {option_texts}"
        assert_no_green_in_panels(page, "account_switcher", [*panel_selectors, '[role="listbox"]'])
        snap(page, "02_account_switcher.png")
        page.keyboard.press("Escape")

        # 4. Open Health & Settings modals from RightPanel function menu
        family_nav.get_by_role("button", name="心率与健康").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("心率趋势")
        assert_no_green_in_panels(page, "modal_health", ['[role="dialog"]'])
        snap(page, "03_modal_health.png")
        dialog.get_by_role("button", name="系统设置").click()
        expect(dialog).to_contain_text("默认底图")
        expect(dialog).to_contain_text("本地路网")
        assert_no_green_in_panels(page, "modal_settings", ['[role="dialog"]'])
        snap(page, "04_modal_settings.png")
        dialog.get_by_label("关闭窗口").click()
        expect(dialog).not_to_be_visible()

        # 5. Elder 102 distinct large-font right panel + function menu
        acct_btn.click()
        page.get_by_role("option", name=re.compile("#102")).click()
        page.wait_for_timeout(800)
        expect(right_panel).to_contain_text("普通求助（送我回家）")
        expect(right_panel).to_contain_text("SOS 紧急求助")
        elder_nav = right_panel.get_by_role("navigation", name="老人功能菜单")
        expect(elder_nav).to_be_visible()
        elder_nav.get_by_role("button", name="授权管理").click()
        expect(dialog).to_be_visible()
        dialog.get_by_label("关闭窗口").click()
        expect(dialog).not_to_be_visible()
        assert_no_green_in_panels(page, "elder_panel", panel_selectors)
        snap(page, "05_elder_panel.png")

        # 6. Admin 501 distinct global infrastructure + 4-elder overview right panel + function menu
        acct_btn.click()
        page.get_by_role("option", name=re.compile("#501")).click()
        page.wait_for_timeout(1000)
        expect(right_panel).to_contain_text("杭州基础设施")
        expect(right_panel).to_contain_text("四位老人运行总览")
        admin_nav = right_panel.get_by_role("navigation", name="管理员功能菜单")
        expect(admin_nav).to_be_visible()
        admin_nav.get_by_role("button", name="多人总览").click()
        expect(dialog).to_be_visible()
        dialog.get_by_label("关闭窗口").click()
        expect(dialog).not_to_be_visible()
        assert_no_green_in_panels(page, "admin_panel", panel_selectors)
        snap(page, "06_admin_panel.png")

        # 7. Switch back to Family 202 -> bottom-left Demo button & persistent draggable panel
        acct_btn.click()
        page.get_by_role("option", name=re.compile("#202")).click()
        page.wait_for_timeout(800)

        demo_trigger = page.get_by_test_id("demo-trigger")
        expect(demo_trigger).to_be_visible()
        expect(demo_trigger).to_have_attribute("aria-expanded", "false")
        trig_box = demo_trigger.bounding_box()
        map_box_now = map_container.bounding_box()
        assert trig_box and map_box_now
        assert trig_box["x"] - map_box_now["x"] <= 60, (
            f"Demo trigger not at left edge: trig={trig_box}, map={map_box_now}"
        )
        assert (map_box_now["y"] + map_box_now["height"]) - (trig_box["y"] + trig_box["height"]) <= 60, (
            f"Demo trigger not at bottom edge: trig={trig_box}, map={map_box_now}"
        )

        # Open demo panel
        demo_trigger.click()
        expect(demo_trigger).to_have_attribute("aria-expanded", "true")
        # Move pointer away from button hover state and wait for transition-colors to settle
        page.mouse.move(map_box_now["x"] + map_box_now["width"] * 0.5, map_box_now["y"] + map_box_now["height"] * 0.5)
        page.wait_for_timeout(350)
        demo_trigger_bg = demo_trigger.evaluate("el => getComputedStyle(el).backgroundColor")
        assert demo_trigger_bg == "rgb(0, 63, 136)", f"Expanded demo trigger not ZJU blue: {demo_trigger_bg}"

        demo_panel = page.get_by_test_id("demo-panel")
        expect(demo_panel).to_be_visible()
        panel_rect_before = demo_panel.bounding_box()
        assert panel_rect_before and panel_rect_before["width"] >= 380, (
            f"Demo panel width < 380px: {panel_rect_before}"
        )
        # Must NOT have a close X button inside demo panel
        assert demo_panel.locator('button[aria-label*="关闭"], button[aria-label*="收起"]').count() == 0, (
            "Demo panel should not have an internal close button"
        )
        assert_no_green_in_panels(page, "demo_open", panel_selectors)
        snap(page, "07_demo_open_default.png")

        # Click blank map area -> MUST remain open
        page.mouse.click(map_box_now["x"] + map_box_now["width"] * 0.65, map_box_now["y"] + map_box_now["height"] * 0.3)
        page.wait_for_timeout(300)
        expect(demo_panel).to_be_visible()

        # Press Escape -> MUST remain open
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        expect(demo_panel).to_be_visible()

        # Drag panel by header handle -> position MUST change and stay open
        drag_handle = page.get_by_test_id("demo-drag-handle")
        handle_box = drag_handle.bounding_box()
        assert handle_box
        start_x = handle_box["x"] + handle_box["width"] / 2
        start_y = handle_box["y"] + handle_box["height"] / 2
        page.mouse.move(start_x, start_y)
        page.mouse.down()
        page.mouse.move(start_x + 280, start_y - 120, steps=12)
        page.mouse.up()
        page.wait_for_timeout(300)
        expect(demo_panel).to_be_visible()
        panel_rect_after = demo_panel.bounding_box()
        assert panel_rect_after
        dx = abs(panel_rect_after["x"] - panel_rect_before["x"])
        dy = abs(panel_rect_after["y"] - panel_rect_before["y"])
        assert dx >= 40 or dy >= 40, (
            f"Demo panel did not move after drag: before={panel_rect_before}, after={panel_rect_after}"
        )
        snap(page, "08_demo_dragged.png")

        # Trigger SOS taxi-to-hospital while panel is open & verify road-network polyline
        page.get_by_test_id("demo-inject-sos").click()
        page.wait_for_timeout(900)
        taxi_route_pts = 0
        rescue_after = page.request.get(f"{api}/simulation/state?elder_id=2", headers=fam202).json()
        for _ in range(30):
            phase = rescue_after["rescue"]["phase"]
            if phase == "taxi_to_hospital" and taxi_route_pts == 0:
                coords = rescue_after["rescue"].get("route_coords") or []
                taxi_route_pts = len(coords)
                assert taxi_route_pts >= 6, f"Expected multi-vertex SOS road route, got {taxi_route_pts}"
            if phase == "arrived_hospital":
                break
            rescue_after = page.request.post(
                f"{api}/simulation/control",
                data={"action": "step", "elder_id": 2},
                headers=fam202,
            ).json()
        assert taxi_route_pts >= 6, f"Never observed road-network taxi route: {rescue_after['rescue']}"
        assert rescue_after["rescue"]["phase"] == "arrived_hospital", (
            f"SOS taxi did not arrive at hospital within 30 steps: {rescue_after['rescue']}"
        )
        page.wait_for_timeout(1000)

        # Only clicking bottom-left trigger button again collapses demo panel
        demo_trigger.click()
        expect(demo_trigger).to_have_attribute("aria-expanded", "false")
        expect(demo_panel).not_to_be_visible()

        # Verify locate control appears with proper 8px spacing above fit when latest_state exists
        locate_after = page.get_by_test_id("map-control-locate")
        if locate_after.count() > 0:
            lb = locate_after.bounding_box()
            fb = page.get_by_test_id("map-control-fit").bounding_box()
            assert lb and fb and (fb["y"] - (lb["y"] + lb["height"])) >= 6, (
                f"Locate->fit spacing too tight: locate={lb}, fit={fb}"
            )
        assert_no_green_in_panels(page, "sos_arrived_hospital", panel_selectors)
        snap(page, "09_sos_arrived_hospital.png")

        # 8. Responsive check
        for width in (390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(200)
            assert page.evaluate(
                "() => document.documentElement.scrollWidth <= window.innerWidth + 2"
            ), f"Horizontal overflow at width={width}"

        assert not errors, f"Browser/API errors: {errors}"
        print(
            f"Chrome PASS: 纯白+浙大蓝({theme_info['zjuBlueVar']}), 顶栏清爽+右栏全角色功能菜单, "
            f"地图控件分组间距(view->content:{gap_view_content:.0f}px, content->zoom:{gap_content_zoom:.0f}px), "
            f"左下角可拖动演示面板(宽{panel_rect_before['width']:.0f}px, 拖拽偏移dx={dx:.0f}px/dy={dy:.0f}px, 点空白/Esc均保持展开), "
            f"4家严格隔离(202-205), 隐藏网格员(9账号), 5km网格员({len(nearby['workers'])}人), "
            f"医院缩放阈值(zoom>=13:{len(hosp_in['features'])}家), SOS送医({rescue_after['rescue']['phase']})"
        )
        browser.close()


if __name__ == "__main__":
    main(int(sys.argv[1]))
