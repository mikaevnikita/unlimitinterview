# No health endpoints; the screen opens while complaints are processed

The operations screen comes up at once: the service loads and checks both files (a bad
file still stops it), then processes the complaints in a background thread while the pages already
show what has been processed and accept decisions. With nothing to wait for there is no
`/ready`, and `/health` is dropped as well: one local process, started by hand or by Docker
Compose, with no orchestrator polling it. The end of processing is visible as the `startup_done`
log line. Supersedes the health part of ADR 0003.

## Considered Options

- Keep `/health` (alive) and `/ready` (processing finished): already written, lets Compose and the
  autotests wait on HTTP; fewer endpoints were preferred.
- Process before opening the port (the first design): the screen would wait for all complaints.
