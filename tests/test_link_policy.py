from __future__ import annotations

import unittest

from scripts.check_link_policy import (
    FoundUrl,
    check_texts,
    check_url,
    sensitive_changes,
)


def levels(url: str) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {"error": [], "warning": []}
    for finding in check_url(FoundUrl("README.md", 1, url)):
        result[finding.level].append(finding.message)
    return result


class LinkPolicyTests(unittest.TestCase):
    def test_plain_https_source_passes(self) -> None:
        self.assertEqual(levels("https://www.bls.gov/cps/"), {"error": [], "warning": []})

    def test_rejects_insecure_or_hidden_destinations(self) -> None:
        for url in (
            "http://example.com/data",
            "https://user:secret@example.com/",
            "https://example.com:8443/",
            "https://192.0.2.10/data",
            "https://localhost/",
            "https://xn--exmple-cua.com/",
            "https://bit.ly/abc123",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_rejects_tracking_and_referral_parameters(self) -> None:
        for url in (
            "https://example.com/?utm_source=list",
            "https://example.com/?ref=awesome",
            "https://example.com/data?aff_id=42",
            "https://example.com/?via=partner",
            "https://www.amazon.com/dp/B000?tag=someone-20",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_allows_ordinary_query_parameters(self) -> None:
        self.assertEqual(
            levels("https://example.com/series?id=CPIAUCSL&format=csv")["error"], []
        )

    def test_rejects_betting_sites_including_subdomains(self) -> None:
        for url in (
            "https://sportsbook.draftkings.com/leagues/football/nfl",
            "https://www.fanduel.com/",
            "https://polymarket.com/event/x",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_lookalike_domain_is_not_treated_as_betting_site(self) -> None:
        self.assertEqual(levels("https://notdraftkings.com.example.org/")["error"], [])

    def test_rejects_executable_downloads(self) -> None:
        self.assertTrue(levels("https://example.com/install.sh")["error"])
        self.assertTrue(levels("https://example.com/tool.exe")["error"])

    def test_warns_on_code_hosts_archives_and_gated_pages(self) -> None:
        self.assertTrue(levels("https://github.com/owner/repo")["warning"])
        self.assertTrue(levels("https://example.com/data.zip")["warning"])
        self.assertTrue(levels("https://example.com/pricing")["warning"])
        self.assertEqual(levels("https://github.com/owner/repo")["error"], [])

    def test_only_new_links_are_checked_against_base(self) -> None:
        base = {"README.md": "- [Old](http://old.example.com/) - Grandfathered.\n"}
        head = {
            "README.md": base["README.md"]
            + "- [New](https://bit.ly/x) - Added.\n"
        }
        findings = check_texts(head, base)
        self.assertEqual([f.url for f in findings], ["https://bit.ly/x"])
        self.assertEqual(findings[0].line, 2)

    def test_same_url_in_several_files_is_reported_once(self) -> None:
        files = {
            "README.md": "https://bit.ly/x",
            "catalog/resources.v1.json": '{"canonicalUrl": "https://bit.ly/x"}',
        }
        self.assertEqual(len(check_texts(files, None)), 1)

    def test_url_extraction_stops_at_markdown_and_json_delimiters(self) -> None:
        files = {"README.md": "[A](https://example.com/a). See \"https://example.com/b\"."}
        self.assertEqual(check_texts(files, None), [])

    def test_flags_changes_to_workflows_and_scripts(self) -> None:
        findings = sensitive_changes(
            [".github/workflows/validate.yml", "scripts/x.py", "README.md", "renovate.json"]
        )
        self.assertEqual(
            [f.path for f in findings],
            [".github/workflows/validate.yml", "renovate.json", "scripts/x.py"],
        )
        self.assertTrue(all(f.level == "warning" for f in findings))


if __name__ == "__main__":
    unittest.main()
