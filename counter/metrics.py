"""预演评分：订条命中率、空单误荐率，以及领班决策所需的完整回单读数。"""

from .domain import EDITIONS, first_item, is_blank, is_correct, is_false_recommend

# 百分数展示精度（百分点，保留两位小数）。
PERCENT_SCALE = 100.0
PERCENT_DIGITS = 2


def _percent(numerator, denominator):
    """返回 (百分数字符串, 原始比率)。分母为 0 时该类没有样单，返回 (None, None)。"""
    if denominator == 0:
        return None, None
    ratio = numerator / denominator
    return f"{round(ratio * PERCENT_SCALE, PERCENT_DIGITS):.2f}%", ratio


def evaluate_edition(edition, slips):
    """对单个版跑完整样单，返回逐单结果与汇总读数。"""
    if edition not in EDITIONS:
        raise ValueError(f"unknown edition: {edition!r}")

    ordered = [slip for slip in slips if not is_blank(slip)]
    blanks = [slip for slip in slips if is_blank(slip)]

    cases = []
    for slip in slips:
        offered = first_item(edition, slip)
        cases.append({
            "slip_id": slip["id"],
            "kind": "blank" if is_blank(slip) else "ordered",
            "wanted": slip["wanted"],
            "first_item": offered,
            "correct": is_correct(edition, slip),
            "false_recommend": is_false_recommend(edition, slip),
        })

    # 订条命中率：点名订一栏的人里，首项正好报对那一栏的比例。
    order_hits = sum(1 for case in cases if case["kind"] == "ordered" and case["correct"])
    order_total = len(ordered)
    hit_text, hit_ratio = _percent(order_hits, order_total)

    # 空单误荐率：空单里被报出任何一栏的比例。
    false_recs = sum(1 for case in cases if case["false_recommend"])
    blank_total = len(blanks)
    false_text, false_ratio = _percent(false_recs, blank_total)

    return {
        "edition": edition,
        "sample_total": len(slips),
        "order_slip_total": order_total,
        "order_hit_total": order_hits,
        "blank_total": blank_total,
        "blank_false_recommend_total": false_recs,
        "order_hit_rate": hit_text if hit_text is not None else "没有样单",
        "order_hit_rate_value": hit_ratio,
        "blank_false_recommend_rate": false_text if false_text is not None else "没有样单",
        "blank_false_recommend_rate_value": false_ratio,
        "correct_total": sum(1 for case in cases if case["correct"]),
        "cases": cases,
    }


def rehearsal_report(slips, selected_edition):
    """两个版都预演，并写清本班选用的版及该版的两项读数。"""
    if selected_edition not in EDITIONS:
        raise ValueError(f"unknown edition: {selected_edition!r}")
    editions = {edition: evaluate_edition(edition, slips) for edition in EDITIONS}
    return {
        "selected_edition": selected_edition,
        "sample_total": len(slips),
        "editions": editions,
        # 领班照回单上的选择开柜，柜台实际首项要与所选版相符，单独冗余一份便于核对。
        "selected_readout": editions[selected_edition],
    }
