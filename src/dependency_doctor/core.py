"""Pure diagnostics engine. No dependency downloads, imports, or builds."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from typing import Iterable

from packaging.markers import default_environment
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version


@dataclass(frozen=True)
class Distribution:
    name: str
    version: str
    requires_python: str | None = None
    requires_dist: tuple[str, ...] = ()


@dataclass(frozen=True)
class Observation:
    requirement: str
    source: str


@dataclass
class Issue:
    severity: str
    code: str
    package: str
    message: str
    sources: list[str] = field(default_factory=list)
    guidance: str = ""


@dataclass
class Report:
    environment: dict[str, str]
    inventory: str
    findings: list[Issue] = field(default_factory=list)
    checked_packages: list[str] = field(default_factory=list)
    skipped_markers: list[Observation] = field(default_factory=list)
    active_requirements: dict[str, list[Observation]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        counts = {key: sum(i.severity == key for i in self.findings)
                  for key in ("error", "warning", "info")}
        return {**asdict(self), "summary": counts,
                "passed": counts["error"] == 0}


def target_environment(overrides: dict[str, str] | None = None) -> dict[str, str]:
    env = default_environment()
    if overrides:
        env.update(overrides)
    if "python_full_version" in (overrides or {}):
        v = Version(env["python_full_version"])
        if len(v.release) < 2:
            raise ValueError("target Python requires at least major.minor")
        env["python_version"] = ".".join(map(str, v.release[:2]))
    return env


def _observations(items: Iterable[tuple[Requirement, Observation]]) -> list[str]:
    return sorted({f"{obs.source}: {obs.requirement}" for _, obs in items})


def provable_conflict(requirements: Iterable[Requirement]) -> str | None:
    """Conservative contradiction proof, not a resolver.

    Only report impossible exact public/local pins, or plainly disjoint ordered
    bounds. Wildcards, arbitrary equality and holes usually remain undecided.
    """
    specs = [s for r in requirements for s in r.specifier]
    if not specs or any(s.operator == "===" for s in specs):
        return None

    pins: list[Version] = []
    for s in specs:
        if s.operator == "==" and not s.version.endswith(".*"):
            try:
                pins.append(Version(s.version))
            except InvalidVersion:
                return None
    if pins:
        public = {p.public for p in pins}
        local = {str(p) for p in pins if p.local is not None}
        if len(public) > 1 or len(local) > 1:
            return "Different exact version pins cannot both hold."
        candidate = next((p for p in pins if p.local is not None), pins[0])
        # Public equality permits matching local labels. A local-specific
        # exclusion cannot prove all public-equality matches impossible.
        relevant = [s for s in specs if candidate.local is not None
                    or not (s.operator == "!=" and "+" in s.version)]
        if any(not s.contains(candidate, prereleases=True) for s in relevant):
            return f"Exact pin {candidate} contradicts another version restriction."

    lower: list[tuple[Version, bool]] = []
    upper: list[tuple[Version, bool]] = []
    for s in specs:
        if s.operator not in (">", ">=", "<", "<="):
            continue
        try:
            v = Version(s.version)
        except InvalidVersion:
            continue
        (lower if s.operator in (">", ">=") else upper).append(
            (v, s.operator in (">", "<")))
    if lower and upper:
        lo = max(v for v, _ in lower)
        hi = min(v for v, _ in upper)
        lo_strict = any(v == lo and strict for v, strict in lower)
        hi_strict = any(v == hi and strict for v, strict in upper)
        if lo > hi or (lo == hi and (lo_strict or hi_strict)):
            return "Ordered version bounds have no intersection."
    return None


def diagnose(
    roots: Iterable[Observation],
    distributions: Iterable[Distribution],
    *,
    constraints: Iterable[Observation] = (),
    environment: dict[str, str] | None = None,
    inventory_name: str = "installed environment",
    transitive: bool = True,
    initial_findings: Iterable[Issue] = (),
) -> Report:
    env = target_environment(environment)
    report = Report(environment=env, inventory=inventory_name,
                    findings=list(initial_findings))
    report.notes.extend([
        "No network requests, package installation or package code execution.",
        "Conflicts are evaluated against supplied metadata and explicit bounds; "
        "this is not a complete package-index resolver.",
        "Pre-release versions already present in the inventory are checked "
        "against specifiers with prereleases enabled; candidate selection is not performed.",
    ])
    grouped: dict[str, list[Distribution]] = defaultdict(list)
    for dist in distributions:
        grouped[canonicalize_name(dist.name)].append(dist)
    installed: dict[str, Distribution] = {}
    for name, entries in grouped.items():
        if len(entries) == 1:
            installed[name] = entries[0]
        else:
            report.findings.append(Issue(
                "error", "ambiguous-inventory", name,
                f"{len(entries)} distribution records share one normalized name.",
                guidance="Remove duplicate metadata or supply a unique inventory."))
    active: dict[str, list[tuple[Requirement, Observation]]] = defaultdict(list)
    constrained: dict[str, list[tuple[Requirement, Observation]]] = defaultdict(list)
    queue: deque[tuple[Observation, set[str]]] = deque(
        (obs, {""}) for obs in roots)
    expanded: dict[str, set[str]] = defaultdict(set)
    seen_requirements: set[tuple[str, str]] = set()
    python_checked: set[str] = set()

    def parse(obs: Observation) -> Requirement | None:
        try:
            return Requirement(obs.requirement)
        except InvalidRequirement:
            report.findings.append(Issue(
                "error", "malformed-requirement", "", f"Invalid PEP 508 requirement: {obs.requirement}",
                [obs.source], "Fix the line or provide valid static dependency metadata."))
            return None

    def applies(req: Requirement, obs: Observation, extras: set[str]) -> bool:
        if req.marker is None:
            return True
        try:
            return any(req.marker.evaluate({**env, "extra": extra})
                       for extra in sorted(extras or {""}))
        except (ValueError, KeyError) as exc:
            report.findings.append(Issue(
                "warning", "unknown-marker", canonicalize_name(req.name),
                f"Could not evaluate marker: {exc}", [obs.source],
                "Check target environment fields and marker syntax."))
            return False

    for obs in constraints:
        req = parse(obs)
        if req and applies(req, obs, {""}):
            constrained[canonicalize_name(req.name)].append((req, obs))
        elif req:
            report.skipped_markers.append(obs)

    while queue:
        obs, parent_extras = queue.popleft()
        req = parse(obs)
        if not req:
            continue
        if not applies(req, obs, parent_extras):
            # Extras may be expanded later. Keep skipped records only until the
            # same source/requirement becomes active.
            if obs not in report.skipped_markers:
                report.skipped_markers.append(obs)
            continue
        name = canonicalize_name(req.name)
        identity = (obs.source, obs.requirement)
        if identity not in seen_requirements:
            seen_requirements.add(identity)
            active[name].append((req, obs))
            if obs in report.skipped_markers:
                report.skipped_markers.remove(obs)

        dist = installed.get(name)
        if not dist:
            continue
        if name not in python_checked:
            python_checked.add(name)
            if dist.requires_python:
                try:
                    if not SpecifierSet(dist.requires_python).contains(
                        env["python_full_version"], prereleases=True
                    ):
                        report.findings.append(Issue(
                            "error", "python-incompatible", name,
                            f"{dist.name} {dist.version} requires Python {dist.requires_python}; target is {env['python_full_version']}.",
                            [f"inventory metadata: {dist.name} {dist.version}"],
                            "Select a supported Python version or a compatible package release."))
                except (InvalidSpecifier, InvalidVersion) as exc:
                    report.findings.append(Issue(
                        "warning", "invalid-python-metadata", name,
                        f"Cannot interpret Requires-Python: {exc}",
                        guidance="Check the distribution's original metadata."))

        wanted = {""} | {canonicalize_name(x) for x in req.extras}
        new_extras = wanted - expanded[name]
        if transitive and new_extras:
            expanded[name].update(new_extras)
            for dep in dist.requires_dist:
                queue.append((Observation(dep, f"{dist.name} {dist.version}"), new_extras))

    for name, pairs in sorted(active.items()):
        pairs = pairs + constrained.get(name, [])
        report.active_requirements[name] = [obs for _, obs in pairs]
        reqs = [req for req, _ in pairs]
        sources = _observations(pairs)
        reason = provable_conflict(reqs)
        if reason:
            report.findings.append(Issue(
                "error", "constraint-conflict", name, reason, sources,
                "Reconcile the listed constraints or select compatible releases of their parents."))
        if any(req.url for req in reqs):
            report.findings.append(Issue(
                "warning", "direct-reference-unverified", name,
                "Direct URL/path provenance is not verified; no URL was fetched.", sources,
                "Verify the artifact hash and origin separately before installing."))
        if name not in installed and name not in grouped:
            report.findings.append(Issue(
                "error", "missing-package", name,
                "No matching distribution exists in the supplied inventory.", sources,
                "If this environment is intended to satisfy the requirements, choose a compatible release; do not install blindly."))
            continue
        dist = installed.get(name)
        if not dist:
            continue
        try:
            version = Version(dist.version)
        except InvalidVersion:
            report.findings.append(Issue(
                "warning", "invalid-installed-version", name,
                f"Inventory contains non-PEP-440 version {dist.version!r}.",
                sources, "Use verified distribution metadata."))
            continue
        bad = [(req, obs) for req, obs in pairs if req.specifier
               and not req.specifier.contains(version, prereleases=True)]
        if bad:
            report.findings.append(Issue(
                "error", "installed-version-conflict", name,
                f"Installed {dist.version} violates {len(bad)} active restriction(s).",
                _observations(bad), "Choose compatible package/parent versions, then rerun the audit."))
    report.checked_packages = sorted(active)
    report.findings.sort(key=lambda i: (
        {"error": 0, "warning": 1, "info": 2}.get(i.severity, 3), i.package, i.code, i.message))
    return report
