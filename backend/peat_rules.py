"""热值档位、泥炭品级与工艺口径说明。"""
from __future__ import annotations

from dataclasses import dataclass

from backend.policy import CERT_GRADES, grade_from_mj


@dataclass(frozen=True)
class FuelBand:
    code: str
    name: str
    mj_floor: float
    moisture_cap: float
    ash_note: str


FUEL_BANDS: tuple[FuelBand, ...] = (
    FuelBand("PB-A", "草本优泥炭", 19.8, 21.5, "灰分偏低，宜民用炉灶"),
    FuelBand("PB-B", "混合泥炭", 18.2, 23.0, "纤维混合，压密须达标"),
    FuelBand("PB-C", "藓丘泥炭", 17.0, 24.5, "多孔，晾晒须充分"),
    FuelBand("PB-D", "退化泥炭", 15.5, 26.0, "仅工业掺烧"),
)

PRESS_PROFILES: dict[str, dict] = {
    "P1-单冲": {"stroke_mm": 420, "dwell_sec": 8, "target_mpa": 12.5},
    "P2-双冲": {"stroke_mm": 380, "dwell_sec": 12, "target_mpa": 15.0},
    "P3-连续": {"stroke_mm": 360, "dwell_sec": 6, "target_mpa": 11.0},
}

DRYING_TARGETS: dict[str, float] = {
    "露天条架": 38.0,
    "棚内翻晒": 32.0,
    "热风辅助": 28.0,
}

HANDBOOK_EXTRA: list[dict] = [
    {
        "title": "压密与碎块",
        "body": "单块碎率超过百分之八须退回翻晒。结批前核对冲程与保压秒数是否匹配机台档案。",
    },
    {
        "title": "氧量换算",
        "body": "正式热值须对应同一机次平行样均值。仪器空桩时只允许影子试算，不得打印合格证。",
    },
]


def explain_grade(mj_per_kg: float, moisture_pct: float) -> dict:
    grade = grade_from_mj(mj_per_kg, moisture_pct)
    idx = CERT_GRADES.index(grade) if grade in CERT_GRADES else 3
    band = None
    for fb in FUEL_BANDS:
        if mj_per_kg >= fb.mj_floor and moisture_pct <= fb.moisture_cap:
            band = fb
            break
    return {
        "grade": grade,
        "rank_index": idx,
        "suggested_band": band.code if band else "",
        "band_name": band.name if band else "",
        "mj_per_kg": mj_per_kg,
        "moisture_pct": moisture_pct,
        "formal_eligible": grade in ("优燃", "合格"),
    }


def list_fuel_bands() -> list[dict]:
    return [
        {
            "code": b.code,
            "name": b.name,
            "mj_floor": b.mj_floor,
            "moisture_cap": b.moisture_cap,
            "ash_note": b.ash_note,
        }
        for b in FUEL_BANDS
    ]


def drying_target_for(mode: str) -> float:
    return DRYING_TARGETS.get(mode, 35.0)


def press_profile(name: str) -> dict:
    return dict(PRESS_PROFILES.get(name, PRESS_PROFILES["P1-单冲"]))