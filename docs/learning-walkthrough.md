# Hands-on practice and interview preparation

## Step 1 — Understand the application
Read monitor.py. Identify probe(), record(), snapshot(), and monitor_loop().
Explain what happens when the directory returns HTTP 503 instead of 200.
Run the automated tests and smoke test. Modify one test to verify a second recovery.

## Step 2 — Operate the lab yourself
Run the Docker Compose commands in README. Inspect containers with docker compose ps and logs.
Trigger a controlled failure, observe the warning, recover, and compare the dashboard.
Record the exact commands, timestamps, observations, and any difficulties in your own notes.
If Docker is unavailable, run the Python-only version and stop/restart a demo service.

## Step 3 — Make a personal contribution
Pick one improvement: add a DNS probe, customize the triage runbook, or add notification deduplication.
Write it yourself with assistance as needed. Add a test. Commit with a meaningful message.
Do not claim the implementation or tests were independently authored when AI assistance was used.

## Step 4 — Understand the workflow
Read .github/workflows/ci.yml. It tests Python, builds the images, runs the services, checks the status API and cleans up.
A green CI run is not the same as a live production deployment.
Review the Actions tab once published.

## Common interview questions
- What is an HTTP health check? A request to an endpoint whose response provides a basic availability signal.
- Why can HTTP 200 be misleading? A shallow health endpoint may pass while a downstream dependency is failing.
- What does a container isolate? A running process and its filesystem/network environment; it shares the host kernel.
- Why a persistent volume? To preserve SQLite history across container recreation.
- Why run as non-root? It reduces unnecessary privileges within the container.
- What is the difference between CI and CD? CI integrates and verifies code; delivery/deployment adds release stages.
- How would you prevent noisy alerts? Consecutive failure thresholds, recovery thresholds, deduplication, and routing.
- Why use SQLite? Simple local persistence without a separate database service; for many writers or distributed instances, choose another approach.
- What did you personally do? Describe exactly what you actually ran, observed, modified, and understood. Explain how AI helped.
