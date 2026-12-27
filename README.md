<p align="center"><img src="docs/banner.svg" alt="Dependency Doctor" width="100%"></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/License-MIT-2D9D78" alt="MIT license">
  <img src="https://img.shields.io/badge/Default-offline-1E668A" alt="Offline by default">
</p>

**Find out why a Python dependency set cannot satisfy your environment before installing or upgrading anything.** Dependency Doctor reads the requirements you already have and explains concrete problems using the metadata you already have.

## What you can do

| Situation | Dependency Doctor tells you |
|---|---|
| Two libraries need incompatible versions of a shared package | The exact conflicting requirements and their parent distributions |
| A package doesn't support your Python version | Which project or installed distribution Python restriction rejects your target |
| Running on a different OS or Python version | Which PEP 508 markers become active or inactive |
| An installed library violates a requirement | Which requirement and parent it fails |
| Preparing a CI check without internet | Reuse a JSON inventory and receive machine-readable output |

## Quick start

With Python 3.11+ and `packaging` already present (no dependency installation required for this command):

```bash
PYTHONPATH=src python -m dependency_doctor audit \
  -r examples/requirements.txt --inventory examples/inventory.json
```

This intentionally broken synthetic example diagnoses three errors:

```text
[ERROR] python-incompatible fastmath: fastmath 1.7 requires Python >=3.12; target is 3.11.8.
[ERROR] constraint-conflict vector-core: Ordered version bounds have no intersection.
  ↳ analysis-app 2.3: vector-core>=2
  ↳ viz-app 1.4: vector-core<2
[ERROR] installed-version-conflict vector-core: Installed 2.1 violates 1 active restriction(s).
  ↳ viz-app 1.4: vector-core<2
```

The evidence is explicit: upgrading `vector-core` alone cannot satisfy the mutually incompatible parents. Reconcile their constraints instead.

### Install the tool (optional)

```bash
python -m pip install .
dependency-doctor audit -r requirements.txt
```

This installs **Dependency Doctor only** and its declared dependency, Packaging. The audit itself never installs or changes any package. The repository is not claimed to be published on PyPI.

### More examples

```bash
# Snapshot local distribution metadata for a reproducible offline diagnosis.
dependency-doctor snapshot > inventory.json

# Inspect static PEP 621 dependencies and optional groups.
dependency-doctor audit --pyproject pyproject.toml --extra docs

# Use explicit constraints rather than following untrusted -c directives.
dependency-doctor audit -r requirements.txt -c constraints.txt --inventory inventory.json

# Model a target Python and platform (inventory remains the supplied metadata).
dependency-doctor audit -r requirements.txt --inventory inventory.json \
  --python 3.12.7 --marker sys_platform=linux --marker os_name=posix \
  --format json

# Inspect all installed package relationships, akin to a metadata audit.
dependency-doctor audit --all-installed

# Exit nonzero on warnings too; suitable for CI.
dependency-doctor audit -r requirements.txt --format json --strict
```

## How it works

```mermaid
flowchart LR
  A[Static requirements / PEP 621] --> C[PEP 508 parser]
  B[Installed metadata / JSON inventory] --> D[Dependency graph]
  C --> E[Environment & extra markers]
  E --> D
  D --> F[Check installed version and Python]
  D --> G[Conservative contradiction proof]
  F --> H[Evidence + next steps]
  G --> H
```

1. Parse static declarations with Python Packaging. No project is imported or built.
2. Normalize names and evaluate environment markers and requested extras.
3. Traverse installed/supplied Requires-Dist edges, with cycles and extras handled.
4. Compare actual inventory versions and Requires-Python to every active restriction.
5. Prove simple impossible pin/bound combinations where possible and report sources.

If a distribution or release is absent, the diagnosis remains conditional on the inventory. Dependency Doctor does not query package indexes, run pip, install user dependencies, execute build backends, use paid services, or claim to replace a complete resolver.

## Outputs & testing

Use `--format json` for structured findings, sources, active requirements and skipped markers, and `--strict` to fail on warnings as well as errors. See [the diagnostics reference](docs/diagnostics.md) for the schema and limitations.

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Status and limits

- Inputs: standard static PEP 508 requirements, PEP 621 dependencies/extras, constraints files, JSON metadata inventory.
- Wildcard and compatible-release constraints are evaluated against known installed versions. Only provable exact-pin or simple bound contradictions are classified as impossible.
- A cross-target marker audit does not verify wheel availability. Use a trusted resolver or package-index metadata when you need candidate selection.
- Input directives, dynamic build metadata, URLs, hashes, editable installs and indirect requirement includes are deliberately not executed or fetched. Explicitly supply additional static constraint files with `-c`.
- Local metadata snapshots may reveal package names or URLs. Redact confidential information before sharing.

Standards: [PEP 508](https://peps.python.org/pep-0508/), [PEP 440](https://peps.python.org/pep-0440/), [PEP 621](https://peps.python.org/pep-0621/), [Packaging documentation](https://packaging.pypa.io/). No private records or proprietary project data are included; examples are synthetic. Source code independently authored for this repository.

## Contributions welcome

Bring a tricky dependency fixture, propose an additional diagnostic, or improve error explanations. Please read [CONTRIBUTING.md](CONTRIBUTING.md). Released under the [MIT license](LICENSE).
