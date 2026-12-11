"""街线短报·代订柜台：两版开班、预演回单与命中率/误荐率领域规则。

术语对照（题目隐喻 -> 领域对象）：
- 订条：读者交来的样单，``wanted`` 为读者点名要的专栏；``None`` 表示空单（明确没要专栏）。
- 版（edition）：柜台采用的一套接单规则。本班只开一个版。
    * ``live`` 在售版：只接北街，桥南未开售；空单一律不报栏名。
    * ``trial`` 试刊版：开放桥南，桥南订条也能接成；但与桥南订条同条件的空单会收到桥南推荐。
- 首项：柜台给一张单子返回的第一个栏名（``first_item``），``None`` 表示不报栏名。
- 接对：订条的首项正好等于读者点名栏；空单不报栏名也算接对。
"""

# 两个可开的版
LIVE = "live"
TRIAL = "trial"
EDITIONS = (LIVE, TRIAL)

# 两个地方专栏（栏名）
NORTH = "north-street"
SOUTH = "bridge-south"
COLUMNS = (NORTH, SOUTH)

# 查询条件：桥南订条与那几张会被试刊版误荐的空单填写同样的条件。
QUERY_SOUTH = "bridge-south-interest"
QUERY_NORTH = "north-street-interest"
QUERY_OTHER = "general"


def make_slip(slip_id, wanted, query=QUERY_OTHER):
    """构造一张样单。

    ``wanted`` 为栏名字符串表示点名订该栏；为 ``None`` 表示空单（读者明确没要专栏）。
    柜台在线接单时读不到 ``wanted``（空单原意要到试接结束才拿得到），它只用于离线预演评分。
    """
    if wanted is not None and wanted not in COLUMNS:
        raise ValueError(f"unknown column: {wanted!r}")
    return {"id": slip_id, "wanted": wanted, "query": query}


def is_blank(slip):
    return slip["wanted"] is None


def first_item(edition, slip):
    """柜台在指定版下对一张单子实际给出的首项。

    订条命中规则只看查询条件与该版是否已开售该栏，不读取读者的 ``wanted``，
    以保证「空单与桥南订条同条件时，试刊版会同样报出桥南」这一行为。
    """
    if edition not in EDITIONS:
        raise ValueError(f"unknown edition: {edition!r}")
    query = slip["query"]

    # 北街在两个版都在售。
    if query == QUERY_NORTH:
        return NORTH
    # 桥南只有试刊版开放；在售版对桥南条件接不成（不报栏名）。
    if query == QUERY_SOUTH:
        return SOUTH if edition == TRIAL else None
    # 其它条件不匹配任何专栏，两版都不报栏名（空单因此保持安静）。
    return None


def is_correct(edition, slip):
    """一张单子在该版下是否接对。"""
    offered = first_item(edition, slip)
    if is_blank(slip):
        # 空单：不报任何一栏才算接对。
        return offered is None
    # 订条：第一项就报对栏名才算接对。
    return offered == slip["wanted"]


def is_false_recommend(edition, slip):
    """空单是否被误荐（报出了任何一栏）。订条不参与空单误荐统计。"""
    return is_blank(slip) and first_item(edition, slip) is not None
