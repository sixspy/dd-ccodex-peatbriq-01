"""外置氧弹热量计空桩：未联机不得用缓存热值顶替正式出证。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend.policy import PolicyError


def ensure(conn) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO stub_calorimeter(id, linked, last_mj_kg, updated_at) VALUES (1,0,NULL,NULL)"
    )
    conn.commit()


def get_state(conn) -> dict:
    ensure(conn)
    row = store.fetchone(conn, "SELECT * FROM stub_calorimeter WHERE id=1")
    return dict(row) if row else {"linked": 0, "last_mj_kg": None}


def set_state(conn, *, linked: bool, last_mj_kg: float | None, actor: str) -> dict:
    ensure(conn)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE stub_calorimeter SET linked=?, last_mj_kg=?, updated_at=? WHERE id=1",
        (1 if linked else 0, last_mj_kg, now),
    )
    store.write_journal(
        conn,
        actor,
        "stub.calorimeter",
        "calorimeter:1",
        {"linked": linked, "last_mj_kg": last_mj_kg},
    )
    conn.commit()
    return get_state(conn)


def require_reading(conn) -> float:
    st = get_state(conn)
    if not st.get("linked"):
        raise PolicyError("氧弹热量计空桩未联机，禁止引用仪器读数")
    if st.get("last_mj_kg") is None:
        raise PolicyError("热量计尚无有效读数")
    return float(st["last_mj_kg"])