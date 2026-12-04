"""垛码入库与垛余吨账。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import calorific_flow
from backend.policy import PolicyError, assert_formal_cert


def list_stacks(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM stack_pallets ORDER BY stack_code")


def get_stack(conn, stack_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM stack_pallets WHERE id=?", (stack_id,))


def create_stack(
    conn,
    *,
    stack_code: str,
    yard_slot: str,
    cap_tons: float,
    actor: str,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """INSERT INTO stack_pallets(stack_code, yard_slot, cap_tons, remain_tons, status, updated_at)
           VALUES (?,?,?,0,'空垛',?)""",
        (stack_code, yard_slot, cap_tons, now),
    )
    sid = cur.lastrowid
    store.write_journal(conn, actor, "stack.create", f"stack:{sid}", {"stack_code": stack_code})
    conn.commit()
    return get_stack(conn, sid)


def list_intakes(conn, stack_id: int | None = None) -> list[dict]:
    if stack_id is None:
        return store.fetchall(
            conn,
            """
            SELECT i.*, st.stack_code, c.cert_code, c.grade
            FROM stack_intakes i
            JOIN stack_pallets st ON st.id=i.stack_id
            JOIN calorific_certs c ON c.id=i.cert_id
            ORDER BY i.id DESC
            """,
        )
    return store.fetchall(
        conn,
        """
        SELECT i.*, st.stack_code, c.cert_code, c.grade
        FROM stack_intakes i
        JOIN stack_pallets st ON st.id=i.stack_id
        JOIN calorific_certs c ON c.id=i.cert_id
        WHERE i.stack_id=?
        ORDER BY i.id DESC
        """,
        (stack_id,),
    )


def intake_to_stack(
    conn,
    *,
    intake_code: str,
    stack_id: int,
    cert_id: int,
    tons_in: float,
    as_shadow: bool,
    actor: str,
) -> dict:
    stack = get_stack(conn, stack_id)
    if not stack:
        raise LookupError("垛不存在")
    cert = calorific_flow.get_cert(conn, cert_id)
    if not cert:
        raise LookupError("热值证不存在")
    if float(tons_in) <= 0:
        raise PolicyError("入库吨须为正")
    if not as_shadow:
        assert_formal_cert(cert)
    if float(stack["remain_tons"]) + float(tons_in) > float(stack["cap_tons"]) + 1e-9:
        raise PolicyError("超过垛容量")

    now = datetime.now(timezone.utc).isoformat()
    status = "影子" if as_shadow else "正式"
    cur = conn.execute(
        """INSERT INTO stack_intakes(
             intake_code, stack_id, cert_id, tons_in, is_shadow, status, operator, created_at
           ) VALUES (?,?,?,?,?,?,?,?)""",
        (
            intake_code,
            stack_id,
            cert_id,
            tons_in,
            1 if as_shadow else 0,
            status,
            actor,
            now,
        ),
    )
    iid = cur.lastrowid
    if not as_shadow:
        new_rem = float(stack["remain_tons"]) + float(tons_in)
        st_label = "在储" if new_rem < float(stack["cap_tons"]) * 0.95 else "满垛"
        conn.execute(
            "UPDATE stack_pallets SET remain_tons=?, status=?, updated_at=? WHERE id=?",
            (new_rem, st_label, now, stack_id),
        )
    store.write_journal(
        conn,
        actor,
        "stack.intake",
        f"intake:{iid}",
        {"tons": tons_in, "shadow": as_shadow},
    )
    conn.commit()
    return store.fetchone(conn, "SELECT * FROM stack_intakes WHERE id=?", (iid,))


def stack_board(conn) -> dict:
    stacks = list_stacks(conn)
    tons = sum(float(s["remain_tons"]) for s in stacks)
    return {
        "stack_count": len(stacks),
        "remain_tons_total": round(tons, 2),
        "stacks": stacks[:12],
    }