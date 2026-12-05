"""晾晒含水采集与架次收杆。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import moisture_stub
from backend.peat_rules import drying_target_for
from backend.policy import PolicyError, assert_pit_cleared


def list_racks(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM dry_racks ORDER BY rack_code")


def moisture_gate(rack: dict) -> dict:
    """pb_f01 晾晒含水闸的唯一真值投影。

    写口策略闸（policy.assert_moisture_within_target）、压砖页可开状态、
    总览对账都复用这里的口径，避免页侧/写口/对账各算一套造成假绿假齐。
    """
    target = rack.get("target_moisture")
    if target is None:
        target = drying_target_for(rack.get("drying_mode") or "")
    target_f = float(target)
    avg = rack.get("avg_moisture")
    closed = bool(rack.get("closed"))
    verdict: dict = {
        "target_pct": round(target_f, 2),
        "moisture_pct": round(float(avg), 2) if avg is not None else None,
        "moisture_margin": round(float(avg) - target_f, 2) if avg is not None else None,
    }
    if not closed:
        verdict.update(
            moisture_ok=False,
            press_openable=False,
            gate_status="未收杆",
            gate_reason="架次尚未收杆，含水曲线未锁定，禁止接入压砖机次",
        )
        return verdict
    if avg is None:
        verdict.update(
            moisture_ok=False,
            press_openable=False,
            gate_status="无回执",
            gate_reason="架次已收杆但缺少含水均值回执，禁止开机次压砖",
        )
        return verdict
    avg_f = float(avg)
    if avg_f > target_f + 1e-9:
        verdict.update(
            moisture_ok=False,
            press_openable=False,
            gate_status="超标",
            gate_reason=(
                f"含水均值 {avg_f:.1f}% 高于目标 {target_f:.1f}% "
                f"（超 {avg_f - target_f:.1f} 个百分点），禁开机次压砖"
            ),
        )
    else:
        verdict.update(
            moisture_ok=True,
            press_openable=True,
            gate_status="达标",
            gate_reason=f"含水均值 {avg_f:.1f}% 不高于目标 {target_f:.1f}%，允许开机次",
        )
    return verdict


def rack_with_gate(rack: dict | None) -> dict | None:
    """给架次行附加含水闸字段（不改变原始列）。"""
    if not rack:
        return rack
    out = dict(rack)
    out.update(moisture_gate(rack))
    return out


def reconcile_moisture_press(conn) -> dict:
    """pb_f01 对账服务：核对每条正式机次挂接的晾晒垛是否含水达标。

    独立于写口闸与页侧投影，专治「对账假齐」：
    行数相等不等于账实相符——只要存在正式机次挂在超标/无回执垛上，
    或存在无挂接的机次主行，balanced 即为 False 并列出违例明细。
    """
    links = store.fetchall(
        conn,
        """
        SELECT s.id AS shift_id, s.shift_code, s.status AS shift_status,
               r.id AS rack_id, r.rack_code, r.closed, r.avg_moisture,
               r.target_moisture, r.drying_mode
        FROM press_shifts s
        JOIN shift_rack_links l ON l.shift_id = s.id
        JOIN dry_racks r ON r.id = l.rack_id
        ORDER BY s.id
        """,
    )
    violations: list[dict] = []
    for row in links:
        gate = moisture_gate(row)
        if not gate["press_openable"]:
            violations.append(
                {
                    "shift_id": row["shift_id"],
                    "shift_code": row["shift_code"],
                    "shift_status": row["shift_status"],
                    "rack_id": row["rack_id"],
                    "rack_code": row["rack_code"],
                    "avg_moisture": gate["moisture_pct"],
                    "target_moisture": gate["target_pct"],
                    "gate_status": gate["gate_status"],
                    "reason": gate["gate_reason"],
                }
            )
    orphan_shifts = store.fetchall(
        conn,
        """
        SELECT s.id, s.shift_code FROM press_shifts s
        WHERE NOT EXISTS (SELECT 1 FROM shift_rack_links l WHERE l.shift_id = s.id)
        ORDER BY s.id
        """,
    )
    shift_total = store.fetchone(conn, "SELECT COUNT(*) AS c FROM press_shifts")["c"]
    return {
        "cut": "peatbriq-01",
        "check": "moisture_gate_to_press_shift",
        "checked_links": len(links),
        "shift_total": shift_total,
        "violation_count": len(violations),
        "violations": violations,
        "orphan_shift_count": len(orphan_shifts),
        "orphan_shifts": orphan_shifts,
        "balanced": not violations and not orphan_shifts,
    }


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
    return rack_with_gate(get_rack(conn, rid))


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
    return rack_with_gate(get_rack(conn, rack_id))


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