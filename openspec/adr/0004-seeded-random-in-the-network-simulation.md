# Seeded `random.Random` in the network simulation; lint rule S311 allowed in that one file

The simulated card network refuses a share of chargebacks, and the specs require the same seed
to give the same refusals. `random.Random(seed)` is the standard way to get a repeatable
sequence; nothing in it guards a secret, so ruff's S311 ("not suitable for cryptographic
purposes") does not apply. The rule stays on everywhere else; `src/chargebacks/infrastructure/network.py`
carries one `# noqa: S311` at the generator.

## Considered Options

- A hash of seed and call number (sha256) turned into a fraction: no suppression, but less
  obvious code for the same result.
