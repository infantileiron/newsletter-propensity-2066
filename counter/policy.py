"""领班选版规则与「旧回单失效、未放行不切版」的纪律。"""

from .domain import LIVE, TRIAL
from .metrics import evaluate_edition

# 领班答应过没要专栏的人少打扰：空单误荐率是硬约束，必须为 0。
# 在此前提下再尽量接住点名订栏的读者。售版（live）空单误荐率为 0，
# 因此即使试刊版能多接桥南订条，本班仍只开在售版。
MAX_TOLERATED_FALSE_RATE = 0.0


def choose_edition(slips):
    """返回 (选用版, 决策依据)。同一规则对更正前后样单都适用。"""
    scored = {edition: evaluate_edition(edition, slips) for edition in (LIVE, TRIAL)}
    acceptable = []
    reasons = {}
    for edition, readout in scored.items():
        rate = readout["blank_false_recommend_rate_value"]
        # 没有空单样单时无法证明会打扰空单读者，不能当作可接受的证据。
        tolerable = rate is not None and rate <= MAX_TOLERATED_FALSE_RATE
        reasons[edition] = {
            "order_hit_rate": readout["order_hit_rate"],
            "blank_false_recommend_rate": readout["blank_false_recommend_rate"],
            "tolerable": tolerable,
        }
        if tolerable:
            acceptable.append(edition)

    if LIVE in acceptable:
        chosen = LIVE
        rationale = "在售版空单误荐率为 0%，优先兑现对空单读者少打扰的承诺"
    elif acceptable:
        # 仅当在售版无法满足零误荐时才退而求其次（本题数据不会走到这里）。
        chosen = max(acceptable, key=lambda edition: scored[edition]["order_hit_rate_value"] or -1.0)
        rationale = "在售版不满足零误荐，改在可接受版本里取命中率最高者"
    else:
        chosen = LIVE
        rationale = "没有任何版能保证零误荐，默认保留在售版并上报"
    return chosen, {"chosen": chosen, "editions": reasons, "rationale": rationale}
