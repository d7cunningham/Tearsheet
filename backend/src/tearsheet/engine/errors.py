"""Errors raised by the engine."""


class EngineError(Exception):
    """Base class for backtest problems the user can act on."""


class StrategyError(EngineError):
    """The strategy is invalid or raised an exception."""


class LookAheadError(StrategyError):
    """The strategy's past signals change when future data is removed."""


class LimitExceededError(EngineError):
    """The strategy ran for too long or used too much memory."""
