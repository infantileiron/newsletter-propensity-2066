import tempfile
import unittest
from pathlib import Path

from counter.domain import (
    LIVE,
    NORTH,
    QUERY_NORTH,
    QUERY_OTHER,
    QUERY_SOUTH,
    SOUTH,
    TRIAL,
    first_item,
    is_blank,
    is_correct,
    is_false_recommend,
    make_slip,
)
from counter.errors import CounterConflict, CounterMissing
from counter.metrics import evaluate_edition, rehearsal_report
from counter.policy import choose_edition
from counter.samples import (
    FALSE_BLANK_COUNT,
    corrected_sample_set,
    original_sample_set,
    split_by_blank,
)
from counter.service import LATENCY_SLO_MS, CounterService, percentile


class DomainRuleTests(unittest.TestCase):
    def test_first_item_matches_edition_availability(self):
        north_order = make_slip("N1", NORTH, QUERY_NORTH)
        south_order = make_slip("S1", SOUTH, QUERY_SOUTH)
        # 北街两版都接得到。
        self.assertEqual(first_item(LIVE, north_order), NORTH)
        self.assertEqual(first_item(TRIAL, north_order), NORTH)
        # 桥南在售版接不成，试刊版开放后能接成。
        self.assertIsNone(first_item(LIVE, south_order))
        self.assertEqual(first_item(TRIAL, south_order), SOUTH)

    def test_blank_with_same_query_as_south_order_gets_recommended_only_in_trial(self):
        blank = make_slip("B1", None, QUERY_SOUTH)
        self.assertTrue(is_blank(blank))
        # 同样的查询条件，柜台不读读者原意，两版行为与桥南订条一致。
        self.assertIsNone(first_item(LIVE, blank))
        self.assertEqual(first_item(TRIAL, blank), SOUTH)
        self.assertFalse(is_false_recommend(LIVE, blank))
        self.assertTrue(is_false_recommend(TRIAL, blank))

    def test_order_correct_only_when_first_item_is_named_column(self):
        south_order = make_slip("S1", SOUTH, QUERY_SOUTH)
        # 在售版首项为空，不算接对；试刊版报对桥南。
        self.assertFalse(is_correct(LIVE, south_order))
        self.assertTrue(is_correct(TRIAL, south_order))

    def test_blank_correct_only_when_no_column_offered(self):
        quiet_blank = make_slip("B9", None, QUERY_OTHER)
        noisy_blank = make_slip("B1", None, QUERY_SOUTH)
        self.assertTrue(is_correct(LIVE, quiet_blank))
        self.assertTrue(is_correct(TRIAL, quiet_blank))
        # 试刊版给空单报了栏名：空单角度就是误荐、不接对。
        self.assertFalse(is_correct(TRIAL, noisy_blank))


class SampleSetTests(unittest.TestCase):
    def test_original_set_has_20_orders_and_60_blanks(self):
        slips = original_sample_set()
        orders, blanks = split_by_blank(slips)
        self.assertEqual(len(slips), 80)
        self.assertEqual(len(orders), 20)
        self.assertEqual(len(blanks), 60)
        south_blanks = [s for s in blanks if s["query"] == QUERY_SOUTH]
        self.assertEqual(len(south_blanks), FALSE_BLANK_COUNT)

    def test_corrected_set_promotes_one_blank_to_south_order(self):
        slips = corrected_sample_set()
        orders, blanks = split_by_blank(slips)
        self.assertEqual(len(slips), 80)
        self.assertEqual(len(orders), 21)
        self.assertEqual(len(blanks), 59)
        promoted = next(s for s in slips if s["id"] == "B01")
        self.assertEqual(promoted["wanted"], SOUTH)
        # 会被试刊版误荐的桥南条件空单由 4 张降到 3 张。
        south_blanks = [s for s in blanks if s["query"] == QUERY_SOUTH]
        self.assertEqual(len(south_blanks), FALSE_BLANK_COUNT - 1)


