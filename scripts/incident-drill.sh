#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  down) docker compose exec -T directory touch /tmp/infra-watch-down ;;
  slow) docker compose exec -T directory rm -f /tmp/infra-watch-down; docker compose exec -T directory touch /tmp/infra-watch-slow ;;
  recover) docker compose exec -T directory rm -f /tmp/infra-watch-down /tmp/infra-watch-slow ;;
  *) echo "Usage: $0 {down|slow|recover}" >&2; exit 2 ;;
esac
echo "After two probes (~20 seconds), inspect http://localhost:8080 or docker compose logs monitor."
