"""Security invariants for the repository and its CI workflow.

These tests run offline on the files in the checkout. They guard the parts of the
repository that a pull request could use to run code, leak credentials, or mislead a
reviewer: workflow triggers and permissions, pinned actions, shell interpolation, file
modes, committed secrets, and characters that render differently than they read.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = ROOT / ".github" / "workflows"

ALLOWED_TRIGGERS = frozenset({"pull_request", "push", "workflow_dispatch", "schedule"})
FULL_SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}(?:\s+#.*)?$")

# Credential shapes. Each pattern is written so that its own source text cannot match it.
SECRET_PATTERNS = {
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    "AWS access key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "Slack token": re.compile(r"\bxox[abposr]-[0-9A-Za-z-]{10,}"),
    "Stripe key": re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}"),
    "OpenAI or Anthropic key": re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"),
    "private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    "credentials in a URL": re.compile(r"https?://[^\s/:@]+:[^\s/@]+@(?P<host>[^\s/\"'<>]+)"),
}
# RFC 2606 and RFC 6761 names that tests use for made-up addresses.
RESERVED_HOST_RE = re.compile(
    r"(?:^|\.)(?:example\.(?:com|org|net)|example|test|invalid|localhost)$", re.IGNORECASE
)


def _secret_matches(label: str, text: str) -> list[str]:
    found = []
    for match in SECRET_PATTERNS[label].finditer(text):
        host = match.groupdict().get("host")
        if host and RESERVED_HOST_RE.search(host.split(":")[0].rstrip(".,;)")):
            continue
        found.append(f"{label} at offset {match.start()}")
    return found

# Characters that change how text renders without being visible (Trojan Source,
# CVE-2021-42574) or that hide content from a reviewer.
HIDDEN_CHARACTERS = {
    **{chr(code): f"U+{code:04X} bidirectional control" for code in range(0x202A, 0x202F)},
    **{chr(code): f"U+{code:04X} bidirectional isolate" for code in range(0x2066, 0x206A)},
    "\u200b": "U+200B zero-width space",
    "\u200c": "U+200C zero-width non-joiner",
    "\u200d": "U+200D zero-width joiner",
    "\u2060": "U+2060 word joiner",
    "\ufeff": "U+FEFF byte order mark",
    "\u00ad": "U+00AD soft hyphen",
}


def _tracked_files() -> list[tuple[str, str]]:
    """Return (mode, path) for every tracked file, or skip outside a git checkout."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "-s", "-z"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise unittest.SkipTest(f"not a git checkout: {error}") from error
    entries = []
    for record in result.stdout.split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        entries.append((meta.split()[0], path))
    return entries


def _tracked_text() -> list[tuple[str, str]]:
    texts = []
    for _mode, path in _tracked_files():
        data = (ROOT / path).read_bytes()
        if b"\0" in data:
            continue
        texts.append((path, data.decode("utf-8", errors="replace")))
    return texts


def _workflow_files() -> list[Path]:
    return sorted(WORKFLOW_DIR.glob("*.y*ml"))


def _run_blocks(text: str) -> list[tuple[int, str]]:
    """Return (line number, script) for every `run:` value in a workflow."""
    lines = text.split("\n")
    blocks: list[tuple[int, str]] = []
    index = 0
    while index < len(lines):
        match = re.match(r"^(\s*)(?:-\s+)?run:\s*(.*)$", lines[index])
        if not match:
            index += 1
            continue
        indent = len(match.group(1))
        value = match.group(2).strip()
        start = index + 1
        if value and value[0] not in "|>":
            blocks.append((start, value))
            index += 1
            continue
        body = []
        index += 1
        while index < len(lines):
            line = lines[index]
            if line.strip() and len(line) - len(line.lstrip()) <= indent:
                break
            body.append(line)
            index += 1
        blocks.append((start, "\n".join(body)))
    return blocks


def _triggers(text: str) -> set[str]:
    lines = text.split("\n")
    for number, line in enumerate(lines):
        match = re.match(r"^(?:on|\"on\"|'on'|true):\s*(.*)$", line)
        if not match:
            continue
        inline = match.group(1).strip()
        if inline:
            return {item.strip(" []") for item in inline.split(",") if item.strip(" []")}
        found = set()
        for following in lines[number + 1 :]:
            if following.strip() and not following.startswith(" "):
                break
            key = re.match(r"^  ([A-Za-z_]+):?\s*$", following) or re.match(
                r"^  ([A-Za-z_]+):", following
            )
            if key:
                found.add(key.group(1))
        return found
    return set()


class WorkflowSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflows = {path.name: path.read_text(encoding="utf-8") for path in _workflow_files()}
        self.assertTrue(self.workflows, "expected at least one workflow")

    def test_only_untrusted_safe_triggers_are_used(self) -> None:
        # pull_request_target and workflow_run run with secrets and write tokens on
        # code a pull request controls.
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                triggers = _triggers(text)
                self.assertTrue(triggers, "could not read the workflow triggers")
                self.assertLessEqual(triggers, ALLOWED_TRIGGERS)

    def test_token_is_read_only(self) -> None:
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                self.assertRegex(text, r"(?m)^permissions:\s*\n  contents: read\s*$")
                self.assertNotRegex(text, r"(?m)^\s*[\w-]+:\s*write\b")
                self.assertNotIn("write-all", text)

    def test_workflows_use_no_secrets(self) -> None:
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                self.assertNotIn("secrets.", text)

    def test_actions_are_pinned_to_full_commit_shas(self) -> None:
        for name, text in self.workflows.items():
            for line in text.split("\n"):
                match = re.match(r"^\s*(?:-\s+)?uses:\s*(.+)$", line)
                if not match:
                    continue
                with self.subTest(workflow=name, uses=match.group(1)):
                    self.assertRegex(match.group(1).strip(), FULL_SHA_RE)

    def test_shell_steps_do_not_interpolate_expressions(self) -> None:
        # ${{ }} inside run: is pasted into the script before the shell parses it, so a
        # branch name or title can inject commands. Pass values through env instead.
        for name, text in self.workflows.items():
            for line_number, script in _run_blocks(text):
                with self.subTest(workflow=name, line=line_number):
                    self.assertNotIn("${{", script)

    def test_checkout_does_not_keep_credentials(self) -> None:
        for name, text in self.workflows.items():
            if "actions/checkout@" not in text:
                continue
            with self.subTest(workflow=name):
                self.assertRegex(text, r"persist-credentials:\s*false")

    def test_jobs_have_timeouts(self) -> None:
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                jobs = len(re.findall(r"(?m)^  [A-Za-z0-9_-]+:\s*$", text.split("\njobs:", 1)[-1]))
                timeouts = len(re.findall(r"(?m)^    timeout-minutes:\s*\d+", text))
                self.assertGreaterEqual(timeouts, jobs)

    def test_link_policy_runs_the_base_branch_copy(self) -> None:
        text = (WORKFLOW_DIR / "validate.yml").read_text(encoding="utf-8")
        self.assertIn("HEAD^1:scripts/check_link_policy.py", text)
        self.assertIn('python -I "$checker"', text)
        self.assertIn("--base-ref HEAD^1", text)
        self.assertIn("fetch-depth: 2", text)

    def test_run_block_parser_finds_inline_and_block_scripts(self) -> None:
        sample = "steps:\n  - run: echo ${{ x }}\n  - name: b\n    run: |\n      one\n      two\n  - name: c\n"
        self.assertEqual(
            _run_blocks(sample), [(2, "echo ${{ x }}"), (4, "      one\n      two")]
        )


class TrackedFileSecurityTests(unittest.TestCase):
    def test_tracked_files_are_plain_non_executable_files(self) -> None:
        # No symlinks (which can point CI at files outside the checkout), submodules, or
        # executables; scripts run through python explicitly.
        for mode, path in _tracked_files():
            with self.subTest(path=path):
                self.assertEqual(mode, "100644")

    def test_no_credentials_are_committed(self) -> None:
        for path, text in _tracked_text():
            for label in SECRET_PATTERNS:
                with self.subTest(path=path, kind=label):
                    self.assertEqual(_secret_matches(label, text), [])

    def test_no_hidden_or_direction_changing_characters(self) -> None:
        for path, text in _tracked_text():
            with self.subTest(path=path):
                found = sorted({name for char, name in HIDDEN_CHARACTERS.items() if char in text})
                self.assertEqual(found, [])

    def test_no_control_characters_in_text_files(self) -> None:
        allowed = {"\t", "\n", "\r"}
        for path, text in _tracked_text():
            with self.subTest(path=path):
                bad = sorted({f"U+{ord(c):04X}" for c in text if ord(c) < 0x20 and c not in allowed})
                self.assertEqual(bad, [])

    def test_secret_patterns_catch_known_shapes(self) -> None:
        samples = {
            "GitHub token": "gh" + "p_" + "a" * 36,
            "AWS access key": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
            "Google API key": "AI" + "za" + "B" * 35,
            "Slack token": "xo" + "xb-" + "1234567890-abc",
            "Stripe key": "sk" + "_live_" + "c" * 24,
            "OpenAI or Anthropic key": "sk" + "-ant-" + "d" * 40,
            "private key block": "-----BEGIN " + "RSA PRIVATE KEY-----",
            "credentials in a URL": "https://" + "user:pass" + "@data.gov/",
        }
        for label, sample in samples.items():
            with self.subTest(kind=label):
                self.assertTrue(_secret_matches(label, sample))
        self.assertEqual(_secret_matches("credentials in a URL", "https://u:p@example.com/"), [])


if __name__ == "__main__":
    unittest.main()
