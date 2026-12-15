#!/usr/bin/env python3
"""Check new or changed catalog links against the submission link policy.

The check is offline: it reads URLs from the catalog files and never fetches them, so a
pull request cannot make the hosted workflow contact an untrusted address. It catches
link shapes that hide where a reader is sent or who is paid for the visit. It does not
prove that a source is trustworthy; maintainers still review each source.

Errors fail the check:
- anything other than credential-free HTTPS on the default port
- IP-address, single-label, or punycode hosts
- URL shorteners
- tracking, referral, affiliate, or promo query parameters
- sportsbook, betting-exchange, and prediction-market sites
- direct links to executable or script downloads

Warnings ask for maintainer review without failing:
- links to code hosts, notebooks, or archives (prefer the write-up or landing page)
- sign-up, login, pricing, or checkout pages
- pull requests that change workflows, scripts, tests, or repository settings files
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import html
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Final, Iterable
import urllib.parse

ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_FILES: Final[tuple[str, ...]] = (
    "README.md",
    "catalog/resources.v1.json",
    "catalog/resource-index.config.json",
)
# Bare URLs end at whitespace, angle brackets, quotes, or backticks. Apostrophes and
# parentheses are valid URL characters, so they are trimmed only when trailing.
BARE_URL_RE: Final = re.compile(r"""https?://[^\s<>"`]+""", re.IGNORECASE)
JSON_STRING_RE: Final = re.compile(r'"(?:[^"\\]|\\.)*"')
MARKDOWN_ESCAPE_RE: Final = re.compile(r"\\([!-/:-@\[-`{-~])")
TRAILING_PUNCTUATION: Final = ".,;:!?'*_~"

SHORTENER_HOSTS: Final[frozenset[str]] = frozenset(
    {
        "bit.ly", "bitly.com", "buff.ly", "cutt.ly", "dub.sh", "goo.gl", "is.gd",
        "lnkd.in", "ow.ly", "rb.gy", "rebrand.ly", "s.id", "shorturl.at", "t.co",
        "t.ly", "tiny.cc", "tinyurl.com", "trib.al", "v.gd", "amzn.to", "geni.us",
    }
)

# Registrable domains; subdomains match too.
GAMBLING_DOMAINS: Final[frozenset[str]] = frozenset(
    {
        "888sport.com", "bet365.com", "betfair.com", "betmgm.com", "betonline.ag",
        "betrivers.com", "betway.com", "bovada.lv", "caesars.com", "draftkings.com",
        "espnbet.com", "fanduel.com", "fliff.com", "hardrock.bet", "kalshi.com",
        "mybookie.ag", "novig.us", "pinnacle.com", "pointsbet.com", "polymarket.com",
        "prizepicks.com", "prophetx.co", "rebet.app", "sleeper.com", "stake.com",
        "stake.us", "thescore.bet", "underdogfantasy.com", "unibet.com",
        "williamhill.com",
    }
)

CODE_HOSTS: Final[frozenset[str]] = frozenset(
    {
        "github.com", "gist.github.com", "raw.githubusercontent.com", "gitlab.com",
        "bitbucket.org", "codeberg.org", "sourceforge.net", "colab.research.google.com",
        "kaggle.com", "huggingface.co", "observablehq.com", "replit.com",
    }
)

TRACKING_PARAMS: Final[frozenset[str]] = frozenset(
    {
        "_hsenc", "_hsmi", "aff", "aff_id", "affid", "affiliate", "affiliate_id",
        "campaign_id", "click_id", "clickid", "coupon", "dclid", "fbclid", "gclid",
        "igshid", "irclickid", "mc_cid", "mc_eid", "msclkid", "partner", "partner_id",
        "partnerid", "promo", "promo_code", "promocode", "ref", "ref_id", "ref_src",
        "referral", "referral_code", "referrer", "refid", "sub_id", "subid", "via",
        "yclid",
    }
)
TRACKING_PREFIXES: Final[tuple[str, ...]] = ("utm_", "pk_", "mtm_")

EXECUTABLE_SUFFIXES: Final[tuple[str, ...]] = (
    ".apk", ".appimage", ".bat", ".bin", ".cjs", ".cmd", ".command", ".deb", ".dmg",
    ".exe", ".hta", ".jar", ".js", ".mjs", ".msi", ".pkg", ".pl", ".ps1", ".psm1",
    ".py", ".rb", ".rpm", ".scr", ".sh", ".vbs", ".wsf",
)
# Source-view pages on these hosts show a file rather than download it; they get the
# code-host warning instead of the download error.
SOURCE_VIEW_RE: Final = re.compile(r"/(?:-/)?(?:blob|src)/")
SOURCE_VIEW_HOSTS: Final[frozenset[str]] = frozenset(
    {"github.com", "gitlab.com", "bitbucket.org", "codeberg.org"}
)
ARCHIVE_SUFFIXES: Final[tuple[str, ...]] = (
    ".7z", ".gz", ".ipynb", ".rar", ".tar", ".tgz", ".xz", ".zip",
)
GATED_PATH_RE: Final = re.compile(
    r"/(?:checkout|join|log-?in|pricing|register|sign-?in|sign-?up|subscribe)(?:/|$)",
    re.IGNORECASE,
)
SENSITIVE_PATH_PREFIXES: Final[tuple[str, ...]] = (".github/", "scripts/", "tests/")
SENSITIVE_FILES: Final[frozenset[str]] = frozenset(
    {"renovate.json", "AGENTS.md", "LICENSE", "LICENSE-CODE", "LICENSING.md"}
)


