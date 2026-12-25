# InfraWatch — Incident Investigation Lab

A reproducible local telecommunications-themed reliability exercise. The system is **not a real operator provisioning system**. It executes genuine HTTP requests, actual TCP connections and SQLite writes for a synthetic subscriber. The case viewer is a static replay of measured evidence, not a live production dashboard.

## Run the live workbench

From this folder, run:

```sh
python workbench.py
```

Open http://127.0.0.1:4173/ in your browser. It launches the two isolated service processes, sends a genuine synthetic activation probe every two seconds, and shows their actual HTTP/TCP results, correlated logs and independent SQLite write verification. Inject one fault, press Investigate, restore, then export the incident evidence. The local server binds only to loopback and only accepts allowlisted actions using a random session token. Stop with Ctrl+C. Do not expose this unauthenticated lab to the public internet.

The [public workbench](https://aymon2210.github.io/infra-watch/) is an explicitly marked **recorded evidence replay** because GitHub Pages cannot execute Python. It uses real previously measured results, not live processes. [Original measured report](https://aymon2210.github.io/infra-watch/evidence-report.html).

Run `python -m unittest -v test_workbench` to exercise the HTTP control API from a separate client, including the invalid-token and overlapping-fault protections.

## Run it yourself

Requires Python 3.12; no third-party dependencies. From this folder:

```bash
python investigate.py --output evidence-local.json
python -m unittest -v test_lab
```

Both service processes use loopback-only addresses and ephemeral ports. The investigator owns and cleans up those processes and a temporary database. No external endpoint is called. The subscription identifier is synthetic and no customer data is used.

With Docker (optional):
```bash
docker compose run --rm investigation
docker compose run --rm investigation python -m unittest -v test_lab
docker compose run --rm investigation cat /evidence/evidence.json
docker compose down -v
```
The container runs both API processes in one isolated network namespace with the SQLite database file. It is a portable single-host lab, not a production multi-host or Kubernetes deployment. No ports are exposed. The final command removes the test evidence volume.

## Understand the design

```mermaid
flowchart LR
  I[Investigator] -->|TCP and HTTP| G[Activation gateway]
  I -->|TCP and process-alive HTTP| R[Subscriber registry]
  G -->|HTTP /register + request ID| R
  R -->|INSERT OR IGNORE| DB[(SQLite)]
  G --> GL[Gateway event log]
  R --> RL[Registry event log]
  GL --> I
  RL --> I
  I --> E[Measured incident evidence JSON]
```

- `service.py`: gateway receives a fake activation request; registry commits it into SQLite. Each writes structured events with the same request ID.
- `investigate.py`: launches the services, executes probes, injects a controlled failure, classifies observed signals, repairs, verifies a successful database write, and exports evidence.
- `test_lab.py`: tests the full lifecycle and verifies that insufficient evidence never becomes an invented diagnosis.
- `evidence.json`: one actual local run, not a benchmark. Run again to see your own measured timings.
- The public case viewer reads this JSON. It does not send requests to networks or create the faults itself.

### Three drills

| Fault controlled by operator | Actual symptom | Evidence | Recovery |
|---|---|---|---|
| Stop registry process | gateway 503, registry TCP fails | gateway log confirms downstream connectivity error | start registry |
| Hold SQLite write transaction | gateway 503, registry TCP and /health succeed | correlated registry log shows database lock | release transaction |
| Add registry processing delay | successful but slow HTTP activation | registry timing span accounts for most latency | remove controlled delay |

The last drill is a deliberately induced processing delay, not proof of CPU saturation or a slow database. In normal operations, a span localizes latency; further metrics are required to explain it. The diagnosis function never reads the fault switch or scenario name.

## Explain it in an interview

1. Why does a successful TCP connection not imply a working application?
2. How does a request ID correlate logs across two services?
3. Why can SQLite return a lock error when another connection holds a write transaction?
4. What distinguishes a measured observation from a suspected cause?
5. What is counted as recovery? A successful HTTP response **and** a persisted activation record.
6. What is missing for a real production deployment? Authentication, TLS, separate network paths, concurrent load, continuous monitoring, metrics and distributed tracing, alert routing, redundancy, SLOs, access-controlled remediation.

Hands-on learning: run it, inspect the JSON, predict each diagnosis before reading it, change the slow-request threshold, rerun the tests and explain the change. Do not present coding-assistant implementation as independent professional experience.

## References and next improvements

- [OpenTelemetry Demo failure scenarios](https://opentelemetry.io/docs/demo/feature-flags/)
- [Google SRE: monitoring distributed systems](https://sre.google/sre-book/monitoring-distributed-systems/)
- [Prometheus Blackbox Exporter](https://github.com/prometheus/blackbox_exporter)

Future work: instrument the four golden signals (latency, traffic, errors, saturation), expose metrics to Prometheus and correlate proper OpenTelemetry spans. This iteration intentionally uses simple JSON logs and a controlled local lab first.
