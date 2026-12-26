"""Explicit online review of the pinned Windows release using public PyPI metadata."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from urllib.request import urlopen

LOCK = Path(__file__).with_name("requirements-windows.txt")


def review(metadata, digest):
    files = [item for item in metadata["urls"] if item["digests"]["sha256"] == digest
             and item["packagetype"] == "bdist_wheel"]
    issues = []
    if not files:
        issues.append("wheel hash unconfirmed")
    elif any(item["yanked"] for item in files):
        issues.append("yanked wheel")
    for advisory in metadata["vulnerabilities"]:
        if not advisory.get("withdrawn"):
            issues.append(advisory["id"])
    return issues


def check_pin(line):
    match = re.fullmatch(r"([\w.-]+)==([\w.]+) --hash=sha256:([a-f0-9]{64})", line)
    if not match:
        return "Invalid lock entry"
    name, version, digest = match.groups()
    try:
        with urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=15) as response:
            issues = review(json.load(response), digest)
    except (OSError, ValueError, KeyError, TypeError):
        issues = ["metadata unavailable"]
    if issues:
        return f"{name} {version} | " + ", ".join(issues)


def main():
    pins = LOCK.read_text(encoding="ascii").splitlines()
    if not pins:
        raise SystemExit("Empty dependency lock")
    with ThreadPoolExecutor(max_workers=4) as pool:
        findings = list(filter(None, pool.map(check_pin, pins)))
    for finding in findings:
        print(finding)
    print(f"Reviewed {len(pins)} pins against PyPI. Entries requiring review: {len(findings)}")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
