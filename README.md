# InfraWatch

## New: Incident Investigation Lab

**[Try the interactive incident workbench (recorded evidence)](https://aymon2210.github.io/infra-watch/)** · [Measured incident report](https://aymon2210.github.io/infra-watch/evidence-report.html) · [Run the investigation yourself](incident-lab/README.md)

Run `cd incident-lab && python workbench.py` to launch the real interactive Python-backed workbench locally at http://127.0.0.1:4173/. It sends regular real probes and fault controls alter the actual isolated processes and database. The public GitHub Pages workbench clearly labels its controls as recorded evidence, since Pages cannot host the Python server.

A synthetic telecom activation gateway calls a subscriber registry that writes to SQLite. Three controlled failure drills execute actual local HTTP/TCP connections, induce a real transaction lock, and record correlated logs. The public case viewer replays the measured output of one local run, not live production data. Run the script and tests to verify the results yourself. 

---

## Original uptime-monitoring lab

**Corporate IT reliability and incident-response lab**

An operations console for monitoring internal workplace systems, distinguishing network connectivity from application health, recording latency and availability, and following incidents through recovery.

**[Open the original interactive simulation](https://aymon2210.github.io/infra-watch/simulation.html)** · [Automated checks](https://github.com/Aymon2210/infra-watch/actions)

The live demo is a browser-only simulation. The local monitoring stack runs separately.

## What it does

- Monitors three local HTTP/TCP endpoints: an employee directory, support portal and directory network path.
- Detects elevated latency and outages with consecutive-sample thresholds, consolidating failures into incident episodes.
- Stores check history and incident state in SQLite; exposes a read-only JSON API and CSV export.
- Provides a responsive service inventory, availability history, latency metrics, incident timeline, sample-based reliability objectives, triage runbook and exportable shift handover.
- Includes an interactive browser-only simulation (`simulation.html`) with outage, latency and recovery controls.
- Includes Docker Compose, repeatable incident drills, automated tests and a CI workflow.
- Maps configured service dependencies, presents CPU/memory/disk telemetry, and generates evidence-based diagnostic hypotheses.
- Includes a session-local alert acknowledgement inbox, simulated guided recovery and downloadable incident reviews.
- Optional HTTPS webhook bridge for Slack-compatible notifications; dry run by default.

## Architecture

```mermaid
flowchart LR
 A[Python scheduler] --> B[HTTP probes]
 A --> C[TCP probe]
 B --> D[SQLite history & state]
 C --> D
 D --> E[Read-only API]
 E --> F[Operations dashboard]
 G[CI workflow] --> A
```

A successful TCP connection does not guarantee a healthy application. The failure drill makes that distinction visible: the directory can return HTTP 503 while its network path remains operational.

## Quick start

Open `simulation.html` directly in a browser for the interactive synthetic demo. No server or account needed.

For real local monitoring, use Docker Compose:

```sh
docker compose up -d --build
docker compose ps
```

Open http://localhost:8080. Give the monitor about 20 seconds to establish state.

```sh
bash scripts/incident-drill.sh slow
bash scripts/incident-drill.sh down
bash scripts/incident-drill.sh recover
docker compose logs monitor
docker compose down
```

Wait approximately two probe intervals between drill steps. Add `-v` to the final command only if you want to delete history.

### Python-only setup

Python 3.12; no third-party modules required. Run in three terminals:

```sh
python demo_service.py --port 8001
```
```sh
python demo_service.py --port 8002
```
```sh
python monitor.py
```

Stop/restart a service for a connectivity failure. Use unique FAILURE_FLAG and SLOW_FLAG environment variables for separate per-service fault drills.

## Verification

```sh
python -m unittest discover -s tests -v
python tests/smoke.py
node --check dashboard.js
node --test tests/dashboard.test.js
```

The smoke test launches real local services and checks HTTP degradation, HTTP failure with TCP available, incident escalation and recovery, API, assets and CSV. CI tests and builds containers; the initial GitHub Actions run passed. It does not deploy a production service.

## Monitoring freshness

The status API exposes freshness separately from endpoint state. A sample is stale after the larger of 15 seconds or three configured probe intervals. An awaiting or stale sample is not an endpoint outage; verify monitoring before diagnosing the service. The browser demo distinguishes TCP connection failure from HTTP 503.

## Alert bridge and telemetry

Run `python scripts/alert_bridge.py --once` with the monitor running to preview notifications. Opt-in delivery requires an HTTPS `INFRAWATCH_WEBHOOK_URL` and `--deliver`; the bridge may initially report retained incident history. Delivery state is stored locally. Live delivery has not been tested. Resource measurements represent the monitor environment, not each target service; CPU requires two samples. Guided recovery only changes the synthetic browser demo.

## Design choices and limitations

Availability represents successful checks / sampled checks, not a time-weighted SLA. P95 uses successful responses only; TCP connection time and HTTP response time are separate signals. History retains the latest 1,000 checks per service. The current design uses up to eight concurrent probes and serializes writes into one local SQLite database. A production version would require authentication, HTTPS, alert routing, target allowlisting, more robust scheduling and deployment controls. Do not expose this unauthenticated lab to the public internet.

This is a simulated, educational project, not Rakuten software or production engineering experience. The implementation was developed with coding-assistant support; the accompanying learning guide is intended for hands-on experimentation and personal contributions.

- [Operations runbook](docs/runbook.md)
- [Learning walkthrough](docs/learning-walkthrough.md)
- [Verification](docs/verification.md)
