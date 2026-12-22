# Incident response runbook

## Triage
1. Confirm scope: one application, multiple applications or network path?
2. Compare HTTP status, TCP connectivity, latest timestamp and P95 latency.
3. Check monitor logs and inspect the simulated service logs.
4. If TCP is healthy but HTTP returns 503, investigate the application before blaming the network.
5. If latency increases while HTTP succeeds, investigate processing delays and downstream dependencies.
6. Restore the controlled failure flag and observe two successful probes.
7. Confirm incident closure, record evidence, and identify prevention work.

## Drill acceptance criteria
- Two consecutive adverse observations change service state.
- One incident is opened for degraded/down transitions in the same episode.
- TCP remains healthy while the HTTP application returns 503.
- Two consecutive operational observations close the incident.
- CSV and timeline preserve evidence.

## Production follow-up
Escalate to the responsible service team, use approved change processes, avoid restarting shared systems without authorization, and document customer impact and recovery evidence.
