"""Data and link integrity checks over the whole published catalog.

CI's link policy step looks only at links a pull request adds. These tests hold every
link and record already in the catalog to the same rules, so the base list cannot drift,
and check the catalog's data for internal consistency.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import re
import unittest
import urllib.parse

from scripts.check_link_policy import DEFAULT_FILES, check_texts, extract_urls

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "catalog" / "resources.v1.json").read_text(encoding="utf-8"))
CONFIG = json.loads((ROOT / "catalog" / "resource-index.config.json").read_text(encoding="utf-8"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
RESOURCES = CATALOG["resources"]

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EARLIEST_DATE = dt.date(2020, 1, 1)
RESOURCE_LINE_RE = re.compile(r"^- \[(?P<title>[^\]]+)\]\((?P<url>[^)\s]+(?:\([^)\s]*\))?)\) - (?P<summary>.+)$")
# Wording that sells rather than describes. Descriptions disclose paid or promotional
# terms; they do not repeat them.
PROMOTIONAL_PHRASES = (
    "promo code", "use code", "coupon code", "bonus code", "free bet", "risk-free",
    "sign up now", "join now", "click here", "limited time", "lock of the day",
    "guaranteed win", "best bet", "#1 ", "100% free",
)


def _today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def _parse_date(value: str) -> dt.date:
    if not ISO_DATE_RE.match(value):
        raise ValueError(value)
    return dt.date.fromisoformat(value)


def _normalized(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/") or "/"
    path = re.sub(r"/index\.html?$", "/", path)
    return f"{host}{path}?{parts.query}"


def _readme_resources() -> list[dict[str, str]]:
    return [match.groupdict() for line in README.split("\n") if (match := RESOURCE_LINE_RE.match(line))]


class LinkInventoryTests(unittest.TestCase):
    def test_every_published_link_passes_the_link_policy(self) -> None:
        files = {name: (ROOT / name).read_text(encoding="utf-8") for name in DEFAULT_FILES}
        errors = [
            f"{finding.path}:{finding.line}: {finding.message} {finding.url}"
            for finding in check_texts(files, None)
            if finding.level == "error"
        ]
        self.assertEqual(errors, [])

    def test_readme_and_catalog_list_the_same_links(self) -> None:
        readme_urls = {entry["url"] for entry in _readme_resources()}
        catalog_urls = {record["source"]["canonicalUrl"] for record in RESOURCES}
        self.assertEqual(readme_urls, catalog_urls)
        self.assertEqual(len(_readme_resources()), len(RESOURCES))

    def test_no_resource_is_listed_twice_under_another_spelling(self) -> None:
        seen: dict[str, str] = {}
        for record in RESOURCES:
            url = record["source"]["canonicalUrl"]
            key = _normalized(url)
            with self.subTest(url=url):
                self.assertNotIn(key, seen, f"same page as {seen.get(key)}")
            seen[key] = url

    def test_descriptions_carry_no_hidden_links(self) -> None:
        # A URL inside a description would skip the Markdown link review entirely.
        for entry in _readme_resources():
            with self.subTest(title=entry["title"]):
                self.assertEqual([u.url for u in extract_urls("README.md", entry["summary"])], [])
                self.assertNotRegex(entry["summary"], r"(?i)\b(?:www\.|https?:)")

    def test_descriptions_do_not_use_promotional_wording(self) -> None:
        for record in RESOURCES:
            text = f"{record['title']} {record['summary']}".lower()
            with self.subTest(title=record["title"]):
                self.assertEqual([p for p in PROMOTIONAL_PHRASES if p in text], [])

    def test_titles_are_unique_and_trimmed(self) -> None:
        titles = [record["title"] for record in RESOURCES]
        self.assertEqual(len(titles), len(set(titles)))
        for title in titles:
            with self.subTest(title=title):
                self.assertEqual(title, title.strip())
                self.assertNotIn("  ", title)


class CatalogDataTests(unittest.TestCase):
    def test_catalog_header_matches_the_config(self) -> None:
        self.assertEqual(CATALOG["projectId"], CONFIG["projectId"])
        self.assertEqual(CATALOG["generatedFrom"], "README.md")
        self.assertEqual(CATALOG["projectionDate"], CONFIG["projectionDate"])
        self.assertEqual(CATALOG["schemaVersion"], "1.1")

    def test_every_record_has_the_same_complete_shape(self) -> None:
        expected = set(RESOURCES[0])
        for record in RESOURCES:
            with self.subTest(id=record.get("id")):
                self.assertEqual(set(record), expected)
                self.assertEqual(record["kind"], "source")
                self.assertEqual(record["projectId"], CATALOG["projectId"])
                self.assertEqual(record["schemaVersion"], CATALOG["schemaVersion"])
                self.assertEqual(record["visibility"], "public")
                self.assertTrue(record["title"].strip())
                self.assertTrue(record["summary"].strip())

    def test_identifiers_follow_the_published_pattern(self) -> None:
        pattern = re.compile(rf"^{re.escape(CATALOG['projectId'])}:source:r-[0-9a-f]{{16}}$")
        ids = [record["id"] for record in RESOURCES]
        self.assertEqual(len(ids), len(set(ids)))
        for identifier in ids:
            with self.subTest(id=identifier):
                self.assertRegex(identifier, pattern)

    def test_canonical_urls_are_unique(self) -> None:
        urls = [record["source"]["canonicalUrl"] for record in RESOURCES]
        self.assertEqual(len(urls), len(set(urls)))

    def test_creation_dates_are_real_past_dates(self) -> None:
        today = _today()
        for url, value in CONFIG["creationDates"].items():
            with self.subTest(url=url):
                date = _parse_date(value)
                self.assertGreaterEqual(date, EARLIEST_DATE)
                self.assertLessEqual(date, today)
                self.assertTrue(url.startswith("https://"))

    def test_record_dates_match_the_config(self) -> None:
        for record in RESOURCES:
            url = record["source"]["canonicalUrl"]
            with self.subTest(url=url):
                self.assertIn(url, CONFIG["creationDates"])
                self.assertEqual(record["dates"]["createdAt"], CONFIG["creationDates"][url])

    def test_projection_date_is_not_in_the_future(self) -> None:
        self.assertLessEqual(_parse_date(CATALOG["projectionDate"]), _today())

    def test_catalog_makes_no_endorsement_or_license_claims(self) -> None:
        for record in RESOURCES:
            with self.subTest(id=record["id"]):
                self.assertIn("catalog inclusion grants no license", record["source"]["license"])
                self.assertIn(CATALOG["curationBoundary"], record["limitations"])
                self.assertEqual(record["source"]["accessStatus"], "unknown")
                self.assertEqual(record["evidenceStatus"], "unreviewed")

    def test_helpers_catch_bad_data(self) -> None:
        with self.assertRaises(ValueError):
            _parse_date("2026-13-01")
        with self.assertRaises(ValueError):
            _parse_date("12/15/2026")
        self.assertEqual(
            _normalized("https://www.Example.com/data/"), _normalized("https://example.com/data")
        )
        self.assertNotEqual(
            _normalized("https://example.com/a?x=1"), _normalized("https://example.com/a?x=2")
        )


if __name__ == "__main__":
    unittest.main()
