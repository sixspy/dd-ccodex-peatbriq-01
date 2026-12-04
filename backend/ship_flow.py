"""发运扣垛吨与泊位配额。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import calorific_flow
from backend import stack_flow
from backend.policy import PolicyError, assert_formal_cert, assert_stack_has_tons


def list_dispatches(conn) -> list[dict]:
    return store.fetchall(
        conn,
        """
        SELECT d.*, st.stack_code, c.cert_code, c.grade
        FROM ship_dispatches d
        JOIN stack_pallets st ON st.id=d.stack_id
        JOIN calorific_certs c ON c.id=d.cert_id
        ORDER BY d.id DESC
        """,
    )


def get_dispatch(conn, dispatch_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM ship_dispatches WHERE id=?", (dispatch_id,))


def dispatch_tons(
    conn,
    *,
    dispatch_code: str,
    stack_id: int,
    cert_id: int,
    tons_out: float,
    berth: str,
    actor: str,
) -> dict:
    stack = stack_flow.get_stack(conn, stack_id)
    if not stack:
        raise LookupError("垛不存在")
    cert = calorific_flow.get_cert(conn, cert_id)
    if not cert:
        raise LookupError("热值证不存在")
    if float(tons_out) <= 0:
        raise PolicyError("发运吨须为正")
    assert_formal_cert(cert)
    assert_stack_has_tons(stack, tons_out)

    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """INSERT INTO ship_dispatches(dispatch_code, stack_id, cert_id, tons_out, berth, created_at, operator)
           VALUES (?,?,?,?,?,?,?)""",
        (dispatch_code, stack_id, cert_id, tons_out, berth, now, actor),
    )
    did = cur.lastrowid
    new_rem = float(stack["remain_tons"]) - float(tons_out)
    label = "在储" if new_rem > 0.01 else "空垛"
    conn.execute(
        "UPDATE stack_pallets SET remain_tons=?, status=?, updated_at=? WHERE id=?",
        (max(0, new_rem), label, now, stack_id),
    )
    store.write_journal(
        conn,
        actor,
        "ship.dispatch",
        f"dispatch:{did}",
        {"tons_out": tons_out, "berth": berth},
    )
    conn.commit()
    return store.fetchone(
        conn,
        """
        SELECT d.*, st.stack_code, c.cert_code
        FROM ship_dispatches d
        JOIN stack_pallets st ON st.id=d.stack_id
        JOIN calorific_certs c ON c.id=d.cert_id
        WHERE d.id=?
        """,
        (did,),
    )


def ship_board(conn) -> dict:
    rows = list_dispatches(conn)[:10]
    shipped = sum(float(d["tons_out"]) for d in store.fetchall(conn, "SELECT tons_out FROM ship_dispatches"))
    return {"recent": rows, "shipped_tons": round(shipped, 2)}