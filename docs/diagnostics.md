# Diagnostics reference

| Code | Severity | Meaning |
|---|---|---|
| constraint-conflict | error | Exact pins or ordered bounds proved incompatible. |
| installed-version-conflict | error | Inventory version violates an active restriction. |
| missing-package | error | Required package absent from inventory (not an index availability statement). |
| python-incompatible | error | Selected package's Requires-Python excludes the target. |
| project-python-incompatible | error | Static project's own requires-python excludes the target. |
| malformed-requirement | error | Input fails PEP 508 parsing. |
| ambiguous-inventory | error | Two metadata records normalize to the same package name. |
| incomplete-continuation | error | Requirements file ended with a continuation. |
| direct-reference-unverified | warning | Direct-reference artifact identity or integrity not checked. |
| unsupported-directive | warning | Pip instruction or hash flag intentionally skipped. |
| dynamic-metadata | warning | Build-derived dependencies were not executed or evaluated. |
| unknown-extra | warning | Requested named PEP 621 extra was not found. |
| unknown-marker | warning | Marker could not be evaluated against supplied context. |
| invalid-python-metadata | warning | Requires-Python is not a valid interpreted specifier. |
| invalid-installed-version | warning | Version is not PEP 440 compliant. |
| unreadable-metadata | warning | Distribution metadata could not be read. |
| cross-target-audit | info | Target differs from inventory; availability isn't checked. |

Exit status 0: no errors (and no warnings with `--strict`). Status 1: issues found under that rule. Status 2: command/input error.

## JSON inventory

The fixture format is an object with `environment` (optional mapping of PEP 508 marker values) and `distributions` (array). Each distribution has `name`, `version`, optional `requires_python` and optional array `requires_dist`. Example:

```json
{"environment":{"python_full_version":"3.11.8","sys_platform":"linux"},
 "distributions":[{"name":"example","version":"1.2","requires_python":">=3.10",
                   "requires_dist":["another>=1; python_version < '3.13'"]}]}
```

Snapshots enumerate metadata only and are potentially sensitive. Don't publish inventories containing private names, versions or URLs. Edit the metadata in a fixture to model a candidate environment, then rerun `audit`. This does not prove the candidate exists on an index.

## What is not inferred

- Unknown versions cannot establish whether an alternative release solves a conflict.
- Some wildcard, compatible-release, pre-release and exclusion combinations are not proven contradictory. An installed version may still fail their constraints.
- A target marker override evaluates supplied metadata; it cannot establish that wheels exist for the target platform.
- Direct references, hashes, includes, build isolation, editable installs, lockfile formats and nonstandard flags are not resolved or executed.
