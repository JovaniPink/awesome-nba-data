#!/usr/bin/env python3
"""Build the public knowledge-contract resource projection from README.md."""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Final
import urllib.parse

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
README_PATH: Final[Path] = ROOT / "README.md"
CONFIG_PATH: Final[Path] = ROOT / "catalog" / "resource-index.config.json"
OUTPUT_PATH: Final[Path] = ROOT / "catalog" / "resources.v1.json"
HEADING_RE: Final[re.Pattern[str]] = re.compile(r"^##\s+(.+?)\s*$")
RESOURCE_RE: Final[re.Pattern[str]] = re.compile(
    r"^- \[([^]]+)]\((https://[^)]+)\) - (.+\.)$"
)
ISO_DATE_RE: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROJECT_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9-]+$")
SLUG_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _validate_iso_date(value: Any, error_message: str) -> str:
    if not isinstance(value, str) or not ISO_DATE_RE.fullmatch(value):
        raise ValueError(error_message)
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError
    except ValueError as error:
        raise ValueError(error_message) from error
    return value


def _validate_https_url(url: Any, error_message: str) -> str:
    if not isinstance(url, str) or any(ord(char) <= 0x20 or ord(char) >= 0x7F for char in url):
        raise ValueError(error_message)
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise ValueError(error_message) from error
    host = (parts.hostname or "").lower().rstrip(".")
    if (
        parts.scheme != "https"
        or not host
        or "." not in host
        or "" in host.split(".")
        or parts.username is not None
        or parts.password is not None
        or "@" in parts.netloc
        or "%" in parts.netloc
        or "\\" in parts.netloc
        or port not in (None, 443)
    ):
        raise ValueError(error_message)
    return url


def _normalized_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/index\.html?$", "", parts.path.rstrip("/")).rstrip("/") or "/"
    return f"{host}{path}?{parts.query}"


def _reject_symlink(path: Path, label: str) -> None:
    if path.is_symlink():
        raise ValueError(f"{label} must not be a symlink: {path}")
    if path.parent.is_symlink():
        raise ValueError(f"{label} parent directory must not be a symlink: {path.parent}")


def _resource_object(
    *,
    project_id: str,
    domains: list[str],
    projection_date: str,
    section: str,
    name: str,
    url: str,
    description: str,
) -> dict[str, Any]:
    resource_key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return {
        "schemaVersion": "1.1",
        "id": f"{project_id}:source:r-{resource_key}",
        "projectId": project_id,
        "legacyIds": [],
        "kind": "source",
        "title": name,
        "summary": description,
        "dates": {"createdAt": projection_date},
        "provenance": {"sourceIds": [], "methodIds": []},
        "semantics": {
            "domains": domains,
            "topics": [_slug(section)],
            "tags": ["catalog-resource"],
            "entities": [],
        },
        "evidenceStatus": "unreviewed",
        "editorialStatus": "published",
        "visibility": "public",
        "limitations": [
            "Catalog inclusion is curation, not endorsement, permission, maintenance proof, or model fitness proof.",
            "This record does not establish a dataset vintage, retrieval snapshot, license grant, or current availability.",
        ],
        "relationships": [],
        "corrections": [],
        "source": {
            "canonicalUrl": url,
            "publisher": name,
            "authorityRole": "unknown",
            "accessStatus": "unknown",
            "license": "Resource-specific terms apply; catalog inclusion grants no license.",
            "methodologyWarnings": [
                "Review the publisher methodology, access conditions, license, retrieval date, review date, and as-of meaning before use."
            ],
        },
    }


