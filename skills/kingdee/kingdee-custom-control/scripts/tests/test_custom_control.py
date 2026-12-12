from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "custom_control.py"
NODE = shutil.which("node")


class CustomControlCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="kd custom control ")
        self.root = Path(self.temp_dir.name)
        self.project = self.root / "project with spaces"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def run_cli(self, *args: str, expected: int = 0) -> dict:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), *args, "--json"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(
            completed.returncode,
            expected,
            msg=f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}",
        )
        stream = completed.stdout if completed.stdout.strip() else completed.stderr
        return json.loads(stream)

    def init_project(self) -> dict:
        return self.run_cli(
            "init",
            "--project",
            str(self.project),
            "--control-id",
            "ztjg_demo_control",
            "--display-name",
            "示例控件",
            "--domain",
            "ztjg",
            "--module",
            "demo",
            "--platform-version",
            "8.0.1",
            "--targets",
            "pc,mobile",
        )

    def use_modern_lifecycle(self, version: str = "7.0.4", hook: str = "onPropsUpdate") -> dict:
        self.init_project()
        config_path = self.project / "cosmic-control.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["runtimeContract"] = "modern-kdapi-v7.0.4"
        config["platformEvidence"]["version"] = version
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        entry = self.project / "src" / "index.js"
        entry.write_text(entry.read_text(encoding="utf-8").replace("update: function", f"{hook}: function"), encoding="utf-8")
        tests = self.project / "tests" / "control.test.mjs"
        tests.write_text(tests.read_text(encoding="utf-8").replace("control.update(", f"control.{hook}("), encoding="utf-8")
        return config

    @unittest.skipUnless(NODE, "node is required for generated project tests")
    def test_modern_candidate_release_keeps_runtime_unverified(self) -> None:
        self.use_modern_lifecycle()
        validation = self.run_cli("validate", "--project", str(self.project))
        self.assertEqual(validation["errors"], 0)
        released = self.run_cli("release", "--project", str(self.project), "--output-dir", str(self.root / "release"))
        manifest = json.loads(Path(released["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["runtimeContract"], "modern-kdapi-v7.0.4")
        self.assertEqual(manifest["platformEvidence"]["profileStatus"], "candidate")
        self.assertEqual(manifest["runtimeVerification"]["status"], "not-run")
        self.assertEqual(manifest["platformInstall"], "not-run")

    def test_modern_specialized_hook_and_official_destroy_name_are_valid(self) -> None:
        self.use_modern_lifecycle("V8.0.1", "onDataUpdate")
        entry = self.project / "src" / "index.js"
        entry.write_text(entry.read_text(encoding="utf-8").replace("destroyed: function", "localDisposeAlias: function"), encoding="utf-8")
        result = self.run_cli("validate", "--project", str(self.project))
        codes = {finding["code"] for finding in result["findings"]}
        self.assertNotIn("CC116", codes)
        entry.write_text(entry.read_text(encoding="utf-8").replace("destoryed: function", "localDispose: function"), encoding="utf-8")
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        self.assertIn("CC115", {finding["code"] for finding in failed["findings"]})

    def test_modern_rejects_old_or_unknown_target_versions(self) -> None:
        config = self.use_modern_lifecycle()
        config_path = self.project / "cosmic-control.json"
        for version in ("7.0.3", "7.0", "unknown", "", None):
            with self.subTest(version=version):
                config["platformEvidence"]["version"] = version
                config_path.write_text(json.dumps(config), encoding="utf-8")
                failed = self.run_cli("validate", "--project", str(self.project), expected=1)
                self.assertIn("CC015", {finding["code"] for finding in failed["findings"]})

    def test_modern_rejects_mixed_or_implicit_profiles(self) -> None:
        config = self.use_modern_lifecycle()
        entry = self.project / "src" / "index.js"
        modern_source = entry.read_text(encoding="utf-8")
        entry.write_text(modern_source.replace("onPropsUpdate: function", "update: function () {},\n    onPropsUpdate: function"), encoding="utf-8")
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        self.assertIn("CC127", {finding["code"] for finding in failed["findings"]})
        entry.write_text(modern_source, encoding="utf-8")
        config["runtimeContract"] = "classic-kdapi-candidate-v1"
        (self.project / "cosmic-control.json").write_text(json.dumps(config), encoding="utf-8")
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        self.assertIn("CC128", {finding["code"] for finding in failed["findings"]})

    def test_modern_verified_profile_still_requires_evidence_for_release(self) -> None:
        config = self.use_modern_lifecycle()
        config["platformEvidence"]["profileStatus"] = "verified"
        config_path = self.project / "cosmic-control.json"
        for missing in ("source", "verifiedAt"):
            with self.subTest(missing=missing):
                config["platformEvidence"]["source"] = "official target-version fixture"
                config["platformEvidence"]["verifiedAt"] = "2026-09-07"
                config["platformEvidence"][missing] = ""
                config_path.write_text(json.dumps(config), encoding="utf-8")
                failed = self.run_cli("validate", "--project", str(self.project), expected=1)
                self.assertIn("CC010", {finding["code"] for finding in failed["findings"]})
                self.run_cli("release", "--project", str(self.project), "--output-dir", str(self.root / "release"), expected=2)
                self.assertFalse((self.root / "release").exists())

    def test_unknown_version_is_only_a_candidate_and_blank_evidence_is_not_verified(self) -> None:
        self.init_project()
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        evidence = config["platformEvidence"]
        evidence["version"] = "unknown"
        path.write_text(json.dumps(config), encoding="utf-8")
        result = self.run_cli("validate", "--project", str(self.project))
        self.assertIn("CC011", {item["code"] for item in result["findings"]})
        evidence.update(profileStatus="verified", source="fixture", verifiedAt="2026-01-01", version="7.0")
        path.write_text(json.dumps(config), encoding="utf-8")
        self.run_cli("validate", "--project", str(self.project))
        for key, value in (("version", None), ("version", " UNKNOWN "), ("version", "latest"),
                           ("source", " "), ("verifiedAt", "\t")):
            with self.subTest(key=key, value=value):
                config["platformEvidence"] = {**evidence, key: value}
                path.write_text(json.dumps(config), encoding="utf-8")
                result = self.run_cli("validate", "--project", str(self.project), expected=1)
                self.assertTrue({"CC008", "CC010"} & {item["code"] for item in result["findings"]})

    def test_release_checks_manifest_keys_before_creating_any_output(self) -> None:
        self.init_project()
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        for key in ("runtimeContract", "displayName"):
            with self.subTest(key=key):
                path.write_text(json.dumps({k: v for k, v in config.items() if k != key}), encoding="utf-8")
                out = self.root / key
                result = self.run_cli("release", "--project", str(self.project), "--output-dir", str(out), expected=2)
                self.assertIn(key, result["error"])
                self.assertFalse(out.exists())
                self.assertFalse((self.project / "dist").exists())

    def test_validation_does_not_echo_sensitive_config_or_rewrite_it(self) -> None:
        self.init_project()
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["settings"] = [{"ToKeN": "sample-do-not-print", "label": "retained"}]
        path.write_text(json.dumps(config), encoding="utf-8")
        result = self.run_cli("validate", "--project", str(self.project), expected=1)
        self.assertIn("CC014", {item["code"] for item in result["findings"]})
        self.assertNotIn("sample-do-not-print", json.dumps(result))
        self.assertEqual(result["config"]["settings"][0]["label"], "retained")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), config)

    @unittest.skipUnless(NODE, "node is required for generated project tests")
    def test_full_release_is_deterministic_and_self_verifying(self) -> None:
        created = self.init_project()
        self.assertEqual(created["status"], "created")
        validation = self.run_cli("validate", "--project", str(self.project))
        self.assertEqual(validation["errors"], 0)
        self.assertGreaterEqual(validation["warnings"], 1)

        tests = self.run_cli("test", "--project", str(self.project))
        self.assertEqual(tests["status"], "pass")
        build = self.run_cli("build", "--project", str(self.project))
        self.assertIn("index.js", build["files"])

        release_dir = self.root / "release"
        released = self.run_cli(
            "release", "--project", str(self.project), "--output-dir", str(release_dir)
        )
        archive = Path(released["archive"])
        first_bytes = archive.read_bytes()
        verified = self.run_cli(
            "verify-package", "--project", str(self.project), "--archive", str(archive)
        )
        self.assertEqual(verified["status"], "pass")
        self.assertEqual(verified["files"], ["css/control.css", "html/control.html", "index.js"])

        self.run_cli(
            "release",
            "--project",
            str(self.project),
            "--output-dir",
            str(release_dir),
            "--replace",
        )
        self.assertEqual(first_bytes, archive.read_bytes())
        digest = hashlib.sha256(first_bytes).hexdigest()
        checksum = (release_dir / f"{archive.name}.sha256").read_text(encoding="utf-8")
        self.assertTrue(checksum.startswith(digest))

    def test_fix_only_repairs_deterministic_id_mismatches(self) -> None:
        self.init_project()
        config_path = self.project / "cosmic-control.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["platform"]["schemeId"] = "wrong_scheme"
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        entry = self.project / "src" / "index.js"
        entry.write_text(
            entry.read_text(encoding="utf-8").replace(
                "KDApi.register('ztjg_demo_control'", "KDApi.register('wrong_control'"
            ),
            encoding="utf-8",
        )
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        self.assertGreaterEqual(failed["errors"], 2)
        fixed = self.run_cli("validate", "--project", str(self.project), "--fix")
        self.assertEqual(fixed["errors"], 0)
        self.assertEqual(len(fixed["changes"]), 2)

    def test_missing_resource_and_secret_block_release(self) -> None:
        self.init_project()
        (self.project / "src" / "html" / "control.html").unlink()
        entry = self.project / "src" / "index.js"
        entry.write_text(
            entry.read_text(encoding="utf-8") + "\nconst token = 'not-a-placeholder';\n",
            encoding="utf-8",
        )
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        codes = {finding["code"] for finding in failed["findings"]}
        self.assertIn("CC106", codes)
        self.assertIn("CC122", codes)
        blocked = self.run_cli(
            "release",
            "--project",
            str(self.project),
            "--output-dir",
            str(self.root / "release"),
            expected=2,
        )
        self.assertEqual(blocked["status"], "error")

    def test_environment_variants_are_never_packaged(self) -> None:
        self.init_project()
        (self.project / "src" / ".env.production").write_text(
            "API_KEY=should-not-ship\n", encoding="utf-8"
        )
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        self.assertIn("CC102", {finding["code"] for finding in failed["findings"]})
        release_dir = self.root / "release"
        blocked = self.run_cli(
            "release",
            "--project",
            str(self.project),
            "--output-dir",
            str(release_dir),
            expected=2,
        )
        self.assertEqual(blocked["status"], "error")
        self.assertFalse(release_dir.exists())

    @unittest.skipUnless(NODE, "node is required for JavaScript parser checks")
    def test_javascript_parser_and_xss_checks_block_invalid_source(self) -> None:
        self.init_project()
        entry = self.project / "src" / "index.js"
        entry.write_text(
            entry.read_text(encoding="utf-8").replace(
                "self.model.dom.innerHTML = markup;",
                "self.model.dom.innerHTML = props;\n          eval('broken');\n          const invalid = ;",
            ),
            encoding="utf-8",
        )
        failed = self.run_cli("validate", "--project", str(self.project), expected=1)
        codes = {finding["code"] for finding in failed["findings"]}
        self.assertIn("CC123", codes)
        self.assertIn("CC125", codes)
        self.assertIn("CC126", codes)

    def test_verify_rejects_traversal_and_project_files(self) -> None:
        self.init_project()
        archive = self.root / "unsafe.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("../escape.js", "bad")
            bundle.writestr("index.js", "KDApi.register('ztjg_demo_control', function () {});")
            bundle.writestr("package.json", "{}")
        failed = self.run_cli(
            "verify-package",
            "--project",
            str(self.project),
            "--archive",
            str(archive),
            expected=1,
        )
        codes = {finding["code"] for finding in failed["findings"]}
        self.assertIn("CC302", codes)
        self.assertIn("CC304", codes)

    def test_verify_reuses_complete_runtime_validation(self) -> None:
        self.init_project()
        archive = self.root / "invalid-runtime.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr(
                "index.js",
                "KDApi.register('ztjg_demo_control', function () {}); eval('unsafe');",
            )
        failed = self.run_cli(
            "verify-package",
            "--project",
            str(self.project),
            "--archive",
            str(archive),
            expected=1,
        )
        codes = {finding["code"] for finding in failed["findings"]}
        self.assertIn("CC114", codes)
        self.assertIn("CC115", codes)
        self.assertIn("CC125", codes)

    def test_verify_rejects_windows_collisions_and_corrupt_binary(self) -> None:
        self.init_project()
        collision = self.root / "collision.zip"
        with zipfile.ZipFile(collision, "w") as bundle:
            bundle.writestr("a.js", "one")
            bundle.writestr("A.js", "two")
        failed = self.run_cli(
            "verify-package",
            "--project",
            str(self.project),
            "--archive",
            str(collision),
            expected=1,
        )
        self.assertIn("CC315", {finding["code"] for finding in failed["findings"]})

        corrupt = self.root / "corrupt.zip"
        payload = b"\x00binary-crc-evidence\xff"
        source = self.project / "src"
        with zipfile.ZipFile(corrupt, "w", compression=zipfile.ZIP_STORED) as bundle:
            bundle.writestr("index.js", (source / "index.js").read_bytes())
            bundle.writestr("css/control.css", (source / "css" / "control.css").read_bytes())
            bundle.writestr("html/control.html", (source / "html" / "control.html").read_bytes())
            bundle.writestr("image.bin", payload)
        content = bytearray(corrupt.read_bytes())
        offset = content.find(payload)
        self.assertGreaterEqual(offset, 0)
        content[offset + 1] ^= 0x01
        corrupt.write_bytes(content)
        failed = self.run_cli(
            "verify-package",
            "--project",
            str(self.project),
            "--archive",
            str(corrupt),
            expected=1,
        )
        self.assertIn("CC309", {finding["code"] for finding in failed["findings"]})

    def test_build_does_not_clean_through_a_directory_link(self) -> None:
        self.init_project()
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        for suffix in ("", "/output"):
            with self.subTest(suffix=suffix):
                other = self.project / "other" / ("parent" if suffix else "leaf")
                protected = other / "output" if suffix else other
                protected.mkdir(parents=True)
                marker = protected / "owned.txt"
                marker.write_text("keep", encoding="utf-8")
                link = self.project / "dist" / other.name
                link.parent.mkdir(exist_ok=True)
                try:
                    link.symlink_to(other, target_is_directory=True)
                except OSError as exc:
                    self.skipTest(f"directory symlinks unavailable: {exc}")
                config["build"]["outputDir"] = link.relative_to(self.project).as_posix() + suffix
                path.write_text(json.dumps(config), encoding="utf-8")
                self.run_cli("build", "--project", str(self.project), expected=2)
                self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
                self.assertTrue(link.is_symlink())

    def test_missing_external_build_command_does_not_clear_previous_output(self) -> None:
        self.init_project()
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["build"].update(mode="external", command=["absent-build-tool-48b52"])
        path.write_text(json.dumps(config), encoding="utf-8")
        marker = self.project / config["build"]["outputDir"] / "old.txt"
        marker.parent.mkdir(parents=True)
        marker.write_text("keep", encoding="utf-8")
        result = self.run_cli("build", "--project", str(self.project), "--run-command", expected=2)
        self.assertIn("command not found", result["error"])
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    @unittest.skipUnless(NODE, "node is required for direct template builds")
    def test_direct_template_build_refuses_overlapping_output_before_cleanup(self) -> None:
        self.init_project()
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        source = self.project / "assets" / "runtime" / "src"
        source.parent.mkdir(parents=True)
        (self.project / "src").rename(source)
        original = (source / "index.js").read_bytes()
        config["sourceDir"] = "assets/runtime/src"
        for output in ("assets/runtime", "assets/runtime/src", "assets/runtime/src/nested"):
            with self.subTest(output=output):
                config["build"]["outputDir"] = output
                path.write_text(json.dumps(config), encoding="utf-8")
                result = subprocess.run([NODE, "tools/build.mjs"], cwd=self.project, capture_output=True, timeout=15)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((source / "index.js").read_bytes(), original)
                self.assertFalse((source / "nested").exists())

    @unittest.skipUnless(NODE, "node is required for the bundled build command")
    def test_build_checks_actual_directory_identity_on_the_current_volume(self) -> None:
        self.init_project()
        source = self.project / "runtime" / "src"
        source.parent.mkdir()
        (self.project / "src").rename(source)
        original = (source / "index.js").read_bytes()
        other = source.with_name("SRC")
        shared = other.exists() and other.samefile(source)
        path = self.project / "cosmic-control.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["sourceDir"] = "runtime/src"
        config["build"]["outputDir"] = "runtime/SRC"
        path.write_text(json.dumps(config), encoding="utf-8")
        self.run_cli("build", "--project", str(self.project), expected=2 if shared else 0)
        self.assertEqual((source / "index.js").read_bytes(), original)
        result = subprocess.run([NODE, "tools/build.mjs"], cwd=self.project, capture_output=True, timeout=15)
        self.assertEqual(result.returncode != 0, shared)
        self.assertEqual((source / "index.js").read_bytes(), original)

    @unittest.skipUnless(NODE, "node is required for external build tests")
    def test_external_build_requires_explicit_command_gate(self) -> None:
        self.init_project()
        config_path = self.project / "cosmic-control.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["build"] = {
            "mode": "external",
            "outputDir": "dist/ztjg_demo_control",
            "command": ["node", "tools/build.mjs"],
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        blocked = self.run_cli("build", "--project", str(self.project), expected=2)
        self.assertIn("--run-command", blocked["error"])
        built = self.run_cli("build", "--project", str(self.project), "--run-command")
        self.assertEqual(built["status"], "pass")

    @unittest.skipUnless(NODE, "node is required for external build tests")
    def test_external_build_cannot_release_stale_output(self) -> None:
        self.init_project()
        self.run_cli("build", "--project", str(self.project))
        entry = self.project / "src" / "index.js"
        entry.write_text(entry.read_text(encoding="utf-8") + "\n// fresh-source-marker\n", encoding="utf-8")
        config_path = self.project / "cosmic-control.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["build"] = {
            "mode": "external",
            "outputDir": "dist/ztjg_demo_control",
            "command": ["node", "-e", "void 0"],
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        release_dir = self.root / "release"
        blocked = self.run_cli(
            "release",
            "--project",
            str(self.project),
            "--output-dir",
            str(release_dir),
            "--run-command",
            expected=2,
        )
        self.assertEqual(blocked["status"], "error")
        self.assertFalse((release_dir / "ztjg_demo_control-0.1.0.zip").exists())
if __name__ == "__main__":
    unittest.main()