@dataclass(frozen=True)
class Finding:
    level: str  # "error" or "warning"
    path: str
    line: int
    url: str
    message: str


@dataclass(frozen=True)
class FoundUrl:
    path: str
    line: int
    url: str


def clean_url(raw: str) -> str:
    """Trim prose punctuation and unbalanced closing brackets from a bare URL."""
    url = raw
    while url:
        last = url[-1]
        if last in TRAILING_PUNCTUATION:
            url = url[:-1]
        elif last == ")" and url.count(")") > url.count("("):
            url = url[:-1]
        elif last == "]" and url.count("]") > url.count("["):
            url = url[:-1]
        else:
            break
    return url


def _bare_urls(text: str) -> list[str]:
    return [url for url in (clean_url(m.group(0)) for m in BARE_URL_RE.finditer(text)) if url]


def _markdown_destinations(line: str) -> tuple[list[str], str]:
    """Return inline link destinations and the line with those links blanked out.

    A destination runs to whitespace or to the closing parenthesis that balances the
    opening one, so apostrophes and nested parentheses stay part of the URL.
    """
    destinations: list[str] = []
    rest = list(line)
    index = 0
    while True:
        start = line.find("](", index)
        if start < 0:
            break
        cursor = start + 2
        while cursor < len(line) and line[cursor] in " \t":
            cursor += 1
        if cursor < len(line) and line[cursor] == "<":
            close = line.find(">", cursor + 1)
            if close < 0:
                index = cursor + 1
                continue
            destination = line[cursor + 1 : close]
            stop = close + 1
        else:
            begin = cursor
            depth = 0
            while cursor < len(line):
                char = line[cursor]
                if char == "\\" and cursor + 1 < len(line):
                    cursor += 2
                    continue
                if char.isspace():
                    break
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        break
                    depth -= 1
                cursor += 1
            destination = line[begin:cursor]
            stop = cursor
        destinations.append(MARKDOWN_ESCAPE_RE.sub(r"\1", destination))
        for position in range(start, stop):
            rest[position] = " "
        index = max(stop, start + 2)
    return destinations, "".join(rest)


def _markdown_urls(line: str) -> list[str]:
    # Readers follow the rendered link, so decode character references (&amp;) first.
    destinations, rest = _markdown_destinations(html.unescape(line))
    urls = [d for d in destinations if d.lower().startswith(("http://", "https://"))]
    urls.extend(MARKDOWN_ESCAPE_RE.sub(r"\1", url) for url in _bare_urls(rest))
    return urls


def _json_urls(line: str) -> list[str]:
    urls: list[str] = []
    for match in JSON_STRING_RE.finditer(line):
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            value = match.group(0)[1:-1]
        if value.lower().startswith(("http://", "https://")) and not any(
            char.isspace() for char in value
        ):
            urls.append(value)
        else:
            urls.extend(_bare_urls(value))
    return urls


def extract_urls(path: str, text: str) -> list[FoundUrl]:
    reader = _json_urls if path.lower().endswith(".json") else _markdown_urls
    found: list[FoundUrl] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for url in reader(line):
            found.append(FoundUrl(path, line_number, url))
    return found


def _domain_matches(host: str, domains: Iterable[str]) -> str | None:
    for domain in domains:
        if host == domain or host.endswith("." + domain):
            return domain
    return None


def _looks_like_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        return True
    # Browsers also read shorthand IPv4 (127.1, 0x7f.1, 2130706433) as an address
    # whenever the last label is numeric.
    last = host.rsplit(".", 1)[-1]
    return bool(re.fullmatch(r"[0-9]+|0x[0-9a-f]*", last))


