"""Backtest engines, order execution and cost models.

The engine works only on data it is given. It must not import `tearsheet.data`,
`tearsheet.api` or any networking library; `tests/test_architecture.py` enforces this.
"""
