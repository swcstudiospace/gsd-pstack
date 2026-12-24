# Phase 65 context: Tornado edge and pool bridge (v15)

Goal: harden the HTTP edge and expose read-only pool/fabric/steering views:
`X-Request-Id`, JSON errors and 404, structure access log (path only),
`/ready` (unauthenticated, booleans only), bearer-gated Prometheus `/metrics`,
bridge subcommands (`pools`, `pool`, `workpool-plan`, `fabric`,
`fabric-brief`, `steer`, `steer-history`) and the Workpools UI panel.

## Evidence
- PR #98; `core_app/web.py`, `metrics.py`, `ops.py`, `bridge_pool.py`, static
  UI; live server + browser check; tests + mutants.
