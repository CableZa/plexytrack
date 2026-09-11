# Runbook: web UI unresponsive / frozen

## Symptom
The web UI (`http://<host>:5030`) stops responding. Typically the login page
still loads but authenticated pages hang, and only `docker restart plexytrack`
recovers it.

## Why it happens
The app is served by waitress with a fixed worker-thread pool
(`--threads`, see `Dockerfile`). Some Plex operations — chiefly the full history
scan, which makes one `history()` round-trip per watched item — can take minutes.
If a slow or degraded Plex server makes several such requests pile up, every
worker thread gets pinned and new authenticated requests queue with no free
worker. Unauthenticated paths (`/`, `/login`) don't touch Plex, so they keep
responding, which makes the app look half-alive.

## Triage (in order)

1. **Confirm it's the app, not the client.** The UI is plain HTTP with no TLS —
   a browser forcing `https://` will hang with no server involvement. Test from
   the host:
   ```
   curl -s -o /dev/null -w '%{http_code} %{time_total}s\n' http://127.0.0.1:5030/
   ```
   `302` in <1s means the server is up; a hang or `000` means it's genuinely stuck.

2. **Check the logs for the early-warning signals** (added for exactly this):
   ```
   docker logs --tail 200 --timestamps plexytrack | grep -iE 'slow request|high request concurrency|scan was slow|scan took'
   ```
   - `High request concurrency: N requests in flight` → the worker pool is near
     saturation (the freeze precursor).
   - `Slow request: <METHOD> <PATH> took <N>s` → names the exact endpoint holding
     a worker; that path is the culprit.
   - `... scan was slow (<N>s)` / `scan took <N>s` → the Plex history scan is the
     load; Plex is likely degraded.

3. **Capture a live thread dump before restarting** (proves root cause):
   ```
   docker exec plexytrack sh -c 'pip install py-spy -q 2>/dev/null; py-spy dump --pid 1'
   ```
   Frozen workers parked in `get_owner_plex_history` / `history()` /
   `_build_plex_session` confirm Plex-call thread starvation.

4. **Check Plex health directly** — if Plex itself is slow/unreachable, that's the
   upstream cause:
   ```
   docker exec plexytrack sh -c 'python3 -c "import os,requests; print(requests.get(os.environ[\"PLEX_BASEURL\"]+\"/identity\", timeout=5).status_code)"'
   ```

## Recovery
```
docker restart plexytrack
```
This clears the pinned workers immediately. It does not fix the upstream cause —
if Plex is degraded the freeze can recur until Plex recovers.

## Prevention / tuning knobs (env vars, no code change)
- `PLEXAPI_PLEXAPI_TIMEOUT` (default `15`) — hard cap per Plex/plex.tv HTTP call,
  so one hung call can't pin a worker for the plexapi 30s default.
- `SLOW_REQUEST_WARN_SECONDS` (default `10`) — log a warning for any request that
  runs longer than this.
- `REQUEST_INFLIGHT_WARN` (default `12`) — warn once this many requests are in
  flight (≈75% of a 16-thread pool). Raise it if you increase `--threads`.
- `SLOW_SCAN_WARN_SECONDS` (default `120`) — warn when a history scan exceeds this.
- waitress `--threads` (in `Dockerfile`, currently `16`) — more headroom before a
  slow call can starve the pool.

## Design notes
- `/api/plex/history` runs its scan in a background thread (job-poll: returns `202`
  while running, the result once ready), so it never holds a worker for the scan.
- The hourly scheduled sync runs in its own APScheduler thread, not a waitress
  worker — but it shares the module-global Plex client, so a degraded Plex still
  shows up as slow scans in the logs.
- Longer term, the O(watched-items) `history()` loop in `plex_utils.py` could be
  batched into fewer calls to shorten the scan itself.
