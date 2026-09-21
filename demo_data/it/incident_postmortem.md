# Incident Postmortem: auth-api latency spike (2026-09-17)

## Summary
Between 09:40 and 11:15 IST the auth-api p95 latency rose from ~210 ms to 640 ms
and error volume increased roughly six-fold. Logins were degraded for 95 minutes.

## Root cause
A schema migration added an unindexed column to the sessions table. Session
lookups fell back to full table scans once traffic peaked.

## Action items
| Item | Owner | Due |
|------|-------|-----|
| Add index on sessions.device_id | R. Iyer | 2026-09-24 |
| Add migration review step to release checklist | S. Menon | 2026-09-30 |
| Alert when p95 latency > 400 ms for 5 minutes | K. Das | 2026-09-26 |
