"""柜台专用的确定性 JSON 编解码，只依赖标准库。"""

import hashlib
import json


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":"))


def loads(raw):
    return json.loads(raw)


def fingerprint(value):
    return hashlib.sha256(dumps(value).encode("utf-8")).hexdigest()
