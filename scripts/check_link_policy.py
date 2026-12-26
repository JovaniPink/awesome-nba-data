#!/usr/bin/env python3
"""Check new or changed catalog links against the submission link policy.

The check is offline: it reads links from the catalog files and never fetches them, so a
pull request cannot make the hosted workflow contact an untrusted address. It reads links
the way GitHub and browsers do (Markdown inline and reference links, www autolinks, bare
URLs, HTML link attributes, and decoded JSON strings) and catches link shapes that hide
where a reader is sent or who is paid for the visit. It does not prove that a source is
trustworthy; maintainers still review each source.

Errors fail the check:
- anything other than credential-free https:// links on the default port, including
  http, protocol-relative, javascript, and data links
- IP-address, numeric, single-label, punycode, or percent-encoded hosts, and backslashes
- URL shorteners and known open redirectors
- tracking, referral, affiliate, or promo parameters in the query or fragment
- sportsbook, betting-exchange, and prediction-market sites
- direct links to executable, installer, or script downloads

Warnings ask for maintainer review without failing:
- links to code hosts, notebooks, or archives (prefer the write-up or landing page)
- sign-up, login, pricing, or checkout pages
- links that carry another address in their query
- pull requests that change workflows, scripts, tests, or repository settings files

CI runs the base branch's copy of this script, so a pull request cannot switch the check
off by editing it. A pull request that edits a workflow can still change what CI runs,
so maintainers review those changes line by line.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import html
from html.parser import HTMLParser
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Final, Iterable
import urllib.parse

DEFAULT_ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_FILES: Final[tuple[str, ...]] = (
    "README.md",
    "catalog/resources.v1.json",
    "catalog/resource-index.config.json",
)

# Bare URLs end at whitespace, angle brackets, quotes, or backticks. Apostrophes and
# parentheses are valid URL characters, so they are trimmed only when trailing.
BARE_URL_RE: Final = re.compile(r"""https?://[^\s<>"`]+""", re.IGNORECASE)
# GitHub autolinks www. addresses without a scheme and sends readers to http://.
WWW_AUTOLINK_RE: Final = re.compile(r"""(?<![\w./@:-])www\.[^\s<>"`]+""", re.IGNORECASE)
REFERENCE_DEFINITION_RE: Final = re.compile(
    r"""^ {0,3}\[(?:[^\]\\]|\\.)+\]:[ \t]*(<[^<>\n]*>|\S+)"""
)
JSON_STRING_RE: Final = re.compile(r'"(?:[^"\\]|\\.)*"')
JSON_URL_LIKE_RE: Final = re.compile(
    r"^\s*(?:https?://|//|(?:javascript|data|vbscript|file|ftp):)", re.IGNORECASE
)
RESERVED_PRIVATE_DOMAINS: Final[frozenset[str]] = frozenset(
    {"home.arpa", "internal", "local", "localdomain", "localhost"}
)
MARKDOWN_ESCAPE_RE: Final = re.compile(r"\\([!-/:-@\[-`{-~])")
SCHEME_RE: Final = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
TRAILING_PUNCTUATION: Final = ".,;:!?'*_~"
LINK_ATTRIBUTES: Final[frozenset[str]] = frozenset(
    {"action", "background", "cite", "data", "formaction", "href", "poster", "src"}
)

SHORTENER_HOSTS: Final[frozenset[str]] = frozenset(
    {
        "amzn.to", "bit.ly", "bitly.com", "buff.ly", "cutt.ly", "dub.sh", "geni.us",
        "goo.gl", "is.gd", "lnkd.in", "ow.ly", "rb.gy", "rebrand.ly", "s.id",
        "shorturl.at", "t.co", "t.ly", "tiny.cc", "tinyurl.com", "trib.al", "v.gd",
    }
)
# (domain, path prefix) pairs that forward readers to an address given in the query.
REDIRECTOR_PATHS: Final[tuple[tuple[str, str], ...]] = (
    ("google.com", "/url"),
    ("href.li", "/"),
    ("l.facebook.com", "/"),
    ("l.instagram.com", "/"),
    ("lm.facebook.com", "/"),
    ("out.reddit.com", "/"),
    ("safelinks.protection.outlook.com", "/"),
    ("t.umblr.com", "/redirect"),
    ("youtube.com", "/redirect"),
)
GOOGLE_COUNTRY_HOST_RE: Final = re.compile(r"(?:www\.)?google\.(?:com?\.)?[a-z]{2,3}")

