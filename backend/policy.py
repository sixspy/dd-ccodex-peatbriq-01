"""泥炭压砖结批与热值出证业务规则。"""
from __future__ import annotations


class PolicyError(Exception):
    pass


CERT_GRADES = ("优燃", "合格", "次品", "拒收")


def assert_pit_cleared(pit: dict) -> None:
    if not pit.get("cleared"):
        raise PolicyError("采掘塘未核清湿吨，禁止挂晾晒单")


def assert_rack_closed(rack: dict) -> None:
    if not rack.get("closed"):
        raise PolicyError("晾晒架次未收杆，禁止接入压砖机次")


def assert_moisture_within_target(rack: dict) -> None:
    """pb_f01 策略闸：晾晒含水回执须达标（均值 <= 架次目标含水）。

    切口 peatbriq-01 主链路「晾晒含水超标禁开机次压砖」的唯一闸口。
    由压砖机次服务在机次主行写入前、同一事务临界区内调用；
    闸不过即抛 PolicyError，机次主表不得出现新行（落库写法甲）。
    """
    if not rack.get("closed"):
        raise PolicyError("晾晒架次未收杆，禁止接入压砖机次")
    avg = rack.get("avg_moisture")
    target = rack.get("target_moisture")
    if avg is None or target is None:
        raise PolicyError("晾晒含水回执缺失（无均值或目标值），禁止开机次压砖")
    avg_f = float(avg)
    target_f = float(target)
    if avg_f > target_f + 1e-9:
        raise PolicyError(
            f"晾晒含水超标：收杆均值 {avg_f:.1f}% 高于目标 {target_f:.1f}%，"
            "禁止开机次压砖（须退回翻晒或重新晾晒达标）"
        )


def assert_shift_batched(shift: dict) -> None:
    if not shift.get("batched"):
        raise PolicyError("压砖机次未结批，禁止出具正式热值证")


def assert_formal_cert(cert: dict) -> None:
    if cert.get("is_shadow") or cert.get("status") != "正式":
        raise PolicyError("须绑定正式合格热值证方可发运扣垛吨")
    if cert.get("grade") in ("次品", "拒收"):
        raise PolicyError("热值证未达合格档，禁止发运扣垛")


def assert_stack_has_tons(stack: dict, need: float) -> None:
    tons = float(stack.get("remain_tons", 0))
    if tons + 1e-9 < need:
        raise PolicyError("垛余吨不足，无法发运扣减")


def grade_from_mj(mj_per_kg: float, moisture_pct: float) -> str:
    if mj_per_kg >= 19.5 and moisture_pct <= 22.0:
        return "优燃"
    if mj_per_kg >= 17.5 and moisture_pct <= 25.0:
        return "合格"
    if mj_per_kg >= 15.0:
        return "次品"
    return "拒收"


def handbook_blocks() -> list[dict]:
    from backend.domain_ref import HANDBOOK_APPEND

    base = [
        {
            "title": "湿基采掘",
            "body": "采掘塘核清湿吨并盖章后，才允许开晾晒架次。未清塘的湿吨不得写入晾晒含水采集。",
        },
        {
            "title": "晾晒含水",
            "body": "晾晒架次收杆后锁定含水曲线，均值须不高于架次目标含水；超标垛禁止挂压砖机次，须退回翻晒。快测仪未联机时允许手工录入，但须留痕。",
        },
        {
            "title": "机次结批",
            "body": "压砖机次结批戳记后，才允许出正式热值证。影子证仅供试算，不得用于垛入库或发运。",
        },
        {
            "title": "垛码发运",
            "body": "垛入库须绑合格正式热值证。发运扣吨同时减少垛余吨与发运配额，禁止无证扣吨。",
        },
        {
            "title": "争用",
            "body": "同一机次的结批与热值写口互斥。落败工班只记痕迹，不得覆盖正式证。",
        },
    ]
    return base + list(HANDBOOK_APPEND)


DOMAIN_BLURB = """
泥炭压砖燃料台贯通湿基采掘登记、晾晒含水采集、压砖机次结批、热值检定出证、垛码入库与发运扣垛吨。
业务强调机次结批与正式热值证的先后不变量；外置氧弹热量计与含水快测仪保持空桩可联。
""".strip()