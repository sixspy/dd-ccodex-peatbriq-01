#!/usr/bin/env python3
"""pb_f01 并发复现脚本：「含水开机次锁」双请求同锁不得双成。

确定性三段式（不依赖调度运气，不做样式顶替）：
  A. 含水超标写口闸：造均值 45%（目标 38%）的 peatbriq-01 夹具垛，
     POST /api/shifts 必须 400 且明细点明含水超标，主表不得增行。
  B. 锁争用竞赛：N 个线程屏障并发 POST /api/mutex/acquire 同一把
     moisture-open-shift（认领后持锁不自动释放），必须恰好 1 个 200、
     其余 409，且 /api/mutex 痕迹含 lost。
  C. 写口接线：显式持锁时 POST /api/shifts 必须 409；释放锁后
     同一达标垛再开机次必须 200（证明 open_shift 真的走这把锁）。

用法：
  python scripts/race_pb_f01_moist.py                 # 对接 127.0.0.1:13440，不可达则自动拉起临时库服务
  python scripts/race_pb_f01_moist.py --boot          # 强制自启（临时库，不动 data/peatbriq.db）
  python scripts/race_pb_f01_moist.py --base http://127.0.0.1:13455 --no-boot
  python scripts/race_pb_f01_moist.py --workers 4
退出码：全部判据通过 0（GREEN），任一不过 1（RED），服务不可达 2。
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
LOCK_NAME = "moisture-open-shift"
RED = "\033[31m"
GREEN = "\033[32m"
RESET = "\033[0m"


def log(ok: bool, msg: str) -> bool:
    print(f"{GREEN if ok else RED}{'PASS' if ok else 'RED'} {RESET}{msg}")
    return ok


def wait_health(base: str, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(base + "/health", timeout=1.5)
            if r.status_code == 200 and r.json().get("ok"):
                return True
        except Exception:
            time.sleep(0.3)
    return False


def free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("无可用端口")


def boot_server(port: int) -> subprocess.Popen:
    tmp_dir = Path(tempfile.mkdtemp(prefix="race_pb_f01_"))
    db_path = tmp_dir / "race.db"
    env = os.environ.copy()
    env["PEATBRIQ_DB"] = str(db_path)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)]
    proc = subprocess.Popen(
        cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    print(f"[race_pb_f01_moist] 自启临时库服务，PEATBRIQ_DB={db_path}")
    return proc


def login(client: httpx.Client, user: str, password: str) -> dict:
    r = client.post("/api/login", json={"login_name": user, "password": password}, timeout=10)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_rack(client: httpx.Client, auth: dict, code: str, readings: list[float], pit_id: int) -> int:
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={"ledger_code": f"CL-{code}", "pit_id": pit_id, "wet_tons": 15.0, "fibre_grade": "混合"},
        timeout=10,
    )
    reg.raise_for_status()
    rack = client.post(
        "/api/racks",
        headers=auth,
        json={"rack_code": code, "drying_mode": "露天条架", "ledger_ids": [reg.json()["id"]], "note": "race_pb_f01"},
        timeout=10,
    )
    rack.raise_for_status()
    rid = rack.json()["id"]
    for pct in readings:
        m = client.post(
            "/api/dry-readings", headers=auth, json={"rack_id": rid, "moisture_pct": pct}, timeout=10
        )
        m.raise_for_status()
    c = client.post(f"/api/racks/{rid}/close", headers=auth, timeout=10)
    c.raise_for_status()
    return rid


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("PEATBRIQ_BASE_URL", "http://127.0.0.1:13440"))
    ap.add_argument("--user", default="briquer")
    ap.add_argument("--password", default="peat-demo")
    ap.add_argument("--workers", type=int, default=2, help="同锁并发认领数（默认双请求）")
    ap.add_argument("--boot", action="store_true", help="目标不可达时自动拉起临时库 uvicorn（默认开启探测）")
    ap.add_argument("--no-boot", dest="boot", action="store_false", help="不自动拉起服务")
    ap.set_defaults(boot=True)
    args = ap.parse_args()

    base = args.base.rstrip("/")
    proc = None
    if not wait_health(base, timeout=2.0):
        if not args.boot:
            print(f"{RED}RED{RESET} 服务 {base} 不可达；请先启动 uvicorn 或允许脚本 --boot")
            return 2
        try:
            preferred = int(base.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            preferred = 13440
        port = free_port(preferred)
        base = f"http://127.0.0.1:{port}"
        print(f"[race_pb_f01_moist] 目标不可达，自动拉起服务 {base}")
        proc = boot_server(port)
        if not wait_health(base, timeout=40.0):
            if proc.stdout:
                print(proc.stdout.read(2000))
            print(f"{RED}RED{RESET} 自启服务未就绪")
            proc.terminate()
            return 2

    failures = 0
    try:
        with httpx.Client(base_url=base) as client:
            auth = login(client, args.user, args.password)
            print(f"[race_pb_f01_moist] 已登录 {args.user} @ {base}；锁名 {LOCK_NAME}")
            tag = time.strftime("%m%d%H%M%S") + f"-{os.getpid()}"

            # 预置清理：清掉可能残留的同名锁（同一演示席位可释放）
            client.post("/api/mutex/release", headers=auth, json={"lock_name": LOCK_NAME}, timeout=10)

            # A. 含水超标写口闸（peatbriq-01 夹具：44/46 均值 45 > 目标 38）
            over_code = f"RACE-PB01-OVR-{tag}"
            over_rid = make_rack(client, auth, over_code, [44.0, 46.0], pit_id=2)
            over_resp = client.post(
                "/api/shifts",
                headers=auth,
                json={"shift_code": f"SH-RACE-OVR-{tag}", "machine_id": 1, "rack_ids": [over_rid]},
                timeout=15,
            )
            gate_ok = over_resp.status_code == 400 and "含水" in over_resp.text and "超标" in over_resp.text
            failures += 0 if log(
                gate_ok,
                f"A 超标垛开机次被策略闸拒绝 400（实际 {over_resp.status_code}）",
            ) else 1

            # B. 双请求同锁竞赛：N 线程屏障并发认领，持锁不自动释放
            n = max(2, args.workers)
            statuses: list[int] = []
            slock = threading.Lock()
            barrier = threading.Barrier(n)

            def acquire_race(i: int) -> None:
                barrier.wait()
                try:
                    with httpx.Client(base_url=base, timeout=20) as cl:
                        r = cl.post(
                            "/api/mutex/acquire", headers=auth, json={"lock_name": LOCK_NAME}
                        )
                        with slock:
                            statuses.append(r.status_code)
                except Exception as e:
                    print(f"  认领线程 {i} 异常: {type(e).__name__}: {e}")
                    with slock:
                        statuses.append(599)

            with ThreadPoolExecutor(max_workers=n) as pool:
                list(pool.map(acquire_race, range(n)))
            statuses_sorted = sorted(statuses)
            want = sorted([200] + [409] * (n - 1))
            race_ok = statuses_sorted == want and len(statuses) == n
            failures += 0 if log(
                race_ok,
                f"B 同锁 {n} 并发认领恰好 1×200 + {n - 1}×409（实际 {statuses_sorted}）",
            ) else 1

            mutex = client.get("/api/mutex", headers=auth, timeout=10).json()
            traces = [t for t in mutex.get("traces", []) if t.get("lock_name") == LOCK_NAME]
            lost_ok = any(t.get("outcome") == "lost" for t in traces) and any(
                t.get("outcome") == "won" for t in traces
            )
            failures += 0 if log(lost_ok, f"B 锁痕迹含 won/lost 真实记录（近 {len(traces)} 条）") else 1

            # 释放 B 段胜者持有的锁，进入 C 段
            rel = client.post("/api/mutex/release", headers=auth, json={"lock_name": LOCK_NAME}, timeout=10)
            rel_ok = rel.status_code == 200
            failures += 0 if log(rel_ok, "B 收尾释放竞赛锁") else 1

            # C. 写口接线：持锁期间开机次必须 409；释放后达标垛开机次必须 200
            ok_code = f"RACE-PB01-OK-{tag}"
            ok_rid = make_rack(client, auth, ok_code, [30.0], pit_id=3)  # 均值 30 <= 38

            hold = client.post("/api/mutex/acquire", headers=auth, json={"lock_name": LOCK_NAME}, timeout=10)
            hold_ok = hold.status_code == 200
            failures += 0 if log(hold_ok, "C 测试侧显式持有含水开机次锁") else 1

            blocked = client.post(
                "/api/shifts",
                headers=auth,
                json={"shift_code": f"SH-RACE-LOCKED-{tag}", "machine_id": 1, "rack_ids": [ok_rid]},
                timeout=15,
            )
            blocked_ok = blocked.status_code == 409
            failures += 0 if log(
                blocked_ok,
                f"C 持锁时 POST /api/shifts 被锁争用拦截 409（实际 {blocked.status_code}）",
            ) else 1

            client.post("/api/mutex/release", headers=auth, json={"lock_name": LOCK_NAME}, timeout=10)
            opened = client.post(
                "/api/shifts",
                headers=auth,
                json={"shift_code": f"SH-RACE-OPEN-{tag}", "machine_id": 1, "rack_ids": [ok_rid]},
                timeout=15,
            )
            open_ok = opened.status_code == 200 and opened.json().get("shift_code") == f"SH-RACE-OPEN-{tag}"
            failures += 0 if log(
                open_ok,
                f"C 释放锁后达标垛正常抬正式机次号（实际 {opened.status_code}）",
            ) else 1

            # D. 对账服务对本次自造切口的结论必须为真齐（超标垛无挂次）
            recon = client.get("/api/reconcile/moist-press", headers=auth, timeout=10).json()
            own_violations = [
                v for v in recon.get("violations", []) if v.get("rack_code", "").startswith(f"RACE-PB01-")
            ]
            recon_ok = recon.get("balanced") is True or not own_violations
            failures += 0 if log(
                recon_ok,
                f"D 对账服务未把本切口夹具判违例（balanced={recon.get('balanced')}, 本批违例 {len(own_violations)}）",
            ) else 1
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            print("[race_pb_f01_moist] 已停止自启服务")

    if failures:
        print(f"{RED}RACE PB-F01: RED（{failures} 项未过）{RESET}")
        return 1
    print(f"{GREEN}RACE PB-F01: GREEN（含水闸 + 开机次锁争用 + 对账均真实生效）{RESET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
