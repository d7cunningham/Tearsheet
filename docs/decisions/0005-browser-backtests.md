# 5. Running strategies from the browser

Status: accepted, 2026-12-02

## Decisions

**Strategies stay ordinary files.** The editor reads and writes `strategies/`, so the same file works in the browser, another editor, the command line and git. Each save names the version it was based on and is refused if the file has changed since, so neither copy is lost silently.

**Other websites can't use the API.** It runs Python code and has no login. Any page open in the browser can send requests to `localhost`, so without protection a malicious one could run code on this computer. Two checks stop that. Requests must be addressed to `localhost`, which defeats domains that are pointed at this machine. Requests that change anything must carry an `X-Tearsheet` header, which browsers only let a page send to its own site. Publishing the app would still need real logins and stronger isolation.

**Work runs in background jobs that the page polls.** Jobs are kept in memory and their results are saved as reports. A restart loses only what was still running. A job queue such as Celery would add a service to run and solve problems a single user doesn't have.

**The command line and the web app share one code path** (`backtests.py`), so the holdout and the data warnings can't be skipped by using one rather than the other.

**Monaco loads only Python and the features the editor needs,** and only on the editor page. It is about 880 KB compressed, six times the rest of the app.

## Known limitations

- Strategy code can still read files and use the network. Only run code you trust.
- Autocomplete covers the strategy API, not pandas or your own code.
- A strategy can't be renamed in the browser. Use the folder.
- Deleting is permanent. There is no bin, though git can restore committed strategies.
- Unsaved code is kept until the browser tab is closed.
