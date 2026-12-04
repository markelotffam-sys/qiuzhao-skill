#!/usr/bin/env python3
"""转化率复盘：各优先级的实际进过面率 / Offer 率（轻量反馈闭环，不做自动调参）。

用法：python3 scripts/conversion_report.py

口径（1.1.1 修正）：
- 进过面 = 关联了面试记录，或当前状态已到达 一面/二面/三面/HR面/Offer
  （不能只看当前状态——"面完三面被拒"当前是「已挂」，也算进过面）
- 分母只算已投递的（排除「待投递」「放弃」）
- 样本 <20 条的档位仅供参考，调权重人工判断
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qz_lib as qz

INTERVIEW_PLUS = {"一面", "二面", "三面", "HR面", "Offer"}
DENOM_EXCLUDE = {"待投递", "放弃", ""}
PRIO = ["P0", "P1", "P2"]


def main() -> int:
    cfg = qz.load_config()
    apps = qz.records("投递记录", cfg)

    def val(r, k):
        v = r["fields"].get(k)
        return v[0] if isinstance(v, list) and v and isinstance(v[0], str) else v

    # 进过面 = 有面试记录关联（link 值含 record_id）或状态到达一面+
    interviewed_ids = set()
    try:
        for iv in qz.records("面试记录", cfg):
            link = iv["fields"].get("关联投递") or []
            for item in link if isinstance(link, list) else []:
                if isinstance(item, dict) and item.get("id"):
                    interviewed_ids.add(item["id"])
    except SystemExit:
        pass

    def interviewed(r):
        return r["record_id"] in interviewed_ids or (val(r, "状态") or "") in INTERVIEW_PLUS

    print("【转化率复盘】（进过面=有面试记录或状态到达一面+；分母=已投递，排除待投递/放弃）")
    print(f"{'优先级':<4} {'分母':>4} {'进过面':>6} {'进面率':>7} {'Offer':>5} {'Offer率':>7}  提示")
    for p in PRIO:
        rows = [r for r in apps if val(r, "优先级") == p and (val(r, "状态") or "") not in DENOM_EXCLUDE]
        n = len(rows)
        iv = sum(1 for r in rows if interviewed(r))
        off = sum(1 for r in rows if val(r, "状态") == "Offer")
        note = "" if n >= 20 else "样本<20，仅供参考"
        if n:
            print(f"{p:<4} {n:>4} {iv:>6} {iv / n:>6.0%} {off:>5} {off / n:>6.0%}  {note}")
        else:
            print(f"{p:<4} {0:>4} {'-':>6} {'-':>7} {'-':>5} {'-':>7}")

    others = [r for r in apps if val(r, "优先级") not in PRIO]
    no_status = [r for r in apps if val(r, "优先级") in PRIO and not (val(r, "状态") or "")]
    if others:
        print(f"\n（另有 {len(others)} 条未填优先级，未纳入统计）")
    if no_status:
        print(f"（另有 {len(no_status)} 条未填状态，未纳入已投递分母）")
    print("\n说明：本视图只呈现事实，**不自动调权重**。样本充足时可参考进面率差异，")
    print("人工决定是否调整「评分规则」表的方向/平台/城市档位或权重。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
