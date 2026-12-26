from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest

from scripts.check_link_policy import (
    Finding,
    FoundUrl,
    check_texts,
    check_url,
    extract_urls,
    main as check_link_policy_main,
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


    def errors_in(self, text: str, path: str = "README.md") -> list[str]:
        return [f.url for f in check_texts({path: text}, None) if f.level == "error"]

    # Every link shape GitHub renders, crossed with every kind of bad destination.
    BAD_DESTINATIONS = (
        "https://bit.ly/abc",
        "https://sportsbook.draftkings.com/",
        "https://example.com/?utm_source=list",
        "https://example.com/setup.exe",
        "https://192.0.2.1/data",
        "https://www.google.com/url?q=https://example.com",
        "http://example.com/data",
    )
    GOOD_DESTINATIONS = (
        "https://www.bls.gov/cps/",
        "https://en.wikipedia.org/wiki/Elo_(rating)",
        "https://example.org/search?q=workers&page=2",
    )
    LINK_SHAPES = (
        "- [Source]({url}) - Data.",
        "- [Source]( {url} ) - Data.",
        "- [Source](<{url}>) - Data.",
        "- ![Chart]({url})",
        "[ref]: {url}",
        "[ref]: <{url}> \"Title\"",
        "See <{url}> for details.",
        "See {url} for details.",
        '<a href="{url}">Source</a>',
        "<a href='{url}'>Source</a>",
        '<img src="{url}" alt="chart">',
        '<a\n  href="{url}">Source</a>',
        "- [**Source**]({url}) - Data.",
        "| Source | [link]({url}) |",
    )

    def test_every_link_shape_is_checked(self) -> None:
        for shape in self.LINK_SHAPES:
            for url in self.BAD_DESTINATIONS:
                text = shape.format(url=url)
                with self.subTest(text=text):
                    self.assertTrue(self.errors_in(text))

    def test_good_links_pass_in_every_shape(self) -> None:
        for shape in self.LINK_SHAPES:
            for url in self.GOOD_DESTINATIONS:
                text = shape.format(url=url)
                with self.subTest(text=text):
                    self.assertEqual(self.errors_in(text), [])

    def test_bad_links_in_json_strings_are_checked(self) -> None:
        for url in self.BAD_DESTINATIONS:
            for text in (
                '{{"canonicalUrl": "{url}"}}'.format(url=url),
                '{{"canonicalUrl": "{url}"}}'.format(url=url.replace("/", "\\/")),
                '{{"summary": "See {url} today."}}'.format(url=url),
            ):
                with self.subTest(text=text):
                    self.assertTrue(self.errors_in(text, "catalog/resources.v1.json"))

    def test_obfuscated_destinations_are_caught(self) -> None:
        for text in (
            "- [Source](https://bit&#46;ly/abc) - Data.",
            "- [Source](https://bit\\.ly/abc) - Data.",
            "- [Source](HTTPS://BIT.LY/abc) - Data.",
            "- [Source](https://bit.ly./abc) - Data.",
            "- [Source](https://example.com/%2E%2E/setup.exe) - Data.",
            "- [Source](https://example.com/?UTM_SOURCE=x) - Data.",
            '<a href="&#104;ttps://bit.ly/abc">x</a>',
            '<a href="https://example.com/?ref&#61;partner">x</a>',
        ):
            with self.subTest(text=text):
                self.assertTrue(self.errors_in(text))

    def test_escaped_parenthesis_does_not_hide_the_destination(self) -> None:
        line = "- [Odds](https://example.com/x&#41;?ref=partner) - Data."
        self.assertTrue(self.errors_in(line))

    def test_angle_destination_cannot_swallow_a_following_link(self) -> None:
        line = "- [](<x [rules](https://bit.ly/abc) <>) - Data."
        self.assertTrue(self.errors_in(line))

    def test_scheme_less_links_are_checked(self) -> None:
        for text in (
            "- www.draftkings.com - Odds.",
            "[odds]: http:draftkings.com",
            "[odds]: <https://bit.ly/abc>",
            '<a href="//sportsbook.fanduel.com/">Odds</a>',
            '<a href="javascript:alert(1)">x</a>',
            '<a href="https://bit\n.ly/abc">x</a>',
            '<img\n  src="https://192.0.2.1/p.png">',
        ):
            with self.subTest(text=text):
                self.assertTrue(self.errors_in(text))

    def test_relative_anchor_and_mail_links_are_not_flagged(self) -> None:
        for text in (
            "- [Contributing](contributing.md) - Rules.",
            "- [Top](#contents)",
            "- [Mail](mailto:maintainers@example.com)",
        ):
            with self.subTest(text=text):
                self.assertEqual(check_texts({"README.md": text}, None), [])

    def test_source_view_exception_is_anchored(self) -> None:
        for url in (
            "https://github.com/owner/blob/raw/main/tool.py",
            "https://github.com/owner/repo/blob/main/tool.py?raw=true",
            "https://github.com/owner/repo/releases/download/v1/blob/setup.exe",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_download_suffix_tricks_are_caught(self) -> None:
        for url in (
            "https://example.com/setup.exe;v=1",
            "https://example.com/setup.exe/",
            "https://example.com/get?file=setup.exe",
            "https://example.com/os.iso",
            "https://example.com/macro.xlsm",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_shortener_subdomains_and_redirectors_are_rejected(self) -> None:
        for url in (
            "https://www.tinyurl.com/abc",
            "https://www.google.com/url?q=https://draftkings.com",
            "https://www.google.co.uk/url?q=https://example.com",
            "https://l.facebook.com/l.php?u=https://example.com",
            "https://www.youtube.com/redirect?q=https://example.com",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_more_tracking_parameters_and_fragments(self) -> None:
        for url in (
            "https://example.com/?gbraid=1",
            "https://example.com/?wbraid=1",
            "https://example.com/?ttclid=1",
            "https://example.com/?twclid=1",
            "https://example.com/?li_fat_id=1",
            "https://example.com/?_gl=1",
            "https://example.com/?cjevent=1",
            "https://example.com/?awc=1",
            "https://example.com/?irgwc=1",
            "https://example.com/?clickref=1",
            "https://example.com/?btag=1",
            "https://example.com/page#utm_source=list",
            "https://www.amzn.com/dp/B000?tag=someone-20",
            "https://www.fanatics.com/nfl",
            "https://betparx.com/",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

    def test_sleeper_documentation_is_allowed(self) -> None:
        self.assertEqual(levels("https://docs.sleeper.com/")["error"], [])
        self.assertTrue(levels("https://sleeper.com/")["error"])

    def test_line_numbers_ignore_form_feeds(self) -> None:
        text = "intro\x0c still line one\n- [New](https://bit.ly/x) - Added.\n"
        findings = check_texts({"README.md": text}, None)
        self.assertEqual({f.line for f in findings}, {2})

    def test_annotation_properties_are_escaped(self) -> None:
        import contextlib
        import io

        from scripts.check_link_policy import report

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            report([Finding("error", "a,line=9:b.md", 1, "", "x")], github=True)
        self.assertIn("file=a%2Cline=9%3Ab.md,line=1::x", buffer.getvalue())

    def test_rejects_private_domain_suffixes_empty_labels_and_fragment_query_tracking(self) -> None:
        for url in (
            "https://evil.localhost/",
            "https://printer.local/",
            "https://metadata.google.internal/",
            "https://router.home.arpa/",
            "https://host.localdomain/",
            "https://example..com/",
            "https://.example.com/",
            "https://example.com/page#?utm_source=list",
            "https://example.com/page#/route?ref=partner",
            "https://example.com/page#section?foo?utm_source=list",
        ):
            with self.subTest(url=url):
                self.assertTrue(levels(url)["error"])

        self.assertEqual(
            levels("https://example.com/page#?utm_source=list&ref=partner")["error"],
            [
                "remove the tracking or referral parameter 'utm_source'",
                "remove the tracking or referral parameter 'ref'",
            ],
        )
        self.assertEqual(
            levels("https://example.com/page#/route?a=1&utm_source=list")["error"],
            ["remove the tracking or referral parameter 'utm_source'"],
        )
        self.assertEqual(
            levels("https://example.com/page#section?foo?utm_source=list")["error"],
            ["remove the tracking or referral parameter 'utm_source'"],
        )

    def test_catches_non_http_and_control_char_urls_in_json(self) -> None:
        for text in (
            '{"canonicalUrl": "javascript:alert(1)"}',
            '{"canonicalUrl": "//draftkings.com/"}',
            '{"canonicalUrl": "https://example.com/\\t?ref=partner"}',
        ):
            with self.subTest(text=text):
                self.assertTrue(self.errors_in(text, "catalog/resources.v1.json"))

    def test_cli_rejects_symlink_traversal_directory_and_invalid_base_ref(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "outside.md"
            outside.write_text("https://bit.ly/leaked-secret\n", encoding="utf-8")
            repo = base / "repo"
            repo.mkdir()
            (repo / "README.md").symlink_to(outside)
            (repo / "subdir").mkdir()

            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                rc = check_link_policy_main(["--root", str(repo), "README.md"])
            self.assertEqual(rc, 1)
            self.assertNotIn("leaked-secret", stdout.getvalue())
            self.assertIn("symlink", stderr.getvalue())

            stderr2 = io.StringIO()
            with redirect_stderr(stderr2):
                rc2 = check_link_policy_main(["--root", str(repo), "../outside.md"])
            self.assertEqual(rc2, 1)
            self.assertIn("escapes repository root", stderr2.getvalue())

            stderr3 = io.StringIO()
            with redirect_stderr(stderr3):
                rc3 = check_link_policy_main(["--root", str(repo), "subdir"])
            self.assertEqual(rc3, 1)
            self.assertIn("not a regular file", stderr3.getvalue())

            stderr4 = io.StringIO()
            with redirect_stderr(stderr4):
                rc4 = check_link_policy_main(
                    ["--root", str(Path(__file__).resolve().parents[1]), "--base-ref", "nonexistent-ref-xyz"]
                )
            self.assertEqual(rc4, 1)
            self.assertIn("unresolvable --base-ref", stderr4.getvalue())

if __name__ == "__main__":
    unittest.main()
