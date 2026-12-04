"""湿基采掘登记与采掘塘核清。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend.policy import PolicyError


def list_pits(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM cut_pits ORDER BY pit_code")


def get_pit(conn, pit_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM cut_pits WHERE id=?", (pit_id,))


def create_pit(
    conn,
    *,
    pit_code: str,
    zone_name: str,
    wet_reserve_t: float,
    note: str,
    actor: str,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """INSERT INTO cut_pits(pit_code, zone_name, wet_reserve_t, cleared, cleared_at, operator, note, created_at)
           VALUES (?,?,?,0,'',?,?,?)""",
        (pit_code, zone_name, wet_reserve_t, actor, note, now),
    )
    pid = cur.lastrowid
    store.write_journal(conn, actor, "pit.create", f"pit:{pid}", {"pit_code": pit_code})
    conn.commit()
    return get_pit(conn, pid)


def clear_pit(conn, pit_id: int, actor: str) -> dict:
    pit = get_pit(conn, pit_id)
    if not pit:
        raise LookupError("采掘塘不存在")
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE cut_pits SET cleared=1, cleared_at=?, operator=? WHERE id=?",
        (now, actor, pit_id),
    )
    store.write_journal(conn, actor, "pit.clear", f"pit:{pit_id}", {})
    conn.commit()
    return get_pit(conn, pit_id)


def list_ledgers(conn, pit_id: int | None = None) -> list[dict]:
    if pit_id is None:
        return store.fetchall(
            conn,
            """
            SELECT l.*, p.pit_code, p.zone_name, p.cleared
            FROM cut_ledgers l
            JOIN cut_pits p ON p.id=l.pit_id
            ORDER BY l.id DESC
            """,
        )
    return store.fetchall(
        conn,
        """
        SELECT l.*, p.pit_code, p.zone_name, p.cleared
        FROM cut_ledgers l
        JOIN cut_pits p ON p.id=l.pit_id
        WHERE l.pit_id=?
        ORDER BY l.id DESC
        """,
        (pit_id,),
    )


def get_ledger(conn, ledger_id: int) -> dict | None:
    return store.fetchone(
        conn,
        """
        SELECT l.*, p.pit_code, p.zone_name, p.cleared
        FROM cut_ledgers l
        JOIN cut_pits p ON p.id=l.pit_id
        WHERE l.id=?
        """,
        (ledger_id,),
    )


def register_cut(
    conn,
    *,
    ledger_code: str,
    pit_id: int,
    wet_tons: float,
    fibre_grade: str,
    actor: str,
) -> dict:
    pit = get_pit(conn, pit_id)
    if not pit:
        raise LookupError("采掘塘不存在")
    if float(wet_tons) <= 0:
        raise PolicyError("湿吨须为正")
    if float(wet_tons) > float(pit["wet_reserve_t"]) + 1e-6:
        raise PolicyError("湿吨超过塘内储量预报")
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """INSERT INTO cut_ledgers(ledger_code, pit_id, wet_tons, fibre_grade, status, operator, created_at)
           VALUES (?,?,?,?, '在塘', ?, ?)""",
        (ledger_code, pit_id, wet_tons, fibre_grade, actor, now),
    )
    lid = cur.lastrowid
    conn.execute(
        "UPDATE cut_pits SET wet_reserve_t = wet_reserve_t - ? WHERE id=?",
        (wet_tons, pit_id),
    )
    store.write_journal(
        conn,
        actor,
        "cut.register",
        f"ledger:{lid}",
        {"wet_tons": wet_tons, "pit_id": pit_id},
    )
    conn.commit()
    return get_ledger(conn, lid)


def cut_board(conn) -> dict:
    pits = list_pits(conn)
    ledgers = list_ledgers(conn)[:12]
    cleared = sum(1 for p in pits if p.get("cleared"))
    wet_sum = sum(float(l["wet_tons"]) for l in store.fetchall(conn, "SELECT wet_tons FROM cut_ledgers"))
    return {
        "pit_count": len(pits),
        "cleared_count": cleared,
        "wet_tons_total": round(wet_sum, 2),
        "recent_ledgers": ledgers,
    }