# Registrable domains; subdomains match too.
GAMBLING_DOMAINS: Final[frozenset[str]] = frozenset(
    {
        "888sport.com", "bet365.com", "betfair.com", "betmgm.com", "betonline.ag",
        "betparx.com", "betrivers.com", "betway.com", "bovada.lv", "caesars.com",
        "draftkings.com", "espnbet.com", "fanatics.com", "fanduel.com", "fliff.com",
        "hardrock.bet", "kalshi.com", "mybookie.ag", "novig.us", "pinnacle.com",
        "pointsbet.com", "polymarket.com", "prizepicks.com", "prophetx.co",
        "rebet.app", "sleeper.com", "stake.com", "stake.us", "thescore.bet",
        "underdogfantasy.com", "unibet.com", "williamhill.com",
    }
)
# Documentation hosts on otherwise blocked domains.
GAMBLING_ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({"docs.sleeper.com"})

CODE_HOSTS: Final[frozenset[str]] = frozenset(
    {
        "bitbucket.org", "codeberg.org", "colab.research.google.com",
        "gist.github.com", "github.com", "gitlab.com", "huggingface.co",
        "kaggle.com", "observablehq.com", "raw.githubusercontent.com",
        "replit.com", "sourceforge.net",
    }
)

TRACKING_PARAMS: Final[frozenset[str]] = frozenset(
    {
        "_gl", "_hsenc", "_hsmi", "aff", "aff_id", "affid", "affiliate",
        "affiliate_id", "awc", "btag", "campaign_id", "cjevent", "click_id",
        "clickid", "clickref", "coupon", "dclid", "fbclid", "gbraid", "gclid",
        "igshid", "irclickid", "irgwc", "li_fat_id", "mc_cid", "mc_eid", "msclkid",
        "partner", "partner_id", "partnerid", "promo", "promo_code", "promocode",
        "ref", "ref_id", "ref_src", "referral", "referral_code", "referrer", "refid",
        "sub_id", "subid", "ttclid", "twclid", "via", "wbraid", "yclid",
    }
)
TRACKING_PREFIXES: Final[tuple[str, ...]] = ("mtm_", "pk_", "utm_")
AMAZON_HOST_RE: Final = re.compile(r"(?:^|\.)(?:amazon|amzn)\.")

