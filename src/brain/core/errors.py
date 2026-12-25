"""Stable errors. Exit codes: 1 user error, 2 failed check, 3 external failure, 4 state conflict."""


class BrainError(Exception):
    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 1, retryable: bool = False, untrusted_hint: bool = False):
        super().__init__(message)
        self.code, self.message, self.hint = f"BRAIN_E_{code}", message, hint
        self.exit_code, self.retryable, self.untrusted_hint = exit_code, retryable, untrusted_hint  # a hint can have words of a source

    def as_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "hint": self.hint, "retryable": self.retryable, **({"untrusted_fields": ["hint"]} if self.untrusted_hint else {})}}