def build_projection() -> dict[str, Any]:
    _reject_symlink(CONFIG_PATH, "Configuration file")
    _reject_symlink(README_PATH, "README file")
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON in {CONFIG_PATH.name}: {error.msg}") from error
    if not isinstance(config, dict):
        raise ValueError("Catalog configuration must be a JSON object.")
    project_id = config.get("projectId")
    if not isinstance(project_id, str) or not PROJECT_ID_RE.fullmatch(project_id):
        raise ValueError("projectId must be a lowercase slug string.")
    domains = config.get("domains")
    if (
        not isinstance(domains, list)
        or not domains
        or not all(isinstance(domain, str) and SLUG_RE.fullmatch(domain) for domain in domains)
        or len(domains) != len(set(domains))
    ):
        raise ValueError("domains must be a nonempty list of unique lowercase slugs.")
    projection_date = _validate_iso_date(
        config.get("projectionDate"), "Invalid catalog projectionDate."
    )
    creation_dates = config.get("creationDates")
    if not isinstance(creation_dates, dict):
        raise ValueError("creationDates must map canonical URLs to explicit creation dates.")
    for config_url, config_date in creation_dates.items():
        _validate_https_url(config_url, f"Invalid canonical URL in creationDates: {config_url!r}")
        _validate_iso_date(config_date, f"Invalid catalog creation date for {config_url}")

    section = ""
    resources: list[dict[str, Any]] = []
    seen_normalized: set[str] = set()

    for line in README_PATH.read_text(encoding="utf-8").splitlines():
        heading = HEADING_RE.fullmatch(line)
        if heading:
            section = heading.group(1)
            continue
        resource = RESOURCE_RE.fullmatch(line)
        if not resource:
            continue
        if not section:
            raise ValueError("Resource entry appears before a level-two section.")
        topic_slug = _slug(section)
        if not topic_slug:
            raise ValueError(f"Section heading produces an empty topic slug: {section!r}")
        name, url, description = resource.groups()
        if not name.strip() or not description.strip():
            raise ValueError(f"Resource entry must have nonempty title and description: {url}")
        _validate_https_url(url, f"Invalid canonical URL: {url}")
        normalized = _normalized_url(url)
        if normalized in seen_normalized:
            raise ValueError(f"Duplicate normalized resource URL: {url}")
        seen_normalized.add(normalized)
        if url not in creation_dates:
            raise ValueError(f"Missing explicit catalog creation date for {url}")
        created_at = _validate_iso_date(
            creation_dates[url], f"Invalid catalog creation date for {url}"
        )
        resources.append(
            _resource_object(
                project_id=project_id,
                domains=domains,
                projection_date=created_at,
                section=section,
                name=name,
                url=url,
                description=description,
            )
        )

    identifiers = [resource["id"] for resource in resources]
    if not resources:
        raise ValueError("No catalog resources were found.")
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Resource identifiers are not unique.")

    return {
        "schemaVersion": "1.1",
        "projectId": project_id,
        "generatedFrom": "README.md",
        "projectionDate": projection_date,
        "curationBoundary": (
            "Catalog inclusion is curation, not endorsement, permission, "
            "maintenance proof, or model fitness proof."
        ),
        "resources": resources,
    }


def render_projection() -> str:
    return json.dumps(build_projection(), indent=2, sort_keys=True) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail when the committed projection differs from README.md.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        projection = build_projection()
        rendered = json.dumps(projection, indent=2, sort_keys=True) + "\n"
        _reject_symlink(OUTPUT_PATH, "Output projection path")
        if args.check:
            if not OUTPUT_PATH.is_file():
                print(f"ERROR: missing {OUTPUT_PATH.relative_to(ROOT)}", file=sys.stderr)
                return 1
            if OUTPUT_PATH.read_text(encoding="utf-8") != rendered:
                print(
                    "ERROR: catalog/resources.v1.json is out of sync; run "
                    "python3 scripts/build_resource_index.py",
                    file=sys.stderr,
                )
                return 1
            print(f"Resource projection is current: {len(projection['resources'])} records")
            return 0

        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"Wrote {OUTPUT_PATH.relative_to(ROOT)}")
        return 0
    except (OSError, ValueError, UnicodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
