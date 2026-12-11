"""试接样单集合：还原题目里 20 订条 + 60 空单的 80 张样单，以及补签更正版本。"""

from .domain import (
    NORTH,
    QUERY_NORTH,
    QUERY_OTHER,
    QUERY_SOUTH,
    SOUTH,
    make_slip,
)

# 试刊版会误荐的空单数量：与桥南订条填同样查询条件的那 4 张。
FALSE_BLANK_COUNT = 4


def original_sample_set():
    """更正前的 80 张样单。

    - 10 北街订条（点名北街，北街条件）。
    - 10 桥南订条（点名桥南，桥南条件）。
    - 60 空单：其中 4 张与桥南订条同条件（试刊版会误荐），其余安静。
    """
    slips = []
    for index in range(10):
        slips.append(make_slip(f"N{index + 1:02d}", NORTH, QUERY_NORTH))
    for index in range(10):
        slips.append(make_slip(f"S{index + 1:02d}", SOUTH, QUERY_SOUTH))
    # 4 张「桥南条件」空单：试刊版会把桥南报给它们。
    for index in range(FALSE_BLANK_COUNT):
        slips.append(make_slip(f"B{index + 1:02d}", None, QUERY_SOUTH))
    # 其余空单：普通条件，两版都不会报栏名。
    for index in range(60 - FALSE_BLANK_COUNT):
        slips.append(make_slip(f"B{index + 1 + FALSE_BLANK_COUNT:02d}", None, QUERY_OTHER))
    assert len(slips) == 80
    return slips


def corrected_sample_set():
    """交班前的更正版 80 张。

    一张原记为空单的桥南单补签了订条：取 B01（桥南条件空单之一）改为点名桥南。
    于是订条 20 -> 21，空单 60 -> 59；会被试刊版误荐的桥南条件空单 4 -> 3。
    """
    slips = original_sample_set()
    target = next(slip for slip in slips if slip["id"] == "B01")
    target["wanted"] = SOUTH
    return slips


def split_by_blank(slips):
    """拆成 (订条列表, 空单列表)，保持原顺序。"""
    ordered = [slip for slip in slips if slip["wanted"] is not None]
    blanks = [slip for slip in slips if slip["wanted"] is None]
    return ordered, blanks
