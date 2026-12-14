# Autotests start containers with `subprocess`; lint rule S603 allowed in `autotests/` only

The black-box autotests need a fresh container per set of input files, and some scenarios need a
container that refuses to start (its exit code and log lines are the result). The harness runs the
`docker` command through `subprocess` with an argument list built by the tests themselves, never from
outside input. ruff's S603 flags every such call, so it is ignored for `autotests/*` only
(`ruff.toml` per-file ignore); it stays on in `src/` and `tests/`.

## Considered Options

- Containers started by `make` before the tests, tests only speaking HTTP: no suppression, but the
  start-refusal scenarios and per-test files would need separate shell scripts.
