"""主链路：清塘 → 晾晒 → 机次结批 → 热值证 → 垛入库 → 发运扣吨。"""
from __future__ import annotations


def _prep_stubs(client, auth):
    assert (
        client.patch(
            "/api/stubs/moisture",
            headers=auth,
            json={"linked": True, "last_pct": 24.5},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/stubs/calorimeter",
            headers=auth,
            json={"linked": True, "last_mj_kg": 19.2},
        ).status_code
        == 200
    )


def test_login_and_meta(client):
    r = client.post("/api/login", json={"login_name": "briquer", "password": "peat-demo"})
    assert r.status_code == 200
    token = r.json()["token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    meta = client.get("/api/meta")
    assert meta.status_code == 200
    assert meta.json()["domain"] == "其它垂类"
    assert "泥炭" in meta.json()["sub"]


def test_reject_rack_without_clear(client, auth):
    _prep_stubs(client, auth)
    r = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": "DR-X",
            "drying_mode": "露天条架",
            "ledger_ids": [1],
            "note": "",
        },
    )
    assert r.status_code == 400
    assert "未核清" in r.json()["detail"]


def test_full_happy_path(client, auth):
    _prep_stubs(client, auth)
    # 新开采掘单 on cleared pit 2
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": "CL-HAPPY",
            "pit_id": 2,
            "wet_tons": 12.0,
            "fibre_grade": "藓丘",
        },
    )
    assert reg.status_code == 200, reg.text
    ledger_id = reg.json()["id"]

    rack = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": "DR-HAPPY",
            "drying_mode": "棚内翻晒",
            "ledger_ids": [ledger_id],
            "note": "快测",
        },
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]

    moist = client.post(
        "/api/dry-readings",
        headers=auth,
        json={"rack_id": rack_id, "use_stub": True},
    )
    assert moist.status_code == 200, moist.text

    closed = client.post(f"/api/racks/{rack_id}/close", headers=auth)
    assert closed.status_code == 200, closed.text
    assert closed.json()["closed"] == 1

    shift = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": "SH-HAPPY",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 400,
            "note": "",
        },
    )
    assert shift.status_code == 200, shift.text
    shift_id = shift.json()["id"]

    assert client.patch(
        f"/api/shifts/{shift_id}/bricks",
        headers=auth,
        json={"brick_count": 420},
    ).status_code == 200

    cert_early = client.post(
        "/api/certs",
        headers=auth,
        json={"cert_code": "CF-EARLY", "shift_id": shift_id, "as_shadow": False},
    )
    assert cert_early.status_code == 400
    assert "未结批" in cert_early.json()["detail"]

    sample_early = client.post(
        "/api/cal-samples",
        headers=auth,
        json={"shift_id": shift_id, "moisture_pct": 22.0, "use_stub": True},
    )
    assert sample_early.status_code == 200, sample_early.text

    shadow = client.post(
        "/api/certs",
        headers=auth,
        json={"cert_code": "CF-SH", "shift_id": shift_id, "as_shadow": True},
    )
    assert shadow.status_code == 200, shadow.text

    batch = client.post(f"/api/shifts/{shift_id}/batch", headers=auth)
    assert batch.status_code == 200, batch.text
    assert batch.json()["batched"] == 1

    cert = client.post(
        "/api/certs",
        headers=auth,
        json={"cert_code": "CF-HAPPY", "shift_id": shift_id, "as_shadow": False},
    )
    assert cert.status_code == 200, cert.text
    cert_id = cert.json()["id"]
    assert cert.json()["status"] == "正式"

    intake = client.post(
        "/api/intakes",
        headers=auth,
        json={
            "intake_code": "IN-H1",
            "stack_id": 1,
            "cert_id": cert_id,
            "tons_in": 50.0,
            "as_shadow": False,
        },
    )
    assert intake.status_code == 200, intake.text

    ship = client.post(
        "/api/dispatches",
        headers=auth,
        json={
            "dispatch_code": "SP-H1",
            "stack_id": 1,
            "cert_id": cert_id,
            "tons_out": 20.0,
            "berth": "铁路侧线甲",
        },
    )
    assert ship.status_code == 200, ship.text

    stacks = client.get("/api/stacks", headers=auth).json()
    st1 = next(s for s in stacks if s["id"] == 1)
    assert abs(float(st1["remain_tons"]) - 30.0) < 0.01


def test_reject_ship_without_cert(client, auth):
    _prep_stubs(client, auth)
    stacks = client.get("/api/stacks", headers=auth).json()
    stack_id = stacks[0]["id"]
    r = client.post(
        "/api/dispatches",
        headers=auth,
        json={
            "dispatch_code": "SP-BAD",
            "stack_id": stack_id,
            "cert_id": 9999,
            "tons_out": 1.0,
            "berth": "公路月台乙",
        },
    )
    assert r.status_code == 404


def test_viewer_cannot_write(client):
    r = client.post("/api/login", json={"login_name": "viewer", "password": "peat-demo"})
    token = r.json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    bad = client.post(
        "/api/pits",
        headers=h,
        json={"pit_code": "X", "zone_name": "北洼草本带", "wet_reserve_t": 10, "note": ""},
    )
    assert bad.status_code == 401