class MetricsTests(unittest.TestCase):
    def test_original_readouts_match_rehearsal_figures(self):
        slips = original_sample_set()
        live = evaluate_edition(LIVE, slips)
        trial = evaluate_edition(TRIAL, slips)

        # 在售版：10 北街接对、10 桥南没接成、60 空单都安静 -> 70 张接对。
        self.assertEqual(live["order_hit_total"], 10)
        self.assertEqual(live["order_slip_total"], 20)
        self.assertEqual(live["order_hit_rate"], "50.00%")
        self.assertEqual(live["blank_false_recommend_total"], 0)
        self.assertEqual(live["blank_false_recommend_rate"], "0.00%")
        self.assertEqual(live["correct_total"], 70)

        # 试刊版：桥南也接成，但 4 张同条件空单被误荐。
        self.assertEqual(trial["order_hit_total"], 20)
        self.assertEqual(trial["order_hit_rate"], "100.00%")
        self.assertEqual(trial["blank_false_recommend_total"], 4)
        self.assertEqual(trial["blank_false_recommend_rate"], "6.67%")
        self.assertEqual(trial["correct_total"], 76)

    def test_corrected_readouts(self):
        slips = corrected_sample_set()
        live = evaluate_edition(LIVE, slips)
        trial = evaluate_edition(TRIAL, slips)
        self.assertEqual(live["order_hit_rate"], "47.62%")
        self.assertEqual(live["blank_false_recommend_rate"], "0.00%")
        self.assertEqual(live["correct_total"], 69)
        self.assertEqual(trial["order_hit_rate"], "100.00%")
        self.assertEqual(trial["blank_false_recommend_rate"], "5.08%")
        self.assertEqual(trial["correct_total"], 77)

    def test_no_sample_category_is_marked(self):
        # 只有订条、没有空单：空单误荐率那一项注明没有样单。
        only_orders = [make_slip("N1", NORTH, QUERY_NORTH)]
        readout = evaluate_edition(LIVE, only_orders)
        self.assertEqual(readout["order_hit_rate"], "100.00%")
        self.assertEqual(readout["blank_false_recommend_rate"], "没有样单")
        self.assertIsNone(readout["blank_false_recommend_rate_value"])

        # 只有空单、没有订条：订条命中率那一项注明没有样单。
        only_blanks = [make_slip("B1", None, QUERY_OTHER)]
        readout = evaluate_edition(LIVE, only_blanks)
        self.assertEqual(readout["order_hit_rate"], "没有样单")
        self.assertIsNone(readout["order_hit_rate_value"])
        self.assertEqual(readout["blank_false_recommend_rate"], "0.00%")

    def test_report_states_selected_edition_and_both_readouts(self):
        report = rehearsal_report(original_sample_set(), LIVE)
        self.assertEqual(report["selected_edition"], LIVE)
        self.assertEqual(set(report["editions"]), {LIVE, TRIAL})
        self.assertEqual(report["selected_readout"]["edition"], LIVE)

    def test_percentile_nearest_rank(self):
        values = list(range(1, 101))
        self.assertEqual(percentile(values, 95), 95)
        self.assertEqual(percentile([5.0], 95), 5.0)
        self.assertEqual(percentile([], 95), 0.0)


class PolicyTests(unittest.TestCase):
    def test_live_chosen_because_zero_false_recommendation_promise(self):
        for slips in (original_sample_set(), corrected_sample_set()):
            chosen, decision = choose_edition(slips)
            self.assertEqual(chosen, LIVE)
            self.assertFalse(decision["editions"][TRIAL]["tolerable"])
            self.assertTrue(decision["editions"][LIVE]["tolerable"])


class ServiceCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="counter-tests-")
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "counter.sqlite3"
        self.service = CounterService(self.db)


class RehearseServiceTests(ServiceCase):
    def test_rehearse_produces_report_with_concurrent_p95_within_slo(self):
        run = self.service.rehearse("original", "run-original-1")
        self.assertEqual(run["status"], "staged")
        self.assertEqual(run["selected_edition"], LIVE)
        slo = run["report"]["latency_slo"]
        self.assertEqual(slo["workers"], 4)
        self.assertTrue(slo["within_slo"], msg=f"p95={slo['p95_ms']}ms")
        self.assertLessEqual(slo["p95_ms"], LATENCY_SLO_MS)
        # 80 张样单都被四位值班员处理。
        self.assertEqual(run["report"]["latency_ms"]["sample_total"], 80)

    def test_rehearse_idempotency_key_replays_same_receipt(self):
        first = self.service.rehearse("original", "run-1", idempotency_key="key-1")
        second = self.service.rehearse("original", "run-1", idempotency_key="key-1")
        self.assertFalse(first.get("replayed"))
        self.assertTrue(second["replayed"])
        self.assertEqual(second["run_id"], first["run_id"])

    def test_idempotency_key_rejects_different_content(self):
        self.service.rehearse("original", "run-1", idempotency_key="key-1")
        with self.assertRaises(CounterConflict):
            self.service.rehearse("corrected", "run-2", idempotency_key="key-1")

    def test_unknown_dataset_rejected(self):
        with self.assertRaises(CounterMissing):
            self.service.rehearse("nope", "run-x")


class ReleaseAndReceiptTests(ServiceCase):
    def _rehearse(self, version, run_id):
        return self.service.rehearse(version, run_id)

    def test_counter_defaults_to_live_before_any_release(self):
        self.assertEqual(self.service.live_edition(), LIVE)
        slip = make_slip("S1", SOUTH, QUERY_SOUTH)
        self.assertIsNone(self.service.serve_slip(slip)["first_item"])

    def test_stale_receipt_cannot_open_counter_and_live_still_served(self):
        self._rehearse("original", "run-old")
        # 版房还没放行，拿更正前的回单来开柜应当失效，柜台仍照在售版。
        verdict = self.service.open_counter_with_receipt("run-old")
        self.assertFalse(verdict["accepted_receipt"])
        self.assertEqual(verdict["counter_edition"], LIVE)
        self.assertEqual(self.service.live_edition(), LIVE)

    def test_release_promotes_receipt_and_counter_first_item_matches_edition(self):
        self._rehearse("corrected", "run-new")
        brief = self.service.release("run-new")
        self.assertEqual(brief["status"], "released")
        self.assertEqual(self.service.live_edition(), LIVE)  # 选用版本身就是在售版
        receipt = self.service.receipt("run-new")
        self.assertTrue(receipt["is_current"])

    def test_retry_release_does_not_reopen_edition_or_duplicate_audit(self):
        self._rehearse("corrected", "run-new")
        self.service.release("run-new")
        before = len(self.service.audit_trail())
        again = self.service.release("run-new")
        after = len(self.service.audit_trail())
        self.assertEqual(again["status"], "released")
        self.assertEqual(before, after, "重试放行不得重复开版/重复审计")

    def test_superseded_receipt_is_invalid_after_newer_release(self):
        self._rehearse("original", "run-old")
        self._rehearse("corrected", "run-new")
        self.service.release("run-old")
        self.service.release("run-new")
        old = self.service.receipt("run-old")
        new = self.service.receipt("run-new")
        self.assertFalse(old["is_current"])
        self.assertEqual(old["status"], "superseded")
        self.assertTrue(new["is_current"])
        # 旧回单开柜被拒，柜台仍对应当班代次。
        verdict = self.service.open_counter_with_receipt("run-old")
        self.assertFalse(verdict["accepted_receipt"])
        self.assertEqual(verdict["counter_edition"], new["selected_edition"])

    def test_receipt_and_readouts_survive_restart(self):
        self._rehearse("corrected", "run-new")
        self.service.release("run-new")
        # 用同一个数据库文件重新构造服务，模拟服务重启。
        restarted = CounterService(self.db)
        receipt = restarted.receipt("run-new")
        self.assertTrue(receipt["is_current"])
        self.assertEqual(restarted.live_edition(), LIVE)
        readout = receipt["report"]["editions"][LIVE]
        self.assertEqual(readout["order_hit_rate"], "47.62%")
        self.assertEqual(readout["blank_false_recommend_rate"], "0.00%")
        # 当班版接单行为保持一致。
        slip = make_slip("N1", NORTH, QUERY_NORTH)
        self.assertEqual(restarted.serve_slip(slip)["first_item"], NORTH)

    def test_release_unknown_run_raises(self):
        with self.assertRaises(CounterMissing):
            self.service.release("missing")


class ConcurrentCounterTests(ServiceCase):
    def test_four_workers_e2e_p95_under_50ms_and_first_item_matches_live(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        import time

        slips = original_sample_set()
        workers = 4
        gate = Barrier(workers)

        def handle(index):
            slip = slips[index]
            gate.wait(timeout=5)  # 四位值班员同时开闸
            start = time.perf_counter()
            answer = self.service.serve_slip(slip)  # 含 SQLite 当班版读取
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return index, answer, elapsed_ms

        indices = list(range(len(slips)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(handle, indices))

        timings = [item[2] for item in results]
        p95 = percentile(timings, 95)
        self.assertLessEqual(p95, LATENCY_SLO_MS)

        # 柜台实际首项必须与所选（在售）版相符：桥南条件一律不报栏名，北街报北街。
        for index, answer, _ in results:
            self.assertEqual(answer["edition"], LIVE)
            slip = slips[index]
            self.assertEqual(answer["first_item"], first_item(LIVE, slip))


if __name__ == "__main__":
    unittest.main()
