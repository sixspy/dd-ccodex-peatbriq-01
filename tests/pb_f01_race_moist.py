"""pb_f01 · 争用测：「含水开机次锁」双请求同锁双成则红。

三层核验，全部为真实锁仲裁（不接受样式顶替 / 假成功），且不依赖调度时序：
  1. 锁服务原语：两个独立连接 + 屏障同时 mutex.acquire 同一把
     moisture-open-shift（认领后不释放，模拟临界区持锁），
     必须恰好一个 won、一个 409(lost)，traces 留 won/lost 各一条。
  2. HTTP 锁探针：两线程屏障并发 POST /api/mutex/acquire 同一锁；
     认领成功的一方持锁不自动释放，第二请求无论并发还是稍后到达都必须 409。
  3. 写口接线（确定性）：经锁探针显式持锁时 POST /api/shifts 必须 409
     且主表无新行；释放锁后同一达标垛开机次必须 200 并落一条挂接。

当前代码红相：旧 mutex 检查-竞态 + UPSERT 导致双 won；open_shift 不持锁。
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend import store, mutex

LOCK_NAME = "moisture-open-shift"


@pytest.fixture()
def race_db(tmp_path):
    path = tmp_path / "race_moist.db"
    conn = store.bootstrap(path)
    conn.close()
    return path


def test_pb_f01_lock_dual_acquire_exactly_one_wins(race_db):
    ca = store.open_db(race_db)
    cb = store.open_db(race_db)
    ca.execute("PRAGMA busy_timeout=5000")
    cb.execute("PRAGMA busy_timeout=5000")

    outcomes: list[tuple] = []
    barrier = threading.Barrier(2)

    def worker(conn, actor: str) -> None:
        barrier.wait()
        try:
            info = mutex.acquire(conn, LOCK_NAME, actor)
            outcomes.append(("win", actor, int(info["generation"])))
        except HTTPException as e:
            outcomes.append(("http", actor, e.status_code, str(e.detail)))
        except Exception as e:  # 数据库锁等不得伪装成争用结论
            outcomes.append(("error", actor, type(e).__name__, str(e)))

    t1 = threading.Thread(target=worker, args=(ca, "seat-a"))
    t2 = threading.Thread(target=worker, args=(cb, "seat-b"))
    t1.start()
    t2.start()
    t1.join(15)
    t2.join(15)
    assert not t1.is_alive() and not t2.is_alive(), "争用线程超时"

    wins = [o for o in outcomes if o[0] == "win"]
    losers = [o for o in outcomes if o[0] == "http"]
    errors = [o for o in outcomes if o[0] == "error"]

    assert not errors, f"锁争用出现非预期异常（见红必须是 409，不是 500/数据库错）: {outcomes}"
    assert len(wins) == 1, f"同锁双成/多成即为红: {outcomes}"
    assert len(losers) == 1 and losers[0][2] == 409, f"落败方未收到 409 争用见红: {outcomes}"

    traces = store.fetchall(ca, "SELECT outcome FROM mutex_traces WHERE lock_name=?", (LOCK_NAME,))
    assert sorted(t["outcome"] for t in traces) == ["lost", "won"], traces
    holders = store.fetchall(ca, "SELECT holder FROM mutex_holders WHERE lock_name=?", (LOCK_NAME,))
    assert len(holders) == 1, holders

    ca.close()
    cb.close()


def _seed_compliant_rack(client, auth, code: str) -> int:
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={"ledger_code": f"CL-{code}", "pit_id": 2, "wet_tons": 15.0, "fibre_grade": "混合"},
    )
    assert reg.status_code == 200, reg.text
    rack = client.post(
        "/api/racks",
        headers=auth,
        json={"rack_code": code, "drying_mode": "露天条架", "ledger_ids": [reg.json()["id"]], "note": "争用夹具"},
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]
    m = client.post(
        "/api/dry-readings", headers=auth, json={"rack_id": rack_id, "moisture_pct": 30.0}
    )
    assert m.status_code == 200, m.text
    c = client.post(f"/api/racks/{rack_id}/close", headers=auth)
    assert c.status_code == 200, c.text
    return rack_id


def test_pb_f01_http_dual_acquire_same_lock_one_409(client, auth):
    """经真实 HTTP 锁探针复现「双请求同锁」：一个认领成功，一个 409 见红。"""
    results: list[tuple[int, int]] = []
    barrier = threading.Barrier(2)

    def fire(i: int) -> None:
        barrier.wait()
        r = client.post("/api/mutex/acquire", headers=auth, json={"lock_name": LOCK_NAME})
        results.append((i, r.status_code))

    threads = [threading.Thread(target=fire, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert len(results) == 2, results
    assert sorted(code for _, code in results) == [200, 409], f"双请求同锁双成: {results}"

    # 清理胜者持有的锁（同 briquer 席位），避免污染同库后续用例
    rel = client.post("/api/mutex/release", headers=auth, json={"lock_name": LOCK_NAME})
    assert rel.status_code == 200, rel.text

    db = store.open_db(Path(os.environ["PEATBRIQ_DB"]))
    try:
        traces = store.fetchall(db, "SELECT outcome FROM mutex_traces WHERE lock_name=?", (LOCK_NAME,))
        assert any(t["outcome"] == "won" for t in traces)
        assert any(t["outcome"] == "lost" for t in traces), traces
        holders = store.fetchall(db, "SELECT * FROM mutex_holders WHERE lock_name=?", (LOCK_NAME,))
        assert holders == []
    finally:
        db.close()


def test_pb_f01_open_shift_respects_held_moist_lock(client, auth):
    """写口接线（确定性）：锁被持有期间开机次必 409 且无主行；释放后正常抬号。"""
    rack_id = _seed_compliant_rack(client, auth, "peatbriq-01-race")

    hold = client.post("/api/mutex/acquire", headers=auth, json={"lock_name": LOCK_NAME})
    assert hold.status_code == 200, hold.text

    blocked = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": "SH-PB01-RACE-LOCKED",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 100,
        },
    )
    assert blocked.status_code == 409, f"持锁开机次未被争用拦截: {blocked.status_code} {blocked.text}"
    assert "锁" in blocked.json()["detail"]

    db = store.open_db(Path(os.environ["PEATBRIQ_DB"]))
    try:
        assert db.execute(
            "SELECT COUNT(*) FROM press_shifts WHERE shift_code=?", ("SH-PB01-RACE-LOCKED",)
        ).fetchone()[0] == 0
        assert db.execute(
            """
            SELECT COUNT(*) FROM press_shifts s
            JOIN shift_rack_links l ON l.shift_id = s.id
            WHERE l.rack_id = ?
            """,
            (rack_id,),
        ).fetchone()[0] == 0
        lost = store.fetchall(
            db, "SELECT outcome FROM mutex_traces WHERE lock_name=?", (LOCK_NAME,)
        )
        assert any(t["outcome"] == "lost" for t in lost), "持锁争抢未留 lost 痕迹"
    finally:
        db.close()

    released = client.post("/api/mutex/release", headers=auth, json={"lock_name": LOCK_NAME})
    assert released.status_code == 200, released.text

    opened = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": "SH-PB01-RACE-OPEN",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 100,
        },
    )
    assert opened.status_code == 200, opened.text
    assert opened.json()["shift_code"] == "SH-PB01-RACE-OPEN"

    db = store.open_db(Path(os.environ["PEATBRIQ_DB"]))
    try:
        linked = db.execute(
            """
            SELECT COUNT(*) FROM press_shifts s
            JOIN shift_rack_links l ON l.shift_id = s.id
            WHERE l.rack_id = ?
            """,
            (rack_id,),
        ).fetchone()[0]
        assert linked == 1, f"释放锁后应恰有 1 条正式机次挂接，实际 {linked}"
        holders = store.fetchall(db, "SELECT * FROM mutex_holders WHERE lock_name=?", (LOCK_NAME,))
        assert holders == [], "open_shift 结束后应释放开机次锁"
    finally:
        db.close()
