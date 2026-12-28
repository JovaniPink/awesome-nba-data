from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
import importlib.util
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = ROOT / "catalog" / "resources.v1.json"


class ResourceIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))

    def test_projection_is_current(self) -> None:
        result = subprocess.run(
            [sys.executable, "scripts/build_resource_index.py", "--check"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_identifiers_are_stable_and_unique(self) -> None:
        resources = self.index["resources"]
        identifiers = [resource["id"] for resource in resources]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertTrue(
            all(identifier.startswith(f"{self.index['projectId']}:source:r-") for identifier in identifiers)
        )

    def test_projection_preserves_the_public_boundary(self) -> None:
        for resource in self.index["resources"]:
            self.assertEqual(resource["evidenceStatus"], "unreviewed")
            self.assertEqual(resource["visibility"], "public")
            self.assertNotIn("retrievedAt", resource["dates"])
            self.assertIn("grants no license", resource["source"]["license"])
            self.assertIn("not endorsement", resource["limitations"][0])

    def test_unreviewed_description_cannot_assert_source_assessments(self) -> None:
        spec = importlib.util.spec_from_file_location("resource_builder", ROOT / "scripts/build_resource_index.py")
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        identifiers = []
        for description in ("Provides example data.", "Official open data.", "Paid commercial data.", "Requires an account."):
            with self.subTest(description=description):
                resource = module._resource_object(project_id=self.index["projectId"], domains=["sports"], projection_date="2026-08-30", section="Data", name="Example", url="https://example.com/data", description=description)
                identifiers.append(resource["id"])
                self.assertEqual(resource["source"]["accessStatus"], "unknown")
                self.assertEqual(resource["source"]["authorityRole"], "unknown")
                self.assertEqual(resource["schemaVersion"], "1.1")
                self.assertEqual(resource["summary"], description)
        self.assertEqual(len(set(identifiers)), 1)

    def test_all_projected_assessments_remain_unknown(self) -> None:
        self.assertEqual(self.index["schemaVersion"], "1.1")
        for resource in self.index["resources"]:
            self.assertEqual(resource["source"]["authorityRole"], "unknown")
            self.assertEqual(resource["source"]["accessStatus"], "unknown")

    def build_fixture(self, creation_dates):
        spec = importlib.util.spec_from_file_location("resource_builder", ROOT / "scripts/build_resource_index.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            readme = root / "README.md"
            config = root / "config.json"
            readme.write_text("## Data\n- [Old](https://example.com/old) - Original data.\n- [New](https://example.com/new) - New data.\n", encoding="utf-8")
            settings = {"projectId": "example", "domains": ["sports"], "projectionDate": "2026-08-30"}
            if creation_dates is not None:
                settings["creationDates"] = creation_dates
            config.write_text(json.dumps(settings), encoding="utf-8")
            with patch.object(module, "README_PATH", readme), patch.object(module, "CONFIG_PATH", config):
                return module.build_projection()

    def test_creation_dates_are_explicit_and_independent_of_projection_date(self) -> None:
        result = self.build_fixture({"https://example.com/old": "2026-08-30", "https://example.com/new": "2026-10-09"})
        self.assertEqual(result["projectionDate"], "2026-08-30")
        self.assertEqual([r["dates"]["createdAt"] for r in result["resources"]], ["2026-08-30", "2026-10-09"])

    def test_new_identity_date_cannot_change_existing_identity(self) -> None:
        before = self.build_fixture({"https://example.com/old": "2026-08-30", "https://example.com/new": "2026-10-09"})
        after = self.build_fixture({"https://example.com/old": "2026-08-30", "https://example.com/new": "2026-10-10"})
        self.assertEqual(before["resources"][0], after["resources"][0])
        self.assertEqual(before["resources"][1]["id"], after["resources"][1]["id"])

    def test_missing_creation_date_configuration_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "creationDates"):
            self.build_fixture(None)

    def test_non_mapping_creation_dates_are_rejected(self) -> None:
        for value in ([], "2026-10-09", 42):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "creationDates"):
                self.build_fixture(value)

    def test_missing_resource_creation_date_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Missing explicit catalog creation date"):
            self.build_fixture({"https://example.com/old": "2026-08-30"})

    def test_invalid_resource_creation_dates_are_rejected(self) -> None:
        for value in (None, 20261009, "20261009", "2026-10-09T00:00:00", "2026-02-30", "2026-1-9", "invalid"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Invalid catalog creation date"):
                self.build_fixture({"https://example.com/old": "2026-08-30", "https://example.com/new": value})

    def test_contributor_entries_have_explicit_creation_dates(self) -> None:
        config = json.loads((ROOT / "catalog/resource-index.config.json").read_text(encoding="utf-8"))
        urls = {"https://ultimatebigboard.com/nba/2027/methodology/", "https://www.realtimesportsapi.com/apis/nba"}
        added = [r for r in self.index["resources"] if r["source"]["canonicalUrl"] in urls]
        self.assertEqual(len(added), 2)
        for resource in added:
            self.assertEqual(resource["dates"]["createdAt"], "2026-10-09")
            self.assertEqual(resource["dates"]["createdAt"], config["creationDates"][resource["source"]["canonicalUrl"]])

    def _load_builder(self):
        spec = importlib.util.spec_from_file_location("resource_builder", ROOT / "scripts/build_resource_index.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_render_projection_is_deterministic(self) -> None:
        module = self._load_builder()
        self.assertEqual(module.render_projection(), module.render_projection())

    def test_rejects_corrupt_config_invalid_metadata_empty_slug_and_normalized_duplicates(self) -> None:
        module = self._load_builder()
        base_readme = "## Data\n- [Example](https://example.com/a) - Example source.\n"
        base_config = {
            "projectId": "fixture-proj",
            "domains": ["sports"],
            "projectionDate": "2026-08-30",
            "creationDates": {"https://example.com/a": "2026-08-30"},
        }
        cases = [
            ("corrupt-json", base_readme, "{not-json", "Invalid JSON"),
            ("non-object-json", base_readme, "[]", "JSON object"),
            ("bad-projection-date", base_readme, json.dumps({**base_config, "projectionDate": "2026-02-30"}), "projectionDate"),
            ("bad-project-id", base_readme, json.dumps({**base_config, "projectId": "Bad_ID"}), "projectId"),
            ("empty-domains", base_readme, json.dumps({**base_config, "domains": []}), "domains"),
            ("bad-config-url", base_readme, json.dumps({**base_config, "creationDates": {"https://": "2026-08-30"}}), "Invalid canonical URL"),
            ("empty-topic-slug", "## ---\n- [Example](https://example.com/a) - Example source.\n", json.dumps(base_config), "empty topic slug"),
            ("bad-readme-url", "## Data\n- [Example](https:///path) - Example source.\n", json.dumps(base_config), "Invalid canonical URL"),
            (
                "duplicate-normalized-url",
                "## Data\n- [A](https://www.Example.com/a/) - First.\n- [B](https://example.com/a) - Second.\n",
                json.dumps({**base_config, "creationDates": {"https://www.Example.com/a/": "2026-08-30", "https://example.com/a": "2026-08-30"}}),
                "Duplicate normalized resource URL",
            ),
            (
                "duplicate-subpath-index-html",
                "## Data\n- [A](https://example.com/data/) - First.\n- [B](https://example.com/data/index.html) - Second.\n",
                json.dumps({**base_config, "creationDates": {"https://example.com/data/": "2026-08-30", "https://example.com/data/index.html": "2026-08-30"}}),
                "Duplicate normalized resource URL",
            ),
        ]
        for label, readme_text, config_text, pattern in cases:
            with self.subTest(case=label), TemporaryDirectory() as tmp:
                root = Path(tmp)
                readme = root / "README.md"
                config = root / "config.json"
                readme.write_text(readme_text, encoding="utf-8")
                config.write_text(config_text, encoding="utf-8")
                with patch.multiple(module, README_PATH=readme, CONFIG_PATH=config):
                    with self.assertRaisesRegex(ValueError, pattern):
                        module.build_projection()

    def test_cli_rejects_symlinks_and_corrupt_config_without_traceback(self) -> None:
        module = self._load_builder()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_readme = root / "real_readme.md"
            real_readme.write_text("## Data\n- [Example](https://example.com/a) - Example.\n", encoding="utf-8")
            real_config = root / "real_config.json"
            real_config.write_text(
                json.dumps({
                    "projectId": "fixture-proj",
                    "domains": ["sports"],
                    "projectionDate": "2026-08-30",
                    "creationDates": {"https://example.com/a": "2026-08-30"},
                }),
                encoding="utf-8",
            )
            victim = root / "victim.json"
            victim.write_text("keep-me", encoding="utf-8")
            sym_out = root / "resources.v1.json"
            sym_out.symlink_to(victim)

            stderr = io.StringIO()
            with (
                patch.multiple(module, ROOT=root, README_PATH=real_readme, CONFIG_PATH=real_config, OUTPUT_PATH=sym_out),
                patch.object(sys, "argv", ["build_resource_index.py"]),
                redirect_stderr(stderr),
            ):
                rc = module.main()
            self.assertEqual(rc, 1)
            self.assertIn("ERROR:", stderr.getvalue())
            self.assertIn("symlink", stderr.getvalue())
            self.assertEqual(victim.read_text(encoding="utf-8"), "keep-me")

            sym_readme = root / "sym_readme.md"
            sym_readme.symlink_to(real_readme)
            out = root / "out.json"
            stderr2 = io.StringIO()
            with (
                patch.multiple(module, ROOT=root, README_PATH=sym_readme, CONFIG_PATH=real_config, OUTPUT_PATH=out),
                patch.object(sys, "argv", ["build_resource_index.py", "--check"]),
                redirect_stderr(stderr2),
            ):
                rc2 = module.main()
            self.assertEqual(rc2, 1)
            self.assertIn("symlink", stderr2.getvalue())


if __name__ == "__main__":
    unittest.main()
