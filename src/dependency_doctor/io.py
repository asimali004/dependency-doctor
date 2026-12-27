"""Readers for static dependency files and metadata-only inventories."""
from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path
import re
import tomllib

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion

from .core import Distribution, Issue, Observation


def read_requirements(path: Path) -> tuple[list[Observation], list[Issue]]:
    observations: list[Observation] = []
    findings: list[Issue] = []
    buffered = ""
    start = 1
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        # Only comments starting on whitespace; URL fragments stay intact.
        clean = re.sub(r"(^|\s+)#.*$", "", line).strip()
        if not buffered:
            start = number
        if clean.endswith("\\"):
            buffered += clean[:-1] + " "
            continue
        line = (buffered + clean).strip()
        buffered = ""
        if not line:
            continue
        source = f"{path.name}:{start}"
        # Deliberately never follow paths or read untrusted requirement flags.
        if line.startswith("-") or re.search(r"\s--(?:hash|config-settings)\b", line):
            findings.append(Issue("warning", "unsupported-directive", "",
                f"Skipped requirements directive: {line}", [source],
                "Supply referenced requirement/constraint files explicitly; URLs and pip flags are never executed."))
            continue
        observations.append(Observation(line, source))
    if buffered:
        findings.append(Issue("error", "incomplete-continuation", "",
                              "Unfinished line continuation.", [f"{path.name}:{start}"]))
    return observations, findings


def read_pyproject(path: Path, extras: list[str], *, target_python: str | None = None) -> tuple[list[Observation], list[Issue]]:
    with path.open("rb") as fp:
        obj = tomllib.load(fp)
    project = obj.get("project", {})
    obs: list[Observation] = []
    issues: list[Issue] = []
    if "dependencies" in project.get("dynamic", []):
        issues.append(Issue("warning", "dynamic-metadata", "",
            "Dynamic project dependencies cannot be read without executing a build.",
            [path.name], "Provide an explicit requirements file or static PEP 621 dependencies."),
        )
    requires_python = project.get("requires-python")
    if requires_python is not None and target_python is not None:
        if not isinstance(requires_python, str):
            raise ValueError("project.requires-python must be a string")
        try:
            if not SpecifierSet(requires_python).contains(target_python, prereleases=True):
                issues.append(Issue("error", "project-python-incompatible", "",
                    f"Project requires Python {requires_python}; target is {target_python}.",
                    [f"{path.name}:project.requires-python"], "Select a supported interpreter or revise the declared project requirement if appropriate."))
        except (InvalidSpecifier, InvalidVersion) as exc:
            issues.append(Issue("warning", "invalid-python-metadata", "",
                f"Cannot interpret project.requires-python: {exc}", [path.name]))
    for dep in project.get("dependencies", []):
        if not isinstance(dep, str):
            raise ValueError("project.dependencies must contain strings")
        obs.append(Observation(dep, f"{path.name}:project.dependencies"))
    optional = project.get("optional-dependencies", {})
    for extra in extras:
        if extra not in optional:
            issues.append(Issue("warning", "unknown-extra", "",
                                f"Unknown requested extra {extra!r}.", [path.name]))
            continue
        for dep in optional[extra]:
            if not isinstance(dep, str):
                raise ValueError("project.optional-dependencies must contain strings")
            obs.append(Observation(dep, f"{path.name}:extra:{extra}"))
    return obs, issues


def installed_distributions() -> tuple[list[Distribution], list[Issue]]:
    """Enumerate metadata only: do not import any package being inspected."""
    out: list[Distribution] = []
    issues: list[Issue] = []
    for dist in importlib.metadata.distributions():
        try:
            name = dist.metadata["Name"]
            version = dist.version
            if not name or not version:
                raise ValueError("missing Name or Version")
            out.append(Distribution(name, version, dist.metadata.get("Requires-Python"),
                                    tuple(dist.requires or ())))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            issues.append(Issue("warning", "unreadable-metadata", "",
                                f"Could not read one distribution: {exc}"))
    return out, issues


def load_inventory(path: Path) -> tuple[list[Distribution], dict[str, str]]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("distributions"), list):
        raise ValueError("inventory must be an object containing a distributions array")
    env = obj.get("environment", {})
    if not isinstance(env, dict) or not all(isinstance(k,str) and isinstance(v,str)
                                            for k,v in env.items()):
        raise ValueError("inventory environment must be a string-valued object")
    out = []
    for row in obj["distributions"]:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k]
                                              for k in ("name", "version")):
            raise ValueError("each distribution requires nonempty name and version strings")
        requires_python = row.get("requires_python")
        requires_dist = row.get("requires_dist", [])
        if requires_python is not None and not isinstance(requires_python, str):
            raise ValueError("requires_python must be a string or null")
        if not isinstance(requires_dist, list) or not all(isinstance(x,str) for x in requires_dist):
            raise ValueError("requires_dist must be an array of strings")
        out.append(Distribution(row["name"],row["version"],requires_python,tuple(requires_dist)))
    return out, env
