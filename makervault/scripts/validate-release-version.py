#!/usr/bin/env python3
"""Validate stable/beta build identity without changing stable publication rules."""
import argparse
import json
from pathlib import Path
import re

BASE = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
VERSION = re.compile(r"v(?P<base>" + BASE + r")(?:-beta\.[1-9][0-9]*)?")


def validate(version: str, package_version: str) -> None:
    match = VERSION.fullmatch(version)
    if match is None:
        raise ValueError("Version must be vMAJOR.MINOR.PATCH or vMAJOR.MINOR.PATCH-beta.N (N >= 1)")
    if match['base'] != package_version:
        raise ValueError("Build version base must match the web package version")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--package-json', required=True, type=Path)
    args = parser.parse_args()
    try:
        validate(args.version, json.loads(args.package_json.read_text())['version'])
    except (ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
