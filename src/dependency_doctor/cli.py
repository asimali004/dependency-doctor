"""Public command-line entry point."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from packaging.version import InvalidVersion, Version

from . import __version__
from .core import diagnose, Observation, Issue, target_environment
from .io import read_requirements, read_pyproject, installed_distributions, load_inventory


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dependency-doctor",
        description="Read-only PEP 508 dependency diagnostics. Does not install or resolve from package indexes.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("audit", help="Audit declared dependencies against metadata")
    source = a.add_mutually_exclusive_group(required=True)
    source.add_argument("--requirements", "-r", type=Path)
    source.add_argument("--pyproject", type=Path)
    source.add_argument("--all-installed", action="store_true",
                        help="Treat all installed/supplied distributions as roots")
    a.add_argument("--constraint", "-c", type=Path, action="append", default=[],
                   help="Explicit static constraints file, repeatable")
    a.add_argument("--extra", action="append", default=[],
                   help="Include a named PEP 621 optional-dependencies group")
    a.add_argument("--inventory", type=Path, help="Use a static JSON inventory instead of the local interpreter")
    a.add_argument("--python", help="Target full Python version, e.g. 3.11.8")
    a.add_argument("--marker", action="append", default=[], metavar="KEY=VALUE",
                   help="Override a PEP 508 marker environment field (repeatable)")
    a.add_argument("--direct-only", action="store_true",
                   help="Do not follow Requires-Dist edges")
    a.add_argument("--format", choices=("text", "json"), default="text")
    a.add_argument("--strict", action="store_true", help="Warnings also produce exit status 1")
    s = sub.add_parser("snapshot", help="Export a metadata-only inventory as JSON to stdout")
    return p


def text_report(data: dict) -> str:
    summary = data["summary"]
    lines = [
        "Dependency Doctor — read-only diagnosis",
        f"Inventory: {data['inventory']}",
        f"Target: Python {data['environment']['python_full_version']} / {data['environment']['sys_platform']}",
        f"Checked {len(data['checked_packages'])} package names. "
        f"{summary['error']} errors, {summary['warning']} warnings, {summary['info']} informational findings.",
    ]
    for item in data["findings"]:
        lines.extend(["", f"[{item['severity'].upper()}] {item['code']} "
                      f"{item['package'] or '(input)'}: {item['message']}"])
        lines.extend(f"  ↳ {src}" for src in item["sources"])
        if item["guidance"]:
            lines.append(f"  Next: {item['guidance']}")
    lines += ["", f"Marker-skipped requirements: {len(data['skipped_markers'])}", *data["notes"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    try:
        if args.command == "snapshot":
            distributions, issues = installed_distributions()
            print(json.dumps({"environment": target_environment(),
                "distributions": [asdict(d) for d in sorted(distributions,key=lambda x:x.name.lower())],
                "metadata_warnings": [asdict(i) for i in issues]}, indent=2, ensure_ascii=False))
            return 0
        if args.extra and not args.pyproject:
            p.error("--extra is only applicable to --pyproject")
        if args.inventory:
            distributions, env = load_inventory(args.inventory)
            inventory_name = f"JSON inventory {args.inventory.name}"
            initial = []
        else:
            distributions, initial = installed_distributions()
            env = {}
            inventory_name = "installed interpreter metadata"
        base = target_environment(env)
        allowed = set(target_environment())
        for override in args.marker:
            key, sep, val = override.partition("=")
            if not sep or key not in allowed or not val or key in ("python_version","python_full_version"):
                p.error("--marker requires KEY=VALUE using a supported non-Python marker field")
            env[key] = val
        if args.python:
            if not Version(args.python).release or len(Version(args.python).release) < 2:
                p.error("--python requires at least major.minor")
            env["python_full_version"] = args.python
        if args.pyproject:
            roots, findings = read_pyproject(args.pyproject,args.extra, target_python=target_environment(env)["python_full_version"])
        elif args.requirements:
            roots, findings = read_requirements(args.requirements)
        else:
            roots = [Observation(d.name, "inventory root") for d in distributions]
            findings = []
        constraints = []
        for path in args.constraint:
            items, warnings = read_requirements(path)
            constraints.extend(items)
            findings.extend(warnings)
        if args.python or args.marker:
            if target_environment(env) != base:
                findings.append(Issue("info", "cross-target-audit", "",
                    "Target markers differ from inventory defaults. Results use metadata from the supplied inventory; target-specific wheel availability is not verified."))
        report = diagnose(roots,distributions,constraints=constraints,environment=env,
                          inventory_name=inventory_name,transitive=not args.direct_only,
                          initial_findings=initial+findings)
        data = report.to_dict()
        if args.format == "json":
            print(json.dumps(data, indent=2, ensure_ascii=False))
        else:
            print(text_report(data))
        return int(data["summary"]["error"] > 0 or
                   (args.strict and data["summary"]["warning"] > 0))
    except (OSError, ValueError, InvalidVersion) as exc:
        print(f"dependency-doctor: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
