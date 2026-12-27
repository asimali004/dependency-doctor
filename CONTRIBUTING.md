# Contributing

A good contribution includes a minimal reproducible example, tests, and a note explaining which metadata is trusted. Please report bugs with synthetic or redacted requirements and inventories; do not share private package URLs, credentials, or proprietary dependency names.

1. Clone the repository into a dedicated development environment.
2. Install this package with `python -m pip install -e .` if desired, or use `PYTHONPATH=src` with Packaging already installed.
3. Run `PYTHONPATH=src python -m unittest discover -s tests -v`.
4. Add tests for every new diagnostic, including a counterexample to avoid false conflict assertions.
5. Submit a pull request. Keep the default path read-only and offline.

New project-file formats must be parsed statically without executing build scripts.
