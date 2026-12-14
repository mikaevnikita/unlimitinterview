# State in memory, one process, one lock

All complaints, decisions and chargebacks live in an in-memory store inside one service
process; the files are read once at start-up and a restart begins from a clean state (owner's
choice, 2026-12-14). "First decision wins" and "chargebacks never exceed the remaining amount"
are guaranteed by one `threading.Lock` inside the store: a decision reads the complaint and the
payment's chargeback total, calls the simulated network and records the result while holding
it. The store sits behind an application port, so moving to a database replaces it with a
repository whose transaction and row locks take the lock's place.

## Considered Options

- A database now (PostgreSQL in Docker): decisions survive restarts, several instances
  possible; rejected for this change — more infrastructure than the task needs.
- Optimistic checks without a lock: two requests can both pass the check; rejected.

## Consequences

- Only one instance may run; scaling out needs the database first.
- The lock is held during the (in-process, instant) simulated network call. With a real
  network the decision must reserve the amount first and call the network outside the lock.
- A restart with a file that still holds old complaints charges them back again (known
  limitation, proposal → Not needed).
