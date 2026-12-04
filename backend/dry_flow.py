"""晾晒含水采集与架次收杆。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import moisture_stub
from backend.peat_rules import drying_target_for
from backend.policy import PolicyError, assert_pit_cleared


def list_racks(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM dry_racks ORDER BY rack_code")


def get_rack(conn, rack_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM dry_racks WHERE id=?", (rack_id,))


def open_rack(
    conn,
    *,
    rack_code: str,
    drying_mode: str,
    ledger_ids: list[int],
    note: str,
    actor: str,
) -> dict:
    if not ledger_ids:
        raise PolicyError("晾晒须挂接至少一条采掘单")
    now = datetime.now(timezone.utc).isoformat()
    target = drying_target_for(drying_mode)
    cur = conn.execute(
        """INSERT INTO dry_racks(rack_code, drying_mode, target_moisture, closed, closed_at, avg_moisture,
             operator, note, created_at)
           VALUES (?,?,?,0,'',NULL,?,?,?)""",
        (rack_code, drying_mode, target, actor, note, now),
    )
    rid = cur.lastrowid
    for lid in ledger_ids:
        led = store.fetchone(
            conn,
            """
            SELECT l.*, p.cleared FROM cut_ledgers l
            JOIN cut_pits p ON p.id=l.pit_id WHERE l.id=?
            """,
            (lid,),
        )
        if not led:
            raise LookupError(f"采掘单不存在: {lid}")
        assert_pit_cleared({"cleared": led["cleared"]})
        conn.execute(
            "INSERT INTO rack_ledger_links(rack_id, ledger_id, wet_tons) VALUES (?,?,?)",
            (rid, lid, led["wet_tons"]),
        )
        conn.execute("UPDATE cut_ledgers SET status='晾晒中' WHERE id=?", (lid,))
    store.write_journal(conn, actor, "rack.open", f"rack:{rid}", {"mode": drying_mode})
    conn.commit()
    return get_rack(conn, rid)


def rack_links(conn, rack_id: int) -> list[dict]:
    return store.fetchall(
        conn,
        """
        SELECT rl.*, l.ledger_code, l.wet_tons, l.fibre_grade
        FROM rack_ledger_links rl
        JOIN cut_ledgers l ON l.id=rl.ledger_id
        WHERE rl.rack_id=?
        """,
        (rack_id,),
    )


def list_readings(conn, rack_id: int) -> list[dict]:
    return store.fetchall(
        conn,
        "SELECT * FROM dry_readings WHERE rack_id=? ORDER BY seq",
        (rack_id,),
    )


def capture_moisture(
    conn,
    *,
    rack_id: int,
    moisture_pct: float | None,
    use_stub: bool,
    actor: str,
) -> dict:
    rack = get_rack(conn, rack_id)
    if not rack:
        raise LookupError("晾晒架不存在")
    if rack.get("closed"):
        raise PolicyError("架次已收杆，禁止追加含水")
    if use_stub:
        pct = moisture_stub.sample_from_stub(conn, allow_manual=False, manual_pct=None)
        source = "快测仪"
    else:
        if moisture_pct is None:
            raise PolicyError("未联机时须手工录入含水")
        pct = float(moisture_pct)
        source = "手工"
    rows = list_readings(conn, rack_id)
    seq = len(rows) + 1
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO dry_readings(rack_id, seq, moisture_pct, source, captured_at)
           VALUES (?,?,?,?,?)""",
        (rack_id, seq, pct, source, now),
    )
    store.write_journal(conn, actor, "dry.sample", f"rack:{rack_id}", {"seq": seq, "pct": pct})
    conn.commit()
    return store.fetchone(
        conn,
        "SELECT * FROM dry_readings WHERE rack_id=? AND seq=?",
        (rack_id, seq),
    )


def close_rack(conn, rack_id: int, actor: str) -> dict:
    rack = get_rack(conn, rack_id)
    if not rack:
        raise LookupError("晾晒架不存在")
    readings = list_readings(conn, rack_id)
    if not readings:
        raise PolicyError("尚无含水采集，禁止收杆")
    avg = sum(float(r["moisture_pct"]) for r in readings) / len(readings)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE dry_racks SET closed=1, closed_at=?, avg_moisture=?, operator=? WHERE id=?",
        (now, avg, actor, rack_id),
    )
    store.write_journal(conn, actor, "rack.close", f"rack:{rack_id}", {"avg_moisture": avg})
    conn.commit()
    return get_rack(conn, rack_id)


def dry_board(conn) -> dict:
    racks = list_racks(conn)
    open_r = [r for r in racks if not r.get("closed")]
    return {
        "rack_total": len(racks),
        "open_racks": len(open_r),
        "recent": racks[:10],
    }


def dry_tons_for_rack(conn, rack_id: int) -> float:
    rows = rack_links(conn, rack_id)
    return sum(float(r["wet_tons"]) for r in rows)