"""登录与角色：压砖工 / 只读巡查。"""
from __future__ import annotations

import hashlib
import secrets
from typing import Any

from backend import store

_TOKENS: dict[str, dict[str, Any]] = {}


def hash_pass(raw: str) -> str:
    return hashlib.sha256(("peatbriq|" + raw).encode("utf-8")).hexdigest()


def ensure_demo_staff(conn) -> None:
    if store.fetchone(conn, "SELECT id FROM staff_accounts WHERE login_name=?", ("briquer",)):
        return
    conn.execute(
        "INSERT INTO staff_accounts(login_name, pass_hash, display, role_code) VALUES (?,?,?,?)",
        ("briquer", hash_pass("peat-demo"), "压砖工长", "briquer"),
    )
    conn.execute(
        "INSERT INTO staff_accounts(login_name, pass_hash, display, role_code) VALUES (?,?,?,?)",
        ("viewer", hash_pass("peat-demo"), "巡察", "viewer"),
    )
    conn.commit()


def login(conn, login_name: str, password: str) -> dict[str, Any]:
    ensure_demo_staff(conn)
    row = store.fetchone(
        conn,
        "SELECT * FROM staff_accounts WHERE login_name=?",
        (login_name,),
    )
    if not row or row["pass_hash"] != hash_pass(password):
        raise PermissionError("账号或口令错误")
    token = secrets.token_urlsafe(24)
    _TOKENS[token] = {
        "login_name": row["login_name"],
        "display": row["display"],
        "role_code": row["role_code"],
    }
    return {"token": token, "user": _TOKENS[token]}


def require(token: str | None, *, write: bool = False) -> dict[str, Any]:
    if not token or token not in _TOKENS:
        raise PermissionError("未登录")
    user = _TOKENS[token]
    if write and user["role_code"] == "viewer":
        raise PermissionError("只读账号禁止写操作")
    return user