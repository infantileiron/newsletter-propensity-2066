"""柜台子系统的错误类型。"""


class CounterError(Exception):
    status = 400
    code = "invalid_request"

    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = details

    def body(self):
        result = {"error": self.code, "message": str(self)}
        if self.details is not None:
            result["details"] = self.details
        return result


class CounterConflict(CounterError):
    status = 409
    code = "conflict"


class CounterMissing(CounterError):
    status = 404
    code = "not_found"
