#!/bin/sh
# Scheduled PostgreSQL backups (RNF-09). One archive at start, then every BACKUP_INTERVAL_HOURS.
# Each archive gets a manifest compatible with `python scripts/backup.py verify|drill`.
set -eu
interval_hours="${BACKUP_INTERVAL_HOURS:-24}"
keep_days="${BACKUP_KEEP_DAYS:-14}"
mkdir -p /backups
umask 077

while true; do
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  file="/backups/agentflow-${stamp}.dump"
  if pg_dump -h db -U agentflow -d agentflow --format=custom --no-owner --no-privileges -f "${file}.partial"; then
    mv "${file}.partial" "${file}"
    sha="$(sha256sum "${file}" | cut -d ' ' -f 1)"
    counts="$(psql -h db -U agentflow -d agentflow -At -F , -c \
      "SELECT (SELECT count(*) FROM workflows),(SELECT count(*) FROM versions),(SELECT count(*) FROM runs),(SELECT count(*) FROM run_events)")"
    workflows="$(echo "${counts}" | cut -d , -f 1)"
    versions="$(echo "${counts}" | cut -d , -f 2)"
    runs="$(echo "${counts}" | cut -d , -f 3)"
    events="$(echo "${counts}" | cut -d , -f 4)"
    printf '{"created_at": "%s", "sha256": "%s", "counts": {"workflows": %s, "versions": %s, "runs": %s, "run_events": %s}}\n' \
      "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${sha}" "${workflows}" "${versions}" "${runs}" "${events}" > "${file}.json"
    echo "backup_ready file=$(basename "${file}") sha256=${sha} runs=${runs}"
  else
    rm -f "${file}.partial"
    echo "backup_failed stamp=${stamp}" >&2
  fi
  # Retention of archives. Never removes the newest one.
  find /backups -maxdepth 1 -name 'agentflow-*.dump*' -mtime "+${keep_days}" \
    ! -name "$(basename "${file}")*" -type f -delete
  sleep "$((interval_hours * 3600))"
done
