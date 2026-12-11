"""代订柜台服务：预演回单、放行纪律、当班接单与并发延迟观测。"""

from concurrent.futures import ThreadPoolExecutor
import math
import time

from .domain import LIVE, first_item
from .errors import CounterMissing
from .jsonio import dumps, fingerprint
from .metrics import rehearsal_report
from .policy import choose_edition
from .samples import corrected_sample_set, original_sample_set, split_by_blank
from .store import CounterStore

# 四位值班员并发预演，交单到拿到回单的 SLO（毫秒）与关注分位。
WORKERS = 4
LATENCY_SLO_MS = 50.0
P95 = 95

DATASETS = {
    "original": original_sample_set,
    "corrected": corrected_sample_set,
}


def percentile(values, pct):
    """最近秩（nearest-rank）百分位，rank = ceil(pct/100 * n)，输入为毫秒序列。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, min(len(ordered), math.ceil((pct / 100.0) * len(ordered))))
    return ordered[rank - 1]


class CounterService:
    def __init__(self, path):
        self.store = CounterStore(path)
        self.store.initialize()

    # ---------- 预演 ----------
    def rehearse(self, dataset_version, run_id, idempotency_key=None):
        """对一套 80 张样单跑两版预演，产出带回单读数的 staged 回单。

        四位值班员并发分单，记录每张单子「交单 -> 拿到回单」的耗时并汇总 p95，
        以验证全班耗时第 95 百分位不超过 50 毫秒。
        """
        if dataset_version not in DATASETS:
            raise CounterMissing(f"未知样单版本: {dataset_version}")
        slips = DATASETS[dataset_version]()
        chosen, decision = choose_edition(slips)
        report = rehearsal_report(slips, chosen)
        latency = self._concurrent_timing(slips, chosen)
        report["decision"] = decision
        report["latency_ms"] = latency
        report["latency_slo"] = {
            "workers": WORKERS, "limit_ms": LATENCY_SLO_MS, "percentile": P95,
            "p95_ms": latency["p95_ms"], "within_slo": latency["p95_ms"] <= LATENCY_SLO_MS,
        }

        run = {
            "run_id": run_id,
            "dataset_version": dataset_version,
            "dataset_fingerprint": fingerprint([
                {"id": s["id"], "wanted": s["wanted"], "query": s["query"]} for s in slips]),
            "selected_edition": chosen,
            "status": "staged",
            "report": report,
        }

        def persist(db):
            db.execute(
                "INSERT INTO runs(run_id,dataset_version,dataset_fingerprint,"
                "selected_edition,status,report) VALUES (?,?,?,?,?,?)",
                (run["run_id"], run["dataset_version"], run["dataset_fingerprint"],
                 run["selected_edition"], run["status"], dumps(run["report"])),
            )
            db.execute("INSERT INTO audit(run_id,action,details) VALUES (?,?,?)",
                       (run_id, "rehearse", dumps(
                           {"dataset_version": dataset_version, "selected_edition": chosen,
                            "p95_ms": latency["p95_ms"]})))
            return run

        if idempotency_key:
            saved, replayed = self.store.once(
                idempotency_key, fingerprint({"run_id": run_id, "dataset": dataset_version}), persist)
            run = saved
            run["replayed"] = replayed
        else:
            self.store.insert_run(run)
        return run

    def _concurrent_timing(self, slips, edition):
        """四位值班员并发处理全部样单，测量端到端分单延迟。"""
        timings = []

        def handle(slip):
            start = time.perf_counter()
            offered = first_item(edition, slip)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return slip["id"], offered, elapsed_ms

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            results = list(pool.map(handle, slips))
        timings = [item[2] for item in results]
        return {
            "workers": WORKERS,
            "sample_total": len(slips),
            "max_ms": round(max(timings), 4),
            "p95_ms": round(percentile(timings, P95), 4),
        }

    # ---------- 放行与当班版 ----------
    def release(self, run_id):
        brief = self.store.release(run_id)
        if brief is None:
            raise CounterMissing("回单不存在，无法放行")
        return brief

    def live_edition(self):
        """当前实际开柜的版。新回单放行前一律仍是在售版。"""
        live = self.store.live()
        return live["edition"] if live else LIVE

    def serve_slip(self, slip):
        """柜台按当班版实际接单，返回首项；未放行任何回单时按在售版。"""
        edition = self.live_edition()
        return {"edition": edition, "first_item": first_item(edition, slip)}

    # ---------- 回单核对 ----------
    def receipt(self, run_id):
        run = self.store.get_run(run_id)
        if run is None:
            raise CounterMissing("回单不存在")
        live = self.store.live()
        # 旧回单失效：只有放行成当班版的回单才能对上当前柜台。
        run["is_current"] = bool(live and live["run_id"] == run_id)
        run["live_edition"] = live["edition"] if live else LIVE
        return run

    def open_counter_with_receipt(self, run_id):
        """模拟「拿某张回单来开柜」：旧回单必须失效，柜台仍照在售版/当班版接单。"""
        run = self.store.get_run(run_id)
        if run is None:
            raise CounterMissing("回单不存在")
        live = self.store.live()
        current_run_id = live["run_id"] if live else None
        if current_run_id != run_id:
            return {
                "accepted_receipt": False,
                "reason": "旧回单已失效：该回单尚未放行或已被更新代次取代",
                "counter_edition": live["edition"] if live else LIVE,
            }
        return {"accepted_receipt": True, "counter_edition": run["selected_edition"]}

    def audit_trail(self, limit=100):
        return self.store.audit_trail(limit)

    def dataset_preview(self, dataset_version):
        if dataset_version not in DATASETS:
            raise CounterMissing(f"未知样单版本: {dataset_version}")
        slips = DATASETS[dataset_version]()
        ordered, blanks = split_by_blank(slips)
        return {
            "dataset_version": dataset_version,
            "sample_total": len(slips),
            "order_slip_total": len(ordered),
            "blank_total": len(blanks),
        }
