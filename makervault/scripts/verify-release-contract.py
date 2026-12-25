#!/usr/bin/env python3
"""Fail when v5.2 release identity or publication safety drifts."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "makervault"
VERSION = "5.2.0"
TAG = f"v{VERSION}"
RELEASE_NOTES = f"makervault/docs/RELEASE_NOTES_{TAG}.md"
REPOSITORY = "Veylaxis-Systems/MakersVault"
SOURCE_URL = f"https://github.com/{REPOSITORY}"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def require(value: bool, message: str) -> None:
    if not value:
        raise RuntimeError(message)


def verify_publication_repository(workflow: str) -> None:
    """Check the actual publish job, not a matching comment or another job.

    Deliberately accept only this workflow's simple, single-line guard. A future
    YAML/expression refactor needs an explicit contract update, not a loose match.
    This is a drift check, not a general YAML parser or workflow security proof.
    """
    jobs = re.findall(r"^  publish:\n(.*?)(?=^  [\w-]+:|\Z)", workflow,
                      flags=re.MULTILINE | re.DOTALL)
    require(len(jobs) == 1, "Publication must have exactly one publish job")
    guards = re.findall(r"^    if: ([^\n]+)$", jobs[0], flags=re.MULTILINE)
    require(guards == [f"github.repository == '{REPOSITORY}'"],
            "Publish job must be restricted to the canonical repository")


def verify_source_label(dockerfile: str) -> None:
    sources = re.findall(r'org\.opencontainers\.image\.source="([^"\n]+)"', dockerfile)
    require(sources == [SOURCE_URL], "OCI source must identify the canonical repository")


def verify_go_toolchain(sources: dict[str, str]) -> None:
    """Tests, shipped binaries and vulnerability scanning must use the same Go."""
    images = []
    for name, content in sources.items():
        matches = re.findall(r"golang:1\.26\.12@sha256:[0-9a-f]{64}(?![0-9a-f])", content)
        require(len(matches) == 1, f"Missing pinned Go security toolchain: {name}")
        images.extend(matches)
    require(len(set(images)) == 1, "Go verification, release and audit image digests differ")


def verify_release_defaults(builder: str, backup: str, workflow: str) -> None:
    require(f'version="{TAG}"' in builder.splitlines(), "Local release version drifted")
    require(f"release=${{MAKERSVAULT_RELEASE:-{TAG}}}" in backup.splitlines(),
            "Backup release version drifted")
    require(re.findall(r"--notes-file\s+(\S+)", workflow) == [RELEASE_NOTES],
            "Publication must use the matching release notes")


def main() -> int:
    package = json.loads(read(APP / "web/package.json"))
    lock = json.loads(read(APP / "web/package-lock.json"))
    benchmark_package = json.loads(read(APP / "benchmarks/organization/package.json"))
    require(package["version"] == VERSION, "Web package version drifted")
    require(lock["version"] == VERSION, "Web lock root version drifted")
    require(lock["packages"][""]["version"] == VERSION, "Web lock package version drifted")
    playwright_version = benchmark_package["devDependencies"]["playwright-core"]
    browser_matrix = read(APP / "scripts/browser-matrix.sh")
    require(
        f"mcr.microsoft.com/playwright:v{playwright_version}-noble@sha256:" in browser_matrix,
        "Browser matrix image must match the locked Playwright version and use a digest",
    )

    compose = read(APP / "docker-compose.deploy.yml")
    example = read(APP / ".env.example")
    require(f"makersvault-api:{TAG}" in compose and f"makersvault-web:{TAG}" in compose,
            "Production Compose must default to the matched versioned images")
    require(f"makersvault-api:{TAG}" in example and f"makersvault-web:{TAG}" in example,
            "Environment example must default to the matched versioned images")
    require(":latest" not in compose and ":latest" not in example,
            "Moving image tags are not permitted in production defaults")

    api_dockerfile = read(APP / "api/Dockerfile")
    web_dockerfile = read(APP / "web/Dockerfile")
    verify_source_label(api_dockerfile)
    verify_source_label(web_dockerfile)
    for image in (
        "python:3.11-slim@sha256:",
        "node:22-alpine@sha256:",
        "nginxinc/nginx-unprivileged:1.30-alpine-slim@sha256:",
    ):
        require(image in api_dockerfile + web_dockerfile, f"Base image is not digest-pinned: {image}")

    workflow = read(ROOT / ".github/workflows/release.yml")
    verify_publication_repository(workflow)
    verify_release_defaults(read(APP / "scripts/build-release.sh"), read(APP / "scripts/backup.sh"), workflow)
    verify_go_toolchain({name: read(ROOT / name) for name in (
        "Makefile", "makervault/scripts/build-release.sh", "makervault/scripts/gate13-advisory-audit.py")})
    require(f'"org.opencontainers.image.source": "{SOURCE_URL}"' in
            read(APP / "scripts/release-metadata.py"), "Release metadata source identity drifted")
    # Only current-facing entry points; never rewrite dated evidence or owner notes.
    for relative in ("README.md", "SECURITY.md", "CHANGELOG.md", ".github/ISSUE_TEMPLATE/config.yml",
                     "makervault/web/src/ui/Settings.tsx", RELEASE_NOTES):
        content = read(ROOT / relative)
        require(REPOSITORY in content and "VincentCinque/MakersVault" not in content,
                f"Current repository links drifted: {relative}")
    require("workflow_dispatch" not in workflow, "Publication workflow must be tag-gated only")
    require(":latest" not in workflow, "Publication workflow must not publish latest")
    require("environment: release" in workflow, "Publication requires the release environment")
    require("push-to-registry: true" in workflow, "Image attestations must reach the registry")
    uses = re.findall(r"^\s*uses:\s*([^\s#]+)", workflow, flags=re.MULTILINE)
    require(bool(uses), "Publication workflow has no actions")
    for action in uses:
        require(bool(re.search(r"@[0-9a-f]{40}$", action)), f"Action is not commit-pinned: {action}")

    required_files = (
        ROOT / "CHANGELOG.md",
        ROOT / "SECURITY.md",
        ROOT / "CONTRIBUTING.md",
        APP / "docs/BACKUP_AND_RECOVERY.md",
        APP / f"docs/UPGRADE_V{VERSION.rsplit('.', 1)[0]}.md",
        APP / "docs/KNOWN_LIMITATIONS.md",
        ROOT / RELEASE_NOTES,
        ROOT / ".github/ISSUE_TEMPLATE/bug_report.yml",
        ROOT / ".github/ISSUE_TEMPLATE/feature_request.yml",
        ROOT / ".github/ISSUE_TEMPLATE/config.yml",
    )
    for path in required_files:
        require(path.is_file() and path.stat().st_size > 0, f"Release document is missing: {path}")

    for path in (
        APP / "scripts/build-release.sh",
        APP / "scripts/release-metadata.py",
        APP / "scripts/verify-image-reproducibility.py",
        APP / "scripts/release-candidate-smoke.sh",
        APP / "scripts/browser-matrix.sh",
        APP / "scripts/backup.sh",
        APP / "scripts/restore.sh",
    ):
        require(path.is_file() and os.access(path, os.X_OK), f"Release script is not executable: {path}")

    print(f"Release contract verified for {TAG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
