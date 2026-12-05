"""pb_f01 · 失败测乙：压砖页不得把含水超标垛「刷成可开」。

页侧假可开红线：压砖页的可开状态必须来自晾晒含水服务给出的真实闸判定
（/api/racks 的 press_openable / gate_status / gate_reason），
超标架在下拉中禁用、带可见超标红标，提交前再有闸守卫。
只改颜色 / 只改样式不算修复。

浏览顺序契约：晾晒页 -> 压砖页 -> 总览页 -> 外置空桩页 -> 登录页。
本文件用 pytest + TestClient + 前端资产静态契约三重核验（仓库测试栈无浏览器）。
"""
from __future__ import annotations

import re
from pathlib import Path

from pb_f01_moist_batch import build_closed_rack  # 复用同一夹具构造

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "frontend" / "assets" / "app.js"
PRESS_HTML = ROOT / "frontend" / "press.html"
DRY_HTML = ROOT / "frontend" / "dry.html"
INDEX_HTML = ROOT / "frontend" / "index.html"
STUBS_HTML = ROOT / "frontend" / "stubs.html"
LOGIN_HTML = ROOT / "frontend" / "login.html"


def _render_block(src: str, fn_name: str, next_fn: str) -> str:
    m = re.search(
        rf"(?:async\s+)?function\s+{fn_name}\(\)(.*?)\n\s+(?:async\s+)?function\s+{next_fn}\(",
        src,
        re.S,
    )
    assert m, f"前端缺少渲染函数 {fn_name}"
    return m.group(1)


def test_pb_f01_pages_and_assets_served(client):
    for html in (PRESS_HTML, DRY_HTML, INDEX_HTML, STUBS_HTML, LOGIN_HTML):
        r = client.get("/" + html.name)
        assert r.status_code == 200, (html.name, r.status_code)
    press = client.get("/press.html")
    assert 'data-page="press"' in press.text
    js = client.get("/assets/app.js")
    assert js.status_code == 200 and "renderPress" in js.text
    api_js = client.get("/assets/api.js")
    assert api_js.status_code == 200 and "API" in api_js.text


def test_pb_f01_racks_payload_carries_server_moisture_gate(client, auth):
    """页侧判定的数据源：晾晒含水服务必须对每垛给出真实闸结论。"""
    over_id, _ = build_closed_rack(
        client, auth, rack_code="peatbriq-01", readings=[44.0, 46.0]
    )
    ok_id, _ = build_closed_rack(
        client,
        auth,
        rack_code="peatbriq-01-mirage-ok",
        readings=[30.0],
        pit_id=3,
        ledger_code="CL-PB01-MIROK",
    )

    racks = client.get("/api/racks", headers=auth).json()
    by_id = {r["id"]: r for r in racks}
    over, ok = by_id[over_id], by_id[ok_id]

    assert float(over["avg_moisture"]) > float(over["target_moisture"])
    assert over["press_openable"] is False, "超标垛被服务端标成可开（假可开）"
    assert over["moisture_ok"] is False
    assert "超标" in str(over["gate_status"])
    assert over.get("gate_reason"), "超标垛必须带可读闸理由"

    assert ok["press_openable"] is True
    assert ok["moisture_ok"] is True
    assert "达标" in str(ok["gate_status"])


def test_pb_f01_press_asset_disables_overstandard_option_and_guards_submit():
    """压砖页资产契约：消费闸字段 -> 禁用超标选项 + 红标 + 提交守卫。"""
    src = APP_JS.read_text(encoding="utf-8")
    block = _render_block(src, "renderPress", "renderCalorific")

    # 必须消费服务端闸字段（而不是按 closed 一刀切）
    assert "press_openable" in block, "压砖页未使用服务端 press_openable 闸判定"
    # 超标架选项必须真正禁用（DOM disabled），并带可见「超标」标记
    assert "disabled" in block, "超标晾晒架未在下拉中禁用"
    assert "超标" in block, "压砖页未对超标垛给出可见红标"
    assert "gate_reason" in block, "压砖页未展示闸理由"
    # 提交处理必须有闸守卫：即使绕过下拉也不得把超标架 POST 出去
    assert "press_openable !== true" in block or "press_openable != true" in block, (
        "开机次提交缺少含水闸守卫"
    )


def test_pb_f01_dry_asset_shows_moisture_gate_verdict():
    """起手晾晒页：收杆垛的含水回执必须显示达标/超标闸态。"""
    src = APP_JS.read_text(encoding="utf-8")
    block = _render_block(src, "renderDry", "renderPress")
    assert "gate_status" in block or "moisture_ok" in block or "press_openable" in block
    assert "达标" in block and "超标" in block


def test_pb_f01_overview_asset_wires_reconcile_card():
    """总览页必须接独立对账服务，展示真齐/违例，而不是自报齐。"""
    src = APP_JS.read_text(encoding="utf-8")
    home = _render_block(src, "renderHome", "renderCut")
    assert "/api/reconcile/moist-press" in home, "总览页未接含水-机次对账服务"


def test_pb_f01_stubs_page_asset_renders_mutex_traces():
    """外置空桩页承载锁争用痕迹：lost/won 必须可见（争用见红的页面出口）。"""
    src = APP_JS.read_text(encoding="utf-8")
    block = _render_block(src, "renderStubs", "bindNav")
    assert "/api/mutex" in block
    assert "mutex.traces" in block or "traces" in block


def test_pb_f01_login_flow_still_uses_existing_seats(client):
    """席位登录沿用现网：briquer 口令登录与 /api/me 不变。"""
    r = client.post("/api/login", json={"login_name": "briquer", "password": "peat-demo"})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["login_name"] == "briquer"
    bad = client.post("/api/login", json={"login_name": "briquer", "password": "wrong"})
    assert bad.status_code == 401
