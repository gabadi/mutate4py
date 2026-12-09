# Module size has one flat cap per axis, with no exemption table

Each measured file must fit a flat cap on physical lines and a flat cap on top-level definitions: 400 lines and 25 definitions for `src/`, and 1000 lines and 100 definitions for `tests/` and `acceptance/steps/`. `tests/test_module_size_guard.py` enforces both caps. A file that grows past its cap is shrunk, not exempted.

## Considered Options

- **A Ruff or Pylint file-length rule.** Ruff has none and has declined to add one, Pylint's `too-many-lines` is out of scope for the formatter, and no linter counts top-level definitions.
- **A per-file exemption table.** An earlier per-file ratchet (issue #38) made raising a committed number the cheapest green move, so files grew past the caps.
