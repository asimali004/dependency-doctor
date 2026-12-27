# Security and privacy

Dependency Doctor does **not** execute the code of inspected distributions, run pip, fetch URLs, follow nested requirements files, or invoke a package build. It reads static files explicitly supplied by the operator and the distribution metadata of the interpreter, unless a separate JSON inventory is supplied.

Reports and metadata snapshots may contain private package names, versions, source references, and URLs. Never share them without reviewing and redacting sensitive information. The included fixture is synthetic.

Please report security vulnerabilities using GitHub's private vulnerability reporting if available, or open a minimal redacted issue requesting a private disclosure channel. Do not post secrets, personal data, or confidential paths.
