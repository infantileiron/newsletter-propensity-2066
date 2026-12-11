"""端到端演示：代订柜台两版预演、选版、回单失效与更正重演。

运行：python3 -m counter.demo
仅使用标准库，数据库落在临时目录，演示结束即清理。
"""

import json
import tempfile
from pathlib import Path

from counter.domain import LIVE, TRIAL
from counter.service import CounterService


def j(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def print_readout(readout, indent="    "):
    print(f"{indent}样单 {readout['sample_total']} 张，接对 {readout['correct_total']} 张")
    print(f"{indent}订条命中率：{readout['order_hit_rate']}"
          f"（{readout['order_hit_total']}/{readout['order_slip_total']} 点名订条收到该栏）")
    print(f"{indent}空单误荐率：{readout['blank_false_recommend_rate']}"
          f"（{readout['blank_false_recommend_total']}/{readout['blank_total']} 空单被报栏名）")


def main():
    workdir = tempfile.TemporaryDirectory(prefix="counter-demo-")
    db = Path(workdir.name) / "counter.sqlite3"
    svc = CounterService(db)

    print("== 更正前 80 张样单（20 订条 + 60 空单）的两版预演 ==")
    old = svc.rehearse("original", "run-original")
    for edition in (LIVE, TRIAL):
        print(f"  版：{edition}")
        print_readout(old["report"]["editions"][edition])
    slo = old["report"]["latency_slo"]
    print(f"  并发：{slo['workers']} 位值班员，p95={slo['p95_ms']}ms，"
          f"SLO {slo['limit_ms']}ms -> {'达标' if slo['within_slo'] else '超标'}")
    print(f"  本班选用版：{old['selected_edition']}（{old['report']['decision']['rationale']}）")

    print("\n== 版房尚未放行，有人拿更正前回单来开柜 ==")
    print(" ", j(svc.open_counter_with_receipt("run-original")))
    print("  当班版仍为：", svc.live_edition())

    print("\n== 一张桥南空单补签订条，更正后 80 张重新预演 ==")
    new = svc.rehearse("corrected", "run-corrected")
    for edition in (LIVE, TRIAL):
        print(f"  版：{edition}")
        print_readout(new["report"]["editions"][edition])
    print("  选用版仍为：", new["selected_edition"])

    print("\n== 新回单放行；重试放行不重复开版 ==")
    print("  首次：", j(svc.release("run-corrected")))
    print("  重试：", j(svc.release("run-corrected")))
    print("  旧回单状态：", j(svc.open_counter_with_receipt("run-original")))

    print("\n== 服务重启后凭原回单对上当班版与两项读数 ==")
    restarted = CounterService(db)
    receipt = restarted.receipt("run-corrected")
    live_readout = receipt["report"]["editions"][LIVE]
    print("  is_current=", receipt["is_current"], "当班版=", restarted.live_edition())
    print("  在售版订条命中率=", live_readout["order_hit_rate"],
          "空单误荐率=", live_readout["blank_false_recommend_rate"])

    workdir.cleanup()


if __name__ == "__main__":
    main()
