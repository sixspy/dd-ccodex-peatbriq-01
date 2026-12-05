"""压砖结批与热值出证写口互斥。

pb_f01「含水开机次锁」争用：acquire 以 mutex_holders.lock_name 主键
INSERT 作为唯一原子仲裁——插入成功即认领；主键冲突说明已有持锁行，
未过期则写 mutex_traces(lost) 并抛 409（争用失败必须见红），
只有过期锁才允许接管。旧版「先 SELECT 再 UPSERT」存在检查-竞态，
双请求可同时 won，已由 tests/pb_f01_race_moist.py 钉死。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from backend import store


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _write_trace(
    conn, lock_name: str, actor: str, outcome: str, now_iso: str
) -> None:
    conn.execute(
        "INSERT INTO mutex_traces(lock_name, actor, outcome, created_at) VALUES (?,?,?,?)",
        (lock_name, actor, outcome, now_iso),
    )


def acquire(conn, lock_name: str, actor: str, ttl_seconds: int = 120) -> dict:
    now = _now()
    now_iso = now.isoformat()
    expires = (now + timedelta(seconds=ttl_seconds)).isoformat()
    try:
        conn.execute(
            """
            INSERT INTO mutex_holders(lock_name, holder, generation, expires_at)
            VALUES (?,?,?,?)
            """,
            (lock_name, actor, 1, expires),
        )
        gen = 1
    except sqlite3.IntegrityError:
        held = store.fetchone(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,))
        expired = True
        if held and held.get("expires_at"):
            try:
                expired = datetime.fromisoformat(held["expires_at"]) <= now
            except ValueError:
                expired = False
        if held and not expired:
            # 争用落败：真实 409 + lost 痕迹，禁止以样式或假成功顶替
            _write_trace(conn, lock_name, actor, "lost", now_iso)
            conn.commit()
            raise HTTPException(
                status_code=409,
                detail=f"「{lock_name}」开机次锁被 {held.get('holder')} 占用，争用失败",
            )
        gen = (int(held["generation"]) + 1) if held else 1
        conn.execute(
            """
            UPDATE mutex_holders SET holder=?, generation=?, expires_at=?
            WHERE lock_name=?
            """,
            (actor, gen, expires, lock_name),
        )
    _write_trace(conn, lock_name, actor, "won", now_iso)
    conn.commit()
    return {"lock_name": lock_name, "holder": actor, "generation": gen, "expires_at": expires}


def release(conn, lock_name: str, actor: str) -> dict:
    held = store.fetchone(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,))
    if not held:
        return {"ok": True}
    if held["holder"] != actor:
        raise HTTPException(status_code=403, detail="非持锁人")
    conn.execute("DELETE FROM mutex_holders WHERE lock_name=?", (lock_name,))
    conn.commit()
    return {"ok": True}


def require_holder(conn, lock_name: str, actor: str) -> dict:
    held = store.fetchone(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,))
    if not held or held["holder"] != actor:
        raise HTTPException(status_code=409, detail="未持锁不得写正式行")
    return held


def list_state(conn) -> dict:
    return {
        "holders": store.fetchall(conn, "SELECT * FROM mutex_holders"),
        "traces": store.fetchall(
            conn, "SELECT * FROM mutex_traces ORDER BY id DESC LIMIT 80"
        ),
    }