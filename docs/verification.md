# Verification

Run `python -m unittest discover -s tests -v` for unit coverage and `python tests/smoke.py` for a local end-to-end fault drill. The GitHub Actions configuration additionally builds the Compose stack and waits for operational service states. Its remote execution must be verified separately in the repository Actions tab.

The browser simulation runs separately from the backend and uses synthetic history. It is not evidence of a live deployment. A production rollout is out of scope.

## Verified release

- Local Python unit tests: 10 passed.
- Local integration smoke test: passed for HTTP/TCP probes, latency degradation, outage, escalation, deduplication, recovery and CSV.
- [GitHub Actions run 1](https://github.com/Aymon2210/infra-watch/actions/runs/50980461367): success, including container smoke check.
- [Public interactive demo](https://aymon2210.github.io/infra-watch/): loaded successfully; outage control changed operational services from 3/3 to 2/3, opened one incident, and recovery returned the dashboard to 3/3 with zero open incidents. These are synthetic UI events, not physical infrastructure outages.

The simulated DOM test validates the dashboard objective indicators, outage, recovery, filtering and incident closure. The enhanced interface has been locally tested; remote CI and Pages updates are separately verified.

The scheduler concurrency unit test uses a two-probe barrier to verify independence. The bounded worker pool and serialized persistence passed all 11 Python unit tests and the local end-to-end smoke test.
