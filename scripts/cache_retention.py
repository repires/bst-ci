#!/usr/bin/env python3
"""Report-only GHCR cache retention script.

- Reads plan artifacts to collect package keys.
- Lists GHCR packages, filters by allow-list.
- Computes marked vs. deletable counts and total bytes.
- Outputs JSON report and human-readable summary.
"""

import json
import subprocess
import sys
import os
from datetime import datetime, timedelta

ALLOW_LIST = [
    "tuna-os/bst-cache",
    "tuna-os/bst-extra",
    # Add more allow-list entries as needed
]

GITHUB_API = "https://api.github.com"

def run_cmd(cmd: str, check=True) -> str:
    """Execute shell command and return stdout."""
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=False)
    if result.returncode != 0 and check:
        sys.stderr.write(f"Command failed: {cmd}\n{result.stderr}\n")
        sys.exit(result.returncode)
    return result.stdout.strip()

def gh_api(path: str, token: str | None = None) -> str:
    """Call GitHub API with optional auth."""
    auth = f"-H 'Authorization: Bearer {token}'" if token else ""
    cmd = f"gh api {path} {auth}"
    return run_cmd(cmd)

def parse_plan_artifacts(token: str | None = None) -> set:
    """Parse bst show output to collect package keys from plan artifacts."""
    # In CI, plan artifacts are available via workflow artifacts API
    # For local testing, we can simulate with a file
    plan_file = os.environ.get("PLAN_ARTIFACT_FILE")
    if plan_file and os.path.exists(plan_file):
        with open(plan_file) as f:
            data = json.load(f)
        return {a["key"] for a in data.get("plan_artifacts", []) if a.get("status") == "success"}
    # Fallback: try bst show if available
    output = run_cmd("bst show --json 2>/dev/null | jq -r '.plan_artifacts[] | select(.status == \"success\") | .key'", check=False)
    return {line for line in output.splitlines() if line}

def list_ghcr_packages(token: str | None = None) -> list:
    """List GHCR packages using gh CLI, filter by allow-list."""
    output = gh_api("packages?per_page=100", token)
    try:
        packages_data = json.loads(output)
        packages = [f"{p['owner']['login']}/{p['name']}" for p in packages_data]
        return [p for p in packages if any(p.startswith(a) for a in ALLOW_LIST)]
    except (json.JSONDecodeError, KeyError):
        return []

def get_package_info(package: str, token: str | None = None) -> dict:
    """Get package details including size and created_at."""
    output = gh_api(f"packages/{package}", token)
    try:
        data = json.loads(output)
        return {
            "name": data["name"],
            "size_bytes": data.get("size_bytes", 0),
            "created_at": data.get("created_at", ""),
        }
    except (json.JSONDecodeError, KeyError):
        return {"name": package, "size_bytes": 0, "created_at": ""}

def compute_cutoff(days: int = 7) -> datetime:
    """Calculate cutoff timestamp (UTC)."""
    return datetime.utcnow() - timedelta(days=days)

def is_referenced(package: str, plan_keys: set) -> bool:
    """Check if package is referenced in plan artifacts."""
    # Simplified: check if package name appears in any plan key
    return any(package.replace("/", "-") in key for key in plan_keys)

def main() -> None:
    token = os.environ.get("GH_TOKEN")
    delete_mode = os.environ.get("DELETE_MODE", "false").lower() == "true"
    grace_days = int(os.environ.get("GRACE_DAYS", "7"))
    cutoff = compute_cutoff(grace_days)

    plan_keys = parse_plan_artifacts(token)
    packages = list_ghcr_packages(token)

    marked = []
    deletable = []

    for pkg in packages:
        info = get_package_info(pkg, token)
        if not info["created_at"]:
            sys.stderr.write(f"Warning: no created_at for {pkg}\n")
            continue
        created_at = datetime.fromisoformat(info["created_at"].replace("Z", "+00:00"))
        if is_referenced(pkg, plan_keys) or created_at > cutoff:
            marked.append(pkg)
        else:
            deletable.append(pkg)

    marked_bytes = sum(int(get_package_info(p, token)["size_bytes"]) for p in marked)
    deletable_bytes = sum(int(get_package_info(p, token)["size_bytes"]) for p in deletable)
    total_bytes = marked_bytes + deletable_bytes

    report = {
        "marked_count": len(marked),
        "deletable_count": len(deletable),
        "marked_bytes": marked_bytes,
        "deletable_bytes": deletable_bytes,
        "cutoff_timestamp": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "packages": [p for p in marked + deletable],
        "delete_mode": delete_mode,
    }

    # Output JSON for workflow consumption
    print(json.dumps(report, indent=2))
    # Write report to file for workflow consumption
    report_path = "/tmp/retention-report.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)
    print()
    print("=== Summary ===")
    print(f"Marked packages (referenced in recent plans or <{grace_days}d): {report['marked_count']}")
    print(f"Deletable packages (unreferenced, >={grace_days}d): {report['deletable_count']}")
    print(f"Total bytes: {deletable_bytes // (1024**2)} MB")
    print(f"Cutoff: {report['cutoff_timestamp']}")
    print(f"Delete mode: {delete_mode}")

    if delete_mode:
        sys.stderr.write("DELETE_MODE enabled - would delete packages\n")
        # Actual deletion would go here (not implemented in report-only mode)
        for pkg in deletable:
            sys.stderr.write(f"  Would delete: {pkg}\n")

if __name__ == "__main__":
    main()