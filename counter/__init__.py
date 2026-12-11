"""街线短报·代订柜台子系统。

独立于 app/ 的通用发布服务，拥有自己的 SQLite 库与领域规则：
两版开班、预演回单、订条命中率 / 空单误荐率、回单失效与并发延迟 SLO。
"""

from .domain import LIVE, TRIAL
from .service import CounterService

__all__ = ["CounterService", "LIVE", "TRIAL"]
