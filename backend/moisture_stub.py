"""外置泥炭含水快测仪空桩。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend.policy import PolicyError


def ensure(conn) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO stub_moisture_meter(id, linked, last_pct, updated_at) VALUES (1,0,NULL,NULL)"
    )
    conn.commit()


def get_state(conn) -> dict:
    ensure(conn)
    row = store.fetchone(conn, "SELECT * FROM stub_moisture_meter WHERE id=1")
    return dict(row) if row else {"linked": 0, "last_pct": None}


def set_state(conn, *, linked: bool, last_pct: float | None, actor: str) -> dict:
    ensure(conn)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE stub_moisture_meter SET linked=?, last_pct=?, updated_at=? WHERE id=1",
        (1 if linked else 0, last_pct, now),
    )
    store.write_journal(
        conn,
        actor,
        "stub.moisture",
        "moisture_meter:1",
        {"linked": linked, "last_pct": last_pct},
    )
    conn.commit()
    return get_state(conn)


def require_reading(conn) -> float:
    st = get_state(conn)
    if not st.get("linked"):
        raise PolicyError("含水快测仪空桩未联机，禁止引用仪器含水")
    if st.get("last_pct") is None:
        raise PolicyError("含水仪尚无有效读数")
    return float(st["last_pct"])


def sample_from_stub(conn, *, allow_manual: bool, manual_pct: float | None) -> float:
    if allow_manual and manual_pct is not None:
        return float(manual_pct)
    return require_reading(conn)