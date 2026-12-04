"""泥炭采区、机台与垛场静态参照。"""
from __future__ import annotations

HANDBOOK_APPEND: list[dict] = [
    {
        "title": "冬储倒垛",
        "body": "冻融季倒垛须先核对热值证链。无证的挪垛只记影子轨迹，不计入发运配额。",
    },
]

CUT_ZONES: tuple[str, ...] = (
    "北洼草本带",
    "中央藓丘",
    "南缘退化带",
    "西门采补区",
    "东岸复湿区",
)

YARD_STACKS: tuple[str, ...] = (
    "一号硬垛",
    "二号棚垛",
    "三号待发",
    "四号封存",
)

MACHINE_IDS: tuple[str, ...] = (
    "BRK-01",
    "BRK-02",
    "BRK-03",
)

SHIPPING_BERTHS: tuple[str, ...] = (
    "铁路侧线甲",
    "公路月台乙",
    "内河驳口丙",
)

def zone_glossary() -> list[dict]:
    rows = []
    for z in CUT_ZONES:
        note = {
            "北洼草本带": "草本层厚，湿吨含水偏高",
            "中央藓丘": "纤维长，晾晒周期略长",
            "南缘退化带": "灰分升，热值口径从严",
            "西门采补区": "复湿回填，须单列塘号",
            "东岸复湿区": "季节性禁采窗口",
        }.get(z, "")
        rows.append({"zone": z, "note": note})
    return rows


def berth_limits() -> list[dict]:
    return [
        {"berth": "铁路侧线甲", "max_tons_per_shift": 480, "car_type": "敞车"},
        {"berth": "公路月台乙", "max_tons_per_shift": 120, "car_type": "自卸"},
        {"berth": "内河驳口丙", "max_tons_per_shift": 260, "car_type": "散货驳"},
    ]


def stack_capacity() -> list[dict]:
    return [
        {"code": "一号硬垛", "cap_tons": 1200, "cover": "露天硬化"},
        {"code": "二号棚垛", "cap_tons": 800, "cover": "轻钢棚"},
        {"code": "三号待发", "cap_tons": 600, "cover": "露天"},
        {"code": "四号封存", "cap_tons": 400, "cover": "苫布"},
    ]


def machine_registry() -> list[dict]:
    from backend.peat_rules import PRESS_PROFILES

    out = []
    for mid in MACHINE_IDS:
        prof = "P1-单冲" if mid.endswith("01") else "P2-双冲" if mid.endswith("02") else "P3-连续"
        p = PRESS_PROFILES[prof]
        out.append(
            {
                "machine_id": mid,
                "profile": prof,
                "stroke_mm": p["stroke_mm"],
                "dwell_sec": p["dwell_sec"],
                "target_mpa": p["target_mpa"],
            }
        )
    return out


def traceability_chain() -> list[str]:
    return [
        "湿基采掘塘号",
        "晾晒架次号",
        "压砖机次号",
        "热值证号",
        "垛码",
        "发运单号",
    ]