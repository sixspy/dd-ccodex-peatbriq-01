"""热值检定采样与正式出证。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import calorimeter_stub
from backend import press_batch_flow
from backend.mutex import acquire, release, require_holder
from backend.policy import PolicyError, assert_shift_batched, grade_from_mj


def list_samples(conn, shift_id: int) -> list[dict]:
    return store.fetchall(
        conn,
        "SELECT * FROM calorific_samples WHERE shift_id=? ORDER BY seq",
        (shift_id,),
    )


def list_certs(conn) -> list[dict]:
    return store.fetchall(
        conn,
        """
        SELECT c.*, s.shift_code, s.batched, s.batch_token
        FROM calorific_certs c
        JOIN press_shifts s ON s.id=c.shift_id
        ORDER BY c.id DESC
        """,
    )


def get_cert(conn, cert_id: int) -> dict | None:
    return store.fetchone(
        conn,
        """
        SELECT c.*, s.shift_code, s.batched, s.batch_token
        FROM calorific_certs c
        JOIN press_shifts s ON s.id=c.shift_id
        WHERE c.id=?
        """,
        (cert_id,),
    )


def capture_sample(
    conn,
    *,
    shift_id: int,
    mj_per_kg: float | None,
    moisture_pct: float,
    use_stub: bool,
    actor: str,
) -> dict:
    shift = press_batch_flow.get_shift(conn, shift_id)
    if not shift:
        raise LookupError("机次不存在")
    if use_stub:
        mj = calorimeter_stub.require_reading(conn)
        source = "热量计"
    else:
        if mj_per_kg is None:
            raise PolicyError("未联机时须手工录入热值")
        mj = float(mj_per_kg)
        source = "手工"
    rows = list_samples(conn, shift_id)
    seq = len(rows) + 1
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO calorific_samples(shift_id, seq, mj_per_kg, moisture_pct, source, captured_at)
           VALUES (?,?,?,?,?,?)""",
        (shift_id, seq, mj, moisture_pct, source, now),
    )
    store.write_journal(
        conn,
        actor,
        "cal.sample",
        f"shift:{shift_id}",
        {"seq": seq, "mj": mj},
    )
    conn.commit()
    return store.fetchone(
        conn,
        "SELECT * FROM calorific_samples WHERE shift_id=? AND seq=?",
        (shift_id, seq),
    )


def issue_cert(
    conn,
    *,
    cert_code: str,
    shift_id: int,
    as_shadow: bool,
    actor: str,
) -> dict:
    shift = press_batch_flow.get_shift(conn, shift_id)
    if not shift:
        raise LookupError("机次不存在")
    if not as_shadow:
        assert_shift_batched(shift)
    samples = list_samples(conn, shift_id)
    if not samples:
        raise PolicyError("尚无热值样，禁止出证")

    mj = sum(float(s["mj_per_kg"]) for s in samples) / len(samples)
    moist = sum(float(s["moisture_pct"]) for s in samples) / len(samples)
    grade = grade_from_mj(mj, moist)
    now = datetime.now(timezone.utc).isoformat()
    status = "影子" if as_shadow else "正式"
    lock_name = f"cert:{shift_id}"

    if not as_shadow:
        acquire(conn, lock_name, actor)
    try:
        if not as_shadow:
            require_holder(conn, lock_name, actor)
        cur = conn.execute(
            """INSERT INTO calorific_certs(
                 cert_code, shift_id, grade, mj_per_kg, moisture_pct,
                 is_shadow, status, operator, created_at
               ) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                cert_code,
                shift_id,
                grade,
                round(mj, 3),
                round(moist, 2),
                1 if as_shadow else 0,
                status,
                actor,
                now,
            ),
        )
        cid = cur.lastrowid
        store.write_journal(
            conn,
            actor,
            "cal.cert",
            f"cert:{cid}",
            {"grade": grade, "shadow": as_shadow},
        )
        conn.commit()
        return get_cert(conn, cid)
    finally:
        if not as_shadow:
            release(conn, lock_name, actor)


def calorific_board(conn) -> dict:
    certs = list_certs(conn)[:12]
    formal = sum(
        1
        for c in store.fetchall(conn, "SELECT is_shadow, status FROM calorific_certs")
        if not c.get("is_shadow") and c.get("status") == "正式"
    )
    return {"cert_recent": certs, "formal_count": formal}