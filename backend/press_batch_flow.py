"""压砖机次与结批戳记。"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from backend import store
from backend import dry_flow
from backend.mutex import acquire, release, require_holder
from backend.policy import PolicyError, assert_moisture_within_target, assert_rack_closed

# pb_f01「含水开机次锁」：同一把锁仲裁「含水达标闸 + 机次主行落库」临界区
MOIST_OPEN_LOCK_NAME = "moisture-open-shift"


def list_machines(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM press_machines ORDER BY machine_code")


def list_shifts(conn) -> list[dict]:
    return store.fetchall(
        conn,
        """
        SELECT s.*, m.machine_code, m.profile_name
        FROM press_shifts s
        JOIN press_machines m ON m.id=s.machine_id
        ORDER BY s.id DESC
        """,
    )


def get_shift(conn, shift_id: int) -> dict | None:
    return store.fetchone(
        conn,
        """
        SELECT s.*, m.machine_code, m.profile_name
        FROM press_shifts s
        JOIN press_machines m ON m.id=s.machine_id
        WHERE s.id=?
        """,
        (shift_id,),
    )


def shift_links(conn, shift_id: int) -> list[dict]:
    return store.fetchall(
        conn,
        """
        SELECT sl.*, r.rack_code, r.closed, r.avg_moisture
        FROM shift_rack_links sl
        JOIN dry_racks r ON r.id=sl.rack_id
        WHERE sl.shift_id=?
        """,
        (shift_id,),
    )


def open_shift(
    conn,
    *,
    shift_code: str,
    machine_id: int,
    rack_ids: list[int],
    brick_plan: int,
    note: str,
    actor: str,
) -> dict:
    machine = store.fetchone(conn, "SELECT * FROM press_machines WHERE id=?", (machine_id,))
    if not machine:
        raise LookupError("压砖机不存在")
    if not rack_ids:
        raise PolicyError("须挂接已收杆晾晒架次")
    now = datetime.now(timezone.utc).isoformat()

    # 第一步：只读校验 + 策略含水闸。闸不过在此抛 PolicyError，
    # 尚未取锁、尚未写任何主行（落库写法甲：闸与主行共进共退）。
    gated_racks: list[dict] = []
    feed = 0.0
    for rid in rack_ids:
        rack = dry_flow.get_rack(conn, rid)
        if not rack:
            raise LookupError(f"晾晒架不存在: {rid}")
        assert_rack_closed(rack)
        assert_moisture_within_target(rack)
        gate = dry_flow.moisture_gate(rack)
        wet_tons = dry_flow.dry_tons_for_rack(conn, rid)
        dry_tons = wet_tons * (1.0 - float(rack.get("avg_moisture") or 40.0) / 100.0)
        feed += dry_tons
        gated_racks.append(
            {"rack_id": rid, "dry_tons": round(dry_tons, 3), "gate": gate}
        )

    # 第二步：争用另开——「含水开机次锁」原子互斥。
    # 落败请求在 acquire 内即收到真实 409 与 lost 痕迹，不进入写事务。
    acquire(conn, MOIST_OPEN_LOCK_NAME, actor)
    try:
        # 第三步：锁内复核含水回执，随后机次主行 / 挂接 / 机台 / 日志
        # 在同一连接事务里一次提交；任何异常回滚，主表不得留新行。
        for item in gated_racks:
            fresh = dry_flow.get_rack(conn, item["rack_id"])
            assert_moisture_within_target(fresh)

        cur = conn.execute(
            """INSERT INTO press_shifts(
                 shift_code, machine_id, batched, batch_token, batched_at,
                 brick_count, feed_tons, status, operator, note, created_at
               ) VALUES (?,?,0,'','',?,?, '进行中',?,?,?)""",
            (shift_code, machine_id, brick_plan, round(feed, 3), actor, note, now),
        )
        sid = cur.lastrowid
        for item in gated_racks:
            conn.execute(
                "INSERT INTO shift_rack_links(shift_id, rack_id, dry_tons) VALUES (?,?,?)",
                (sid, item["rack_id"], item["dry_tons"]),
            )
        conn.execute(
            "UPDATE press_machines SET status='运行', updated_at=? WHERE id=?",
            (now, machine_id),
        )
        store.write_journal(
            conn,
            actor,
            "shift.open",
            f"shift:{sid}",
            {
                "feed_tons": round(feed, 3),
                "moisture_gate": [
                    {
                        "rack_id": item["rack_id"],
                        "gate_status": item["gate"]["gate_status"],
                        "moisture_pct": item["gate"]["moisture_pct"],
                        "target_pct": item["gate"]["target_pct"],
                    }
                    for item in gated_racks
                ],
            },
        )
        conn.commit()
        return get_shift(conn, sid)
    except Exception:
        conn.rollback()
        raise
    finally:
        release(conn, MOIST_OPEN_LOCK_NAME, actor)


def record_bricks(conn, shift_id: int, brick_count: int, actor: str) -> dict:
    shift = get_shift(conn, shift_id)
    if not shift:
        raise LookupError("机次不存在")
    if shift.get("batched"):
        raise PolicyError("已结批机次禁止改砖数")
    if brick_count < int(shift.get("brick_count") or 0):
        raise PolicyError("砖数只能累加")
    conn.execute(
        "UPDATE press_shifts SET brick_count=? WHERE id=?",
        (brick_count, shift_id),
    )
    store.write_journal(conn, actor, "shift.bricks", f"shift:{shift_id}", {"brick_count": brick_count})
    conn.commit()
    return get_shift(conn, shift_id)


def close_batch(conn, shift_id: int, actor: str) -> dict:
    shift = get_shift(conn, shift_id)
    if not shift:
        raise LookupError("机次不存在")
    if shift.get("batched"):
        raise PolicyError("机次已结批")
    if int(shift.get("brick_count") or 0) <= 0:
        raise PolicyError("尚无压砖计数，禁止结批")

    lock_name = f"shift:{shift_id}"
    acquire(conn, lock_name, actor)
    try:
        require_holder(conn, lock_name, actor)
        now = datetime.now(timezone.utc).isoformat()
        token = secrets.token_hex(8)
        conn.execute(
            """UPDATE press_shifts SET batched=1, batch_token=?, batched_at=?, status='已结批', operator=?
               WHERE id=?""",
            (token, now, actor, shift_id),
        )
        conn.execute(
            "UPDATE press_machines SET status='空闲', updated_at=? WHERE id=?",
            (now, shift["machine_id"]),
        )
        store.write_journal(conn, actor, "shift.batch", f"shift:{shift_id}", {"token": token})
        conn.commit()
        return get_shift(conn, shift_id)
    finally:
        release(conn, lock_name, actor)


def press_board(conn) -> dict:
    shifts = list_shifts(conn)[:15]
    batched = sum(1 for s in store.fetchall(conn, "SELECT batched FROM press_shifts") if s.get("batched"))
    return {
        "shift_count": len(shifts),
        "batched_count": batched,
        "recent": shifts,
    }