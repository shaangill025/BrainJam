"""Stable errors. Exit codes: 1 user error, 2 failed check, 3 external failure, 4 state conflict."""


class BrainError(Exception):
    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 1, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.hint = f"BRAIN_E_{code}", message, hint
        self.exit_code, self.retryable = exit_code, retryable

    def as_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "hint": self.hint, "retryable": self.retryable}}
