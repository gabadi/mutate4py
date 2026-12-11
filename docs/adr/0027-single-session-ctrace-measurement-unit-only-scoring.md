# One single-session ctrace Measurement per run; code mutation scores with unit tests only

A scored run gets its Coverage gate, its Baseline and its Test map from one pytest session under the `ctrace` core of coverage.py.

## Considered Options

- **The `sysmon` core.** On the 2,087 function-body lines of this repo, its line map agrees with a per-test reference on 122 lines, against 1,982 for `ctrace`, because it drops each context after the first that reaches a line.
  - 2026-12-11: no longer rejected on Python 3.14 and later. The Measurement re-arms the line events at each context switch and records the `__annotate__` lines that coverage.py skips, and then its line map equals the `ctrace` one. Before 3.14 it stays on `ctrace`.
- **Shard the Measurement.** It is not necessary when only unit tests score, and it adds empty-shard and collection-mismatch failures.
- **Deprecated aliases for the removed coverage, selection and test-context flags.** A removed flag is refused with exit 2 and a message that names it.
- **`python -m pytest` with the project's coverage config.** Coverage would start after pytest, the conftests, the plugins and the `mutate4py` package are imported, so their import-time lines are not measured.
