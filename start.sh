#!/usr/bin/env bash
set -e
echo "Building and starting ITGC Audit Engine..."
docker compose up -d --build

echo "Waiting for http://localhost:8000 ..."
for i in $(seq 1 30); do
  if curl -sf http://localhost:8000/api/schema >/dev/null 2>&1; then
    echo "Server is ready. Opening browser..."
    if command -v open >/dev/null 2>&1; then
      open "http://localhost:8000"
    elif command -v xdg-open >/dev/null 2>&1; then
      xdg-open "http://localhost:8000"
    else
      echo "Open http://localhost:8000 in your browser."
    fi
    exit 0
  fi
  sleep 1
done

echo "Server did not respond within 30s. Run 'docker compose logs' to inspect."
exit 1