def check_url(found: FoundUrl) -> list[Finding]:
    findings: list[Finding] = []

    def add(level: str, message: str) -> None:
        findings.append(Finding(level, found.path, found.line, found.url, message))

    if "\\" in found.url:
        # Browsers read a backslash as a slash, so the visible host may not be the real one.
        add("error", "remove backslashes from the URL")
        return findings
    try:
        parts = urllib.parse.urlsplit(found.url)
        port = parts.port
    except ValueError:
        add("error", "URL could not be parsed")
        return findings

    host = (parts.hostname or "").lower().rstrip(".")
    if "%" in host:
        # Browsers decode %62it.ly to bit.ly; the policy needs the plain host.
        add("error", "write the host without percent-encoding")
        return findings
    if parts.scheme.lower() != "https":
        add("error", "use HTTPS")
    if parts.username or parts.password:
        add("error", "remove credentials from the URL")
    if port not in (None, 443):
        add("error", "use the default HTTPS port")
    if not host:
        add("error", "URL has no host")
        return findings
    if _looks_like_ip(host):
        add("error", "link to a named site, not an IP address")
    if "." not in host:
        add("error", "link to a public domain name")
    if not host.isascii() or any(label.startswith("xn--") for label in host.split(".")):
        add("error", "internationalized (punycode) hosts need manual review; use the canonical ASCII domain")
    if host in SHORTENER_HOSTS:
        add("error", "expand the link shortener to the canonical URL")
    gambling = _domain_matches(host, GAMBLING_DOMAINS)
    if gambling:
        add("error", f"sportsbook or betting sites are not listed ({gambling})")

    for key, _value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True):
        name = key.lower()
        if name in TRACKING_PARAMS or name.startswith(TRACKING_PREFIXES) or (
            name == "tag" and "amazon." in host
        ):
            add("error", f"remove the tracking or referral parameter '{key}'")

    path = urllib.parse.unquote(parts.path).lower()
    source_view = host in SOURCE_VIEW_HOSTS and SOURCE_VIEW_RE.search(path)
    if path.endswith(EXECUTABLE_SUFFIXES) and not source_view:
        add("error", "do not link directly to executable or script downloads")
    elif path.endswith(ARCHIVE_SUFFIXES):
        add("warning", "direct file download; prefer the landing or documentation page")

    code_host = _domain_matches(host, CODE_HOSTS)
    if code_host:
        add(
            "warning",
            f"links to code or notebooks ({code_host}); confirm a write-up or landing page "
            "is not the better canonical link and that readers are not asked to run code",
        )
    if GATED_PATH_RE.search(path):
        add("warning", "sign-up, login, pricing, or checkout page; check for paid or gated access")
    return findings


def check_texts(
    files: dict[str, str], base_files: dict[str, str] | None
) -> list[Finding]:
    """Check URLs in files; with base files, only URLs absent from the base."""
    known: set[str] = set()
    if base_files is not None:
        for path, text in base_files.items():
            known.update(item.url for item in extract_urls(path, text))
    findings: list[Finding] = []
    seen: set[str] = set()
    for path, text in files.items():
        for item in extract_urls(path, text):
            if item.url in known or item.url in seen:
                continue
            seen.add(item.url)
            findings.extend(check_url(item))
    return findings


def sensitive_changes(changed_paths: Iterable[str]) -> list[Finding]:
    findings = []
    for path in sorted(set(changed_paths)):
        if path.startswith(SENSITIVE_PATH_PREFIXES) or path in SENSITIVE_FILES:
            findings.append(
                Finding(
                    "warning",
                    path,
                    1,
                    "",
                    "this change touches workflows, scripts, tests, or repository settings; "
                    "review it line by line before approving any workflow run or merge",
                )
            )
    return findings


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


def _read_base(base_ref: str, paths: Iterable[str]) -> dict[str, str]:
    base: dict[str, str] = {}
    for path in paths:
        result = _git("show", f"{base_ref}:{path}")
        base[path] = result.stdout if result.returncode == 0 else ""
    return base


def _annotation_value(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def report(findings: list[Finding], github: bool) -> None:
    for finding in findings:
        subject = f" {finding.url}" if finding.url else ""
        if github:
            print(
                f"::{finding.level} file={_annotation_value(finding.path)},"
                f"line={finding.line}::{_annotation_value(finding.message + subject)}"
            )
        else:
            print(
                f"{finding.path}:{finding.line}: {finding.level}: {finding.message}{subject}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", default=list(DEFAULT_FILES))
    parser.add_argument(
        "--base-ref",
        help="Git revision to compare against; only URLs absent there are checked.",
    )
    args = parser.parse_args(argv)

    files = {}
    for name in args.files:
        file_path = ROOT / name
        files[name] = file_path.read_text(encoding="utf-8") if file_path.exists() else ""

    base_files = _read_base(args.base_ref, args.files) if args.base_ref else None
    findings = check_texts(files, base_files)
    if args.base_ref:
        diff = _git("diff", "--name-only", args.base_ref, "HEAD")
        if diff.returncode == 0:
            findings.extend(sensitive_changes(diff.stdout.split()))

    report(findings, github=os.environ.get("GITHUB_ACTIONS") == "true")
    errors = sum(1 for finding in findings if finding.level == "error")
    warnings = len(findings) - errors
    scope = "new or changed links" if args.base_ref else "all links"
    print(f"Link policy: {errors} error(s), {warnings} warning(s) in {scope}.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
