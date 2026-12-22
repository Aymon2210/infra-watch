# Verification

Run `python -m unittest discover -s tests -v` for unit coverage and `python tests/smoke.py` for a local end-to-end fault drill. The GitHub Actions configuration additionally builds the Compose stack and waits for operational service states. Its remote execution must be verified separately in the repository Actions tab.

The browser simulation runs separately from the backend and uses synthetic history. It is not evidence of a live deployment. A production rollout is out of scope.