EXECUTABLE_SUFFIXES: Final[tuple[str, ...]] = (
    ".apk", ".appimage", ".appx", ".bat", ".bin", ".cjs", ".cmd", ".command",
    ".deb", ".dll", ".dmg", ".docm", ".exe", ".hta", ".img", ".iso", ".jar", ".js",
    ".lnk", ".mjs", ".msi", ".msix", ".pkg", ".pl", ".ps1", ".psm1", ".py", ".rb",
    ".reg", ".rpm", ".scpt", ".scr", ".sh", ".vbs", ".vhd", ".wsf", ".xlsm",
)
ARCHIVE_SUFFIXES: Final[tuple[str, ...]] = (
    ".7z", ".gz", ".ipynb", ".rar", ".tar", ".tgz", ".xz", ".zip",
)
# Source-view pages show a file rather than download it, so they get the code-host
# warning instead of the download error. Only owner/repo/blob/... counts, so a
# repository named "blob" does not qualify, and ?raw= or ?download= turns it off.
SOURCE_VIEW_RE: Final = re.compile(r"^/[^/]+/[^/]+/(?:-/)?(?:blob|src)/")
SOURCE_VIEW_HOSTS: Final[frozenset[str]] = frozenset(
    {"bitbucket.org", "codeberg.org", "github.com", "gitlab.com"}
)
DOWNLOAD_QUERY_KEYS: Final[frozenset[str]] = frozenset({"dl", "download", "raw"})
GATED_PATH_RE: Final = re.compile(
    r"/(?:checkout|join|log-?in|pricing|register|sign-?in|sign-?up|subscribe)(?:/|$)",
    re.IGNORECASE,
)
SENSITIVE_PATH_PREFIXES: Final[tuple[str, ...]] = (".github/", "scripts/", "tests/")
SENSITIVE_FILES: Final[frozenset[str]] = frozenset(
    {"AGENTS.md", "LICENSE", "LICENSE-CODE", "LICENSING.md", "renovate.json"}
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
    urls = [clean_url(m.group(0)) for m in BARE_URL_RE.finditer(text)]
    for match in WWW_AUTOLINK_RE.finditer(text):
        cleaned = clean_url(match.group(0))
        if "." in cleaned[4:]:
            urls.append("http://" + cleaned)
    return [url for url in urls if url]


def _decode_destination(destination: str) -> str:
    # CommonMark resolves backslash escapes and character references inside a
    # destination only after finding where the destination ends.
    return html.unescape(MARKDOWN_ESCAPE_RE.sub(r"\1", destination))


def _markdown_destinations(line: str) -> list[str]:
    """Return the decoded destinations of inline links and images on a raw line.

    A destination runs to whitespace or to the closing parenthesis that balances the
    opening one, so apostrophes and nested parentheses stay part of the URL. An
    angle-bracket destination ends at the first ">" and may not contain "<".
    """
    destinations: list[str] = []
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
            body = line[cursor + 1 : close] if close >= 0 else ""
            if close >= 0 and "<" not in body:
                destinations.append(_decode_destination(body))
                index = close + 1
            else:
                index = cursor + 1
            continue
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
        if cursor > begin:
            destinations.append(_decode_destination(line[begin:cursor]))
        index = max(cursor, start + 2)
    return destinations


def _markdown_urls(line: str) -> list[str]:
    urls = _markdown_destinations(line)
    match = REFERENCE_DEFINITION_RE.match(line)
    if match:
        destination = match.group(1)
        if destination.startswith("<") and destination.endswith(">"):
            destination = destination[1:-1]
        urls.append(_decode_destination(destination))
    # Also scan the whole decoded line, so a malformed or swallowed link still has
    # its address checked. Splitting at "](" keeps adjacent links such as a badge
    # inside a link from running together.
    urls.extend(_bare_urls(html.unescape(line).replace("](", "] (")))
    return urls


class _LinkAttributeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line = self.getpos()[0]
        for name, value in attrs:
            if name.lower() in LINK_ATTRIBUTES and value is not None:
                # Browsers drop tabs and newlines inside URLs.
                cleaned = re.sub(r"[\t\n\r]", "", value).strip()
                if cleaned:
                    self.found.append((line, cleaned))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def _html_links(text: str) -> list[tuple[int, str]]:
    parser = _LinkAttributeParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML must not stop the other checks
        pass
    return parser.found


def _json_urls(line: str) -> list[str]:
    urls: list[str] = []
    for match in JSON_STRING_RE.finditer(line):
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            value = match.group(0)[1:-1]
        if not isinstance(value, str):
            continue
        if JSON_URL_LIKE_RE.match(value):
            urls.append(value)
        else:
            urls.extend(_bare_urls(value))
    return urls


def _split_lines(text: str) -> list[str]:
    # Only "\n" ends a line for git and GitHub; str.splitlines() also breaks on form
    # feeds and other separators, which would shift the reported line numbers.
    return text.split("\n")


def extract_urls(path: str, text: str) -> list[FoundUrl]:
    found: list[FoundUrl] = []
    seen: set[tuple[int, str]] = set()

    def add(line_number: int, url: str) -> None:
        key = (line_number, url)
        if url and key not in seen:
            seen.add(key)
            found.append(FoundUrl(path, line_number, url))

    if path.lower().endswith(".json"):
        for line_number, line in enumerate(_split_lines(text), start=1):
            for url in _json_urls(line):
                add(line_number, url)
        return found
    for line_number, line in enumerate(_split_lines(text), start=1):
        for url in _markdown_urls(line):
            add(line_number, url)
    for line_number, url in _html_links(text):
        add(line_number, url)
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


def _is_redirector(host: str, path: str) -> bool:
    for domain, prefix in REDIRECTOR_PATHS:
        if (host == domain or host.endswith("." + domain)) and path.startswith(prefix):
            return True
    return bool(GOOGLE_COUNTRY_HOST_RE.fullmatch(host)) and path.startswith("/url")


def _last_segment(path: str) -> str:
    """Return the last non-empty path segment without ;parameters."""
    segments = [segment.split(";", 1)[0] for segment in path.split("/")]
    segments = [segment for segment in segments if segment]
    return segments[-1] if segments else ""


def check_url(found: FoundUrl) -> list[Finding]:
    findings: list[Finding] = []

    def add(level: str, message: str) -> None:
        findings.append(Finding(level, found.path, found.line, found.url, message))

    url = found.url.strip()
    if not url or url.startswith("#"):
        return findings
    if any(ord(char) < 0x20 or char.isspace() for char in url):
        add("error", "remove spaces and control characters from the link")
        return findings
    if "\\" in url:
        # Browsers read a backslash as a slash, so the visible host may not be the real one.
        add("error", "remove backslashes from the URL")
        return findings
    scheme_match = SCHEME_RE.match(url)
    if not scheme_match:
        if url.startswith("//"):
            add("error", "write the full https:// address, not a protocol-relative link")
        # Anything else is a path inside this repository.
        return findings
    scheme = scheme_match.group(1).lower()
    if scheme == "mailto":
        return findings
    if scheme != "https":
        add("error", "use HTTPS")
        return findings
    if not url[len(scheme_match.group(0)) :].startswith("//"):
        add("error", "write the full https:// address")
        return findings

    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        add("error", "URL could not be parsed")
        return findings

    host = (parts.hostname or "").lower().rstrip(".")
    if "%" in host:
        # Browsers decode %62it.ly to bit.ly; the policy needs the plain host.
        add("error", "write the host without percent-encoding")
        return findings
    if parts.username or parts.password or "@" in parts.netloc:
        add("error", "remove credentials from the URL")
    if port not in (None, 443):
        add("error", "use the default HTTPS port")
    if not host:
        add("error", "URL has no host")
        return findings
    if _looks_like_ip(host):
        add("error", "link to a named site, not an IP address")
    if "." not in host or "" in host.split(".") or _domain_matches(host, RESERVED_PRIVATE_DOMAINS):
        add("error", "link to a public domain name")
    if not host.isascii() or any(label.startswith("xn--") for label in host.split(".")):
        add("error", "internationalized (punycode) hosts need manual review; use the canonical ASCII domain")
    if _domain_matches(host, SHORTENER_HOSTS):
        add("error", "expand the link shortener to the canonical URL")
    path = urllib.parse.unquote(parts.path)
    if _is_redirector(host, path):
        add("error", "link to the destination directly, not through a redirect service")
    gambling = None if host in GAMBLING_ALLOWED_HOSTS else _domain_matches(host, GAMBLING_DOMAINS)
    if gambling:
        add("error", f"sportsbook or betting sites are not listed ({gambling})")

    query_pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    fragment_pairs = [
        pair
        for source in parts.fragment.split("?")
        if "=" in source
        for pair in urllib.parse.parse_qsl(source, keep_blank_values=True)
    ]
    for key, _value in query_pairs + fragment_pairs:
        name = key.lower()
        if name in TRACKING_PARAMS or name.startswith(TRACKING_PREFIXES) or (
            name == "tag" and AMAZON_HOST_RE.search(host)
        ):
            add("error", f"remove the tracking or referral parameter '{key}'")
    if any(
        value.lower().startswith(("http://", "https://", "//", "www."))
        for _key, value in query_pairs
    ):
        add("warning", "this link carries another address in its query; make sure it is not a redirect")

    lower_path = path.lower()
    last_segment = _last_segment(lower_path)
    query_keys = {key.lower() for key, _value in query_pairs}
    source_view = bool(
        host in SOURCE_VIEW_HOSTS
        and SOURCE_VIEW_RE.search(lower_path)
        and not (query_keys & DOWNLOAD_QUERY_KEYS)
    )
    query_download = any(
        _last_segment(value.lower()).endswith(EXECUTABLE_SUFFIXES)
        for _key, value in query_pairs
    )
    if (last_segment.endswith(EXECUTABLE_SUFFIXES) and not source_view) or query_download:
        add("error", "do not link directly to executable or script downloads")
    elif last_segment.endswith(ARCHIVE_SUFFIXES):
        add("warning", "direct file download; prefer the landing or documentation page")

    code_host = _domain_matches(host, CODE_HOSTS)
    if code_host:
        add(
            "warning",
            f"links to code or notebooks ({code_host}); confirm a write-up or landing page "
            "is not the better canonical link and that readers are not asked to run code",
        )
    if GATED_PATH_RE.search(lower_path):
        add("warning", "sign-up, login, pricing, or checkout page; check for paid or gated access")
    return findings


def check_texts(
    files: dict[str, str], base_files: dict[str, str] | None
) -> list[Finding]:
    """Check links in files; with base files, only links absent from the base."""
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


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def _read_base(root: Path, base_ref: str, paths: Iterable[str]) -> dict[str, str]:
    base: dict[str, str] = {}
    for path in paths:
        result = _git(root, "cat-file", "-p", f"{base_ref}:{path}")
        base[path] = result.stdout if result.returncode == 0 else ""
    return base


def changed_paths(root: Path, base_ref: str) -> list[str]:
    result = _git(root, "diff", "-z", "--name-only", base_ref, "HEAD")
    if result.returncode != 0:
        return []
    return [path for path in result.stdout.split("\0") if path]


def _escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(text: str) -> str:
    return _escape_data(text).replace(":", "%3A").replace(",", "%2C")


def report(findings: list[Finding], github: bool) -> None:
    for finding in findings:
        subject = f" {finding.url}" if finding.url else ""
        if github:
            print(
                f"::{finding.level} file={_escape_property(finding.path)},"
                f"line={finding.line}::{_escape_data(finding.message + subject)}"
            )
        else:
            print(f"{finding.path}:{finding.line}: {finding.level}: {finding.message}{subject}")


def _resolve_repo_input(root: Path, name: str) -> Path:
    rel = Path(name)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"path escapes repository root: {name}")
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"refusing symlink input: {name}")
    resolved = current.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"path escapes repository root: {name}")
    if current.exists() and not current.is_file():
        raise ValueError(f"path is not a regular file: {name}")
    return current


