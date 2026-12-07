# Benchmarks

`compare.py` runs identical strategies in Tearsheet and [backtrader](https://www.backtrader.com), checks that every daily account value matches, and reports the time each takes. Run it from the project root:

```sh
make benchmark
```

backtrader is installed only for this script and isn't part of the app. It is licensed under GPLv3.

Method and caveats: [decision 4](../docs/decisions/0004-strategy-report.md#benchmark-method).
