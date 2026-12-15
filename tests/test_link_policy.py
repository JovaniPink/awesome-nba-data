from __future__ import annotations

import unittest

from scripts.check_link_policy import (
    FoundUrl,
    check_texts,
    check_url,
    extract_urls,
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

    def test_rejects_executable_and_script_downloads(self) -> None:
        for url in (
            "https://example.com/install.sh",
            "https://example.com/tool.exe",
            "https://example.org/install.py",
            "https://example.org/install.js",
            "https://raw.githubusercontent.com/owner/repo/main/scrape.py",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_source_view_pages_get_the_code_warning_not_the_download_error(self) -> None:
        result = levels("https://github.com/owner/repo/blob/main/scrape.py")
        self.assertEqual(result["error"], [])
        self.assertTrue(result["warning"])

    def test_rejects_hosts_that_browsers_rewrite(self) -> None:
        for url in (
            "https://%62it.ly/abc",
            "https://%66anduel.com/",
            "https://127.1/data",
            "https://0x7f.1/data",
            "https://2130706433/",
            "https://bit.ly\\@example.com/",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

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

    def test_apostrophes_do_not_cut_markdown_destinations(self) -> None:
        for line in (
            "- [Source](https://innocent.example'@bit.ly/abc) - Data.",
            "- [New](https://example.org/search?q=workers'&ref=awesome) - Data.",
        ):
            with self.subTest(line=line):
                findings = check_texts({"README.md": line}, None)
                self.assertTrue([f for f in findings if f.level == "error"])

    def test_markdown_destinations_keep_balanced_parentheses(self) -> None:
        files = {"README.md": "- [Wiki](https://en.wikipedia.org/wiki/Elo_(rating)) - Ratings."}
        findings = check_texts(files, None)
        self.assertEqual(findings, [])
        urls = [u.url for u in extract_urls("README.md", files["README.md"])]
        self.assertEqual(urls, ["https://en.wikipedia.org/wiki/Elo_(rating)"])

    def test_markdown_character_references_are_decoded(self) -> None:
        files = {"README.md": "- [Data](https://example.com/data?id=42&amp;ref=partner) - Data."}
        messages = [f.message for f in check_texts(files, None)]
        self.assertTrue(any("'ref'" in message for message in messages))

    def test_json_strings_are_decoded_before_checking(self) -> None:
        files = {
            "catalog/resources.v1.json": (
                '{"canonicalUrl": "https://example.org/search?q=workers\'&ref=awesome",\n'
                ' "note": "See https://example.org/a\\u0026utm_source=x"}'
            )
        }
        urls = [u.url for u in extract_urls("catalog/resources.v1.json", files["catalog/resources.v1.json"])]
        self.assertEqual(
            urls,
            [
                "https://example.org/search?q=workers'&ref=awesome",
                "https://example.org/a&utm_source=x",
            ],
        )
        self.assertTrue(check_texts(files, None))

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
