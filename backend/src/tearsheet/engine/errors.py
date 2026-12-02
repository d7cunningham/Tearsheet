"""Errors raised by the engine."""


class EngineError(Exception):
    """Base class for backtest problems the user can act on."""


class StrategyError(EngineError):
    """The strategy is invalid or raised an exception. `line` is where, if known."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.line = line


class LookAheadError(StrategyError):
    """The strategy's past signals change when future data is removed."""


class LimitExceededError(EngineError):
    """The strategy ran for too long or used too much memory."""


class CancelledError(EngineError):
    """The run was stopped on request."""