def _verify_base_ref(root: Path, base_ref: str) -> None:
    result = _git(root, "rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}")
    if result.returncode != 0:
        raise ValueError(f"unknown or unresolvable --base-ref: {base_ref}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", default=list(DEFAULT_FILES))
    parser.add_argument(
        "--base-ref",
        help="Git revision to compare against; only links absent there are checked.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_ROOT,
        help="Repository to check (default: the repository that holds this script).",
    )
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        files = {}
        for name in args.files:
            file_path = _resolve_repo_input(root, name)
            files[name] = file_path.read_text(encoding="utf-8") if file_path.exists() else ""

        if args.base_ref:
            _verify_base_ref(root, args.base_ref)
        base_files = _read_base(root, args.base_ref, args.files) if args.base_ref else None
        findings = check_texts(files, base_files)
        if args.base_ref:
            findings.extend(sensitive_changes(changed_paths(root, args.base_ref)))
    except (OSError, ValueError, UnicodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    report(findings, github=os.environ.get("GITHUB_ACTIONS") == "true")
    errors = sum(1 for finding in findings if finding.level == "error")
    warnings = len(findings) - errors
    scope = "new or changed links" if args.base_ref else "all links"
    print(f"Link policy: {errors} error(s), {warnings} warning(s) in {scope}.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
