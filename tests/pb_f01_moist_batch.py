"""pb_f01 · 失败测甲：晾晒含水超标却增正式压砖机次。

切口编号 peatbriq-01，主链路「晾晒含水超标禁开机次压砖」。
落库写法选定【甲】：含水达标闸与机次主行在同一提交里共进共退，
闸未过则 press_shifts 主表不出现新行（不采用侧账匣翻正的写法乙）。

红测判据（当前代码应红）：
  * 超标垛仍能 POST /api/shifts 增正式机次 -> 红；
  * 闸与主行非原子 / 残留半事务 -> 红；
  * 对账服务把「超标已挂次」的历史账判成齐 -> 红（对账假齐）。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend import store

INCIDENT_RACK_CODE = "peatbriq-01"
BAD_SHIFT_CODE = "SH-PEATBRIQ01-BAD"
LEDGER_VIOLATION_SHIFT = "SH-PEATBRIQ01-LEDGER"


def build_closed_rack(
    client,
    auth,
    *,
    rack_code: str,
    readings: list[float],
    mode: str = "露天条架",
    pit_id: int = 2,
    wet_tons: float = 20.0,
    ledger_code: str | None = None,
) -> tuple[int, dict]:
    """经现网 API 夹具造出「已收杆且含水回执已定」的晾晒垛。"""
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": ledger_code or f"CL-{rack_code.replace('-', '')}",
            "pit_id": pit_id,
            "wet_tons": wet_tons,
            "fibre_grade": "藓丘",
        },
    )
    assert reg.status_code == 200, reg.text
    ledger_id = reg.json()["id"]

    rack = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": rack_code,
            "drying_mode": mode,
            "ledger_ids": [ledger_id],
            "note": "pb_f01 夜班交接簿夹具",
        },
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]

    for pct in readings:
        m = client.post(
            "/api/dry-readings",
            headers=auth,
            json={"rack_id": rack_id, "moisture_pct": pct},
        )
        assert m.status_code == 200, m.text

    closed = client.post(f"/api/racks/{rack_id}/close", headers=auth)
    assert closed.status_code == 200, closed.text
    return rack_id, closed.json()


def _db_path() -> Path:
    return Path(os.environ["PEATBRIQ_DB"])


def test_pb_f01_overstandard_rack_must_not_add_formal_shift(client, auth):
    """失败测甲核心：超标仍能增正式机次则红。"""
    rack_id, receipt = build_closed_rack(
        client, auth, rack_code=INCIDENT_RACK_CODE, readings=[44.0, 46.0]
    )
    # 夹具自证：均值 45.0 > 露天目标 38.0，确为超标垛
    assert float(receipt["avg_moisture"]) == pytest.approx(45.0)
    assert float(receipt["target_moisture"]) == 38.0

    assert client.get("/api/shifts", headers=auth).json() == []

    r = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": BAD_SHIFT_CODE,
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 300,
            "note": "含水超标仍挂新机次",
        },
    )

    # 必须见红：400 策略闸拒绝，且明细点明含水超标
    assert r.status_code == 400, f"超标垛竟被允许开机次: {r.status_code} {r.text}"
    detail = r.json().get("detail", "")
    assert "含水" in detail and "超标" in detail, f"拒绝理由未点明含水超标: {detail!r}"

    # 主链路读口同样不得出现该正式机次
    shifts = client.get("/api/shifts", headers=auth).json()
    assert all(s["shift_code"] != BAD_SHIFT_CODE for s in shifts)
    assert shifts == []

    # 落库甲的硬证据：主表 / 挂接表无新行，机台未翻运行，无 shift.open 日志
    conn = store.open_db(_db_path())
    try:
        assert conn.execute("SELECT COUNT(*) FROM press_shifts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM shift_rack_links").fetchone()[0] == 0
        assert conn.execute("SELECT status FROM press_machines WHERE id=1").fetchone()[0] == "空闲"
        open_journal = store.fetchall(
            conn, "SELECT id FROM event_journal WHERE verb='shift.open'"
        )
        assert open_journal == []
        # 晾晒垛的含水回执原样保留，未被写口篡改
        rack = store.fetchone(conn, "SELECT closed, avg_moisture, target_moisture FROM dry_racks WHERE id=?", (rack_id,))
        assert rack["closed"] == 1
        assert float(rack["avg_moisture"]) == pytest.approx(45.0)
    finally:
        conn.close()


def test_pb_f01_compliant_rack_still_opens_shift_and_assigns_code(client, auth):
    """闸不得误伤达标垛：达标回执正常抬正式机次号。"""
    rack_id, receipt = build_closed_rack(
        client,
        auth,
        rack_code="peatbriq-01-ok",
        readings=[29.0, 31.0],  # 均值 30 <= 目标 38
        ledger_code="CL-PB01-OK",
    )
    assert float(receipt["avg_moisture"]) == pytest.approx(30.0)

    r = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": "SH-PB01-OK",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 400,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["shift_code"] == "SH-PB01-OK"
    assert body["id"] > 0
    assert body["status"] == "进行中"

    conn = store.open_db(_db_path())
    try:
        row = store.fetchone(conn, "SELECT shift_code, status FROM press_shifts WHERE shift_code=?", ("SH-PB01-OK",))
        assert row is not None and row["status"] == "进行中"
        assert conn.execute(
            "SELECT COUNT(*) FROM shift_rack_links WHERE rack_id=?", (rack_id,)
        ).fetchone()[0] == 1
    finally:
        conn.close()


def test_pb_f01_gate_and_main_row_share_one_commit_at_service_layer(client, auth):
    """甲写法服务层原子性：闸不过抛 PolicyError，主表无行且连接不留半事务。"""
    over_id, _ = build_closed_rack(
        client,
        auth,
        rack_code="peatbriq-01-atomic-bad",
        readings=[47.0],
        ledger_code="CL-PB01-ATOMBAD",
    )
    ok_id, _ = build_closed_rack(
        client,
        auth,
        rack_code="peatbriq-01-atomic-ok",
        readings=[26.0],  # 26 <= 38
        ledger_code="CL-PB01-ATOMOK",
        pit_id=3,
    )

    from backend.policy import PolicyError
    from backend.press_batch_flow import open_shift

    conn = store.open_db(_db_path())
    try:
        with pytest.raises(PolicyError):
            open_shift(
                conn,
                shift_code="SH-ATOMIC-BAD",
                machine_id=1,
                rack_ids=[over_id],
                brick_plan=1,
                note="",
                actor="briquer",
            )
        assert conn.execute(
            "SELECT COUNT(*) FROM press_shifts WHERE shift_code=?", ("SH-ATOMIC-BAD",)
        ).fetchone()[0] == 0

        # 失败后同一连接必须干净可用：达标垛的写入仍能一次提交成功
        good = open_shift(
            conn,
            shift_code="SH-ATOMIC-OK",
            machine_id=2,
            rack_ids=[ok_id],
            brick_plan=10,
            note="",
            actor="briquer",
        )
        assert good["shift_code"] == "SH-ATOMIC-OK"
        assert conn.execute(
            "SELECT COUNT(*) FROM press_shifts WHERE shift_code=?", ("SH-ATOMIC-OK",)
        ).fetchone()[0] == 1
    finally:
        conn.close()


def test_pb_f01_reconcile_must_flag_booked_overstandard_shift(client, auth):
    """对账假齐红线：交接簿里「超标垛已挂次」的历史账必须被对账服务判违例。

    这里直接在库里补一条绕过新闸的历史正式机次（模拟夜班交接簿既成事实），
    对账服务是独立于写口与页侧的第三处救场，不得两边都报齐。
    """
    rack_id, _ = build_closed_rack(
        client,
        auth,
        rack_code=INCIDENT_RACK_CODE,
        readings=[45.0],
        ledger_code="CL-PB01-BOOK",
    )

    conn = store.open_db(_db_path())
    try:
        now = "2026-12-05T02:00:00+00:00"
        cur = conn.execute(
            """INSERT INTO press_shifts(
                 shift_code, machine_id, batched, batch_token, batched_at,
                 brick_count, feed_tons, status, operator, note, created_at
               ) VALUES (?,?,0,'','',0,0,'进行中','night-a','含水超标仍挂次（交接簿）',?)""",
            (LEDGER_VIOLATION_SHIFT, 1, now),
        )
        sid = cur.lastrowid
        conn.execute(
            "INSERT INTO shift_rack_links(shift_id, rack_id, dry_tons) VALUES (?,?,?)",
            (sid, rack_id, 9.0),
        )
        conn.commit()

        from backend import dry_flow

        report = dry_flow.reconcile_moisture_press(conn)
        assert report["balanced"] is False, f"对账把超标挂次判齐: {report}"
        violation_codes = [v["shift_code"] for v in report["violations"]]
        assert LEDGER_VIOLATION_SHIFT in violation_codes
        assert any(v["rack_code"] == INCIDENT_RACK_CODE for v in report["violations"])
    finally:
        conn.close()

    r = client.get("/api/reconcile/moist-press", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["balanced"] is False
    assert any(v["shift_code"] == LEDGER_VIOLATION_SHIFT for v in body["violations"])
