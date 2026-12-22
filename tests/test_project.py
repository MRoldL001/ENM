from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from unittest import mock

from enm.cli import main
from enm.package import deploy
from enm.github import ReleaseError
from enm.project import (
    _write_cmake_initial_cache,
    build,
    create_project,
    generate_ci,
    load_manifest,
    supports_external_apps,
    test,
)
from enm.state import InstalledSdk


class ProjectTests(unittest.TestCase):
    def test_template_handles_common_target_and_quoted_title(self):
        with tempfile.TemporaryDirectory() as directory:
            root = create_project(Path(directory), "app", "v9.8.7")
            manifest = load_manifest(root)
            self.assertEqual(manifest["schema"], 3)
            self.assertEqual(manifest["eui"]["source"], "github")
            self.assertEqual(manifest["toolchain"], {})
            self.assertEqual(manifest["eui"]["version"], "v9.8.7")
            cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
            self.assertIn("eui_neo_configure_app(${ENM_TARGET})", cmake)
            self.assertIn("core/app/glfw_app_main.cpp", cmake)
            self.assertFalse((root / ".github/workflows/build.yml").exists())
            create_project(root, 'My "App"', "v9.8.7", force=True)
            self.assertIn(r'My \"App\"', (root / "src/app.cpp").read_text(encoding="utf-8"))

    def test_invalid_manifest_is_rejected_before_build(self):
        with tempfile.TemporaryDirectory() as directory:
            root = create_project(Path(directory), "app", "v9.8.7")
            manifest = load_manifest(root)
            for change in ({"build_dir": "../out"}, {"target": "a/b"}, {"eui": None},
                           {"eui": {"version": "latest"}}, {"eui": {"version": "v1.0", "requires": {"modules": "ON"}}},
                           {"toolchain": {"compiler": "gcc", "version": "wrong"}}):
                with self.subTest(change=change), self.assertRaises(ReleaseError):
                    (root / "enm-project.json").write_text(json.dumps({**manifest, **change}))
                    load_manifest(root)

    def test_older_schemas_keep_their_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "sample"
            create_project(root, "Sample App", "v9.8.7")
            manifest_path = root / "enm-project.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            del manifest["eui"]["source"]
            for schema in (2, 1):
                manifest["schema"] = schema
                if schema == 1:
                    del manifest["toolchain"]
                else:
                    manifest["toolchain"] = {"compiler": "gcc", "version": ">=12"}
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                self.assertEqual(load_manifest(root), manifest)

    def test_invalid_source_or_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = create_project(Path(directory), "app", "v0.6.7")
            manifest = load_manifest(root)
            for change in ({"source": "http://mirror.invalid"}, {"source": "https://user:pwd@host"},
                           {"source": "https://host?secret=1"}, {"source": None},
                           {"sha256": {"linux-x64": "short"}}, {"sha256": {"linux": "0" * 64}}):
                manifest["eui"] = {"version": "v0.6.7", **change}
                (root / "enm-project.json").write_text(json.dumps(manifest))
                with self.subTest(change=change), self.assertRaises(ReleaseError):
                    load_manifest(root)

    def test_cmake_cache_is_derived_from_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "sample"
            create_project(root, "Sample App", "v9.8.7")
            cache = _write_cmake_initial_cache(root, load_manifest(root)).read_text(encoding="utf-8")
            self.assertIn('set(ENM_TARGET "Sample_App"', cache)
            self.assertIn('set(ENM_PROJECT_VERSION "0.1.0"', cache)
            self.assertIn('set(ENM_EUI_VERSION "9.8.7"', cache)
            self.assertEqual(cache.count(" FORCE)"), 3)

    def test_toolchain_selects_compatible_compiler_and_passes_it_to_cmake(self):
        from unittest import mock
        from enm.toolchain import Compiler, cmake_toolchain_args, select_build_tools

        gcc = Compiler(Path("/usr/bin/g++"), "gcc", (13, 2), "g++")
        clang = Compiler(Path("/usr/bin/clang++"), "clang", (15, 0), "clang++")
        with mock.patch("enm.toolchain.find_visual_studio", return_value=None), \
                mock.patch("enm.toolchain.resolve_compiler", return_value=gcc), \
                mock.patch("enm.toolchain.detect_compilers", return_value=[gcc, clang]), \
                mock.patch("shutil.which", return_value="ninja"):
            manifest = {"toolchain": {"compiler": "clang", "version": ">=14"}}
            selected = select_build_tools(manifest).selected
            self.assertEqual(selected, clang)
            self.assertIn("-DCMAKE_CXX_COMPILER=/usr/bin/clang++", cmake_toolchain_args(selected))
            manifest["toolchain"]["version"] = ">=16"
            self.assertIsNone(select_build_tools(manifest).selected)

    def _make_sdk(self, directory: str, version: str) -> InstalledSdk:
        root = Path(directory) / version
        config = root / "lib/cmake/EuiNeo/EuiNeoConfig.cmake"
        config.parent.mkdir(parents=True)
        config.write_text("function(eui_neo_configure_app target)\nendfunction()\n", encoding="utf-8")
        return InstalledSdk(version, "windows", "x64", root, "sdk.zip", "abc")

    def test_force_uses_active_version_for_cmake_without_rewriting_pin(self):
        from enm.project import configure

        with tempfile.TemporaryDirectory() as directory:
            root = create_project(Path(directory) / "sample", "app", "v9.8.7")
            store = mock.Mock()
            store.get_installed.side_effect = ReleaseError("missing SDK")
            store.active.return_value = self._make_sdk(directory, "v9.8.6")
            for command in (configure, build, test):
                with self.subTest(command=command), self.assertRaisesRegex(ReleaseError, "missing SDK"):
                    command(root, store)
            with mock.patch("enm.project._run", return_value=0), mock.patch("enm.project.check_sdk_abi"):
                self.assertEqual(configure(root, store, force=True), 0)
            cache = (root / "build/default/enm-config.cmake").read_text()
            self.assertIn('ENM_EUI_VERSION "9.8.6"', cache)
            self.assertEqual(load_manifest(root)["eui"]["version"], "v9.8.7")

    def test_sdk_requirements_use_exported_values(self):
        from enm.project import check_requirements

        with tempfile.TemporaryDirectory() as directory:
            sdk = self._make_sdk(directory, "v0.6.7")
            config = next(sdk.path.rglob("EuiNeoConfig.cmake"))
            config.write_text('set(EUI_NEO_RENDER_BACKEND "opengl")\nset(EUI_NEO_ENABLE_MARKDOWN ON)\n')
            requires = {"render_backend": "opengl", "markdown": True}
            manifest = {"eui": {"requires": requires}}
            check_requirements(manifest, sdk)
            for key, value in (("modules", True), ("render_backend", "vulkan")):
                with self.subTest(key=key), self.assertRaisesRegex(ReleaseError, key):
                    check_requirements({"eui": {"requires": {key: value}}}, sdk)

    def test_stale_sdk_cache_blocks_build_test_and_deployment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = create_project(Path(directory) / "sample", "app", "v0.6.7")
            store = mock.Mock()
            store.get_installed.return_value = self._make_sdk(directory, "v0.6.7")
            cache = root / "build/default/CMakeCache.txt"
            cache.parent.mkdir(parents=True)
            cache.write_text("ENM_EUI_VERSION:STRING=0.5.6\n")
            for command in (build, test, deploy):
                with self.subTest(command=command), self.assertRaisesRegex(ReleaseError, "enm configure"):
                    command(root, store)

    def test_ci_is_explicit_and_quotes_install_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "sample"
            create_project(root, "Sample App", "v9.8.7")
            spec = "git+https://github.com/example/enm.git@main"
            path = generate_ci(root, spec, "all")
            workflow = path.read_text(encoding="utf-8")
            self.assertIn(f'ENM_INSTALL_SPEC: "{spec}"', workflow)
            self.assertIn('pip install -- "$ENM_INSTALL_SPEC"', workflow)
            self.assertIn("enm sdk install --project .", workflow)
            self.assertNotIn("v9.8.7", workflow)
            for runner in ("windows-2022", "ubuntu-24.04", "macos-15"):
                self.assertIn(runner, workflow)
            with self.assertRaises(ReleaseError):
                generate_ci(root, spec)
            with self.assertRaises(ReleaseError):
                generate_ci(root, "${{ secrets.TOKEN }}", force=True)
            self.assertEqual(path.read_text(encoding="utf-8"), workflow)
            generate_ci(root, spec, "linux", force=True)
            self.assertNotIn("windows-2022", path.read_text(encoding="utf-8"))

    def test_external_app_support_is_detected_from_sdk(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdk = InstalledSdk("v1.0.0", "windows", "x64", root, "sdk.zip", "abc")
            self.assertFalse(supports_external_apps(sdk))
            config = root / "lib/cmake/EuiNeo/EuiNeoConfig.cmake"
            config.parent.mkdir(parents=True)
            config.write_text("function(eui_neo_configure_app target)\nendfunction()\n", encoding="utf-8")
            self.assertTrue(supports_external_apps(sdk))

    def test_library_only_sdk_uses_legacy_compatibility(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdk = InstalledSdk("v0.5.5", "windows", "x64", root, "sdk.zip", "abc")
            targets = root / "lib/cmake/EuiNeo/EuiNeoTargets.cmake"
            targets.parent.mkdir(parents=True)
            targets.write_text("add_library(eui::neo STATIC IMPORTED)\n", encoding="utf-8")
            self.assertTrue(supports_external_apps(sdk))

    def test_package_preserves_deploy_and_includes_runtime_files(self):
        import hashlib
        import tarfile
        import zipfile

        with tempfile.TemporaryDirectory() as directory, mock.patch("enm.cli._store") as factory:
            root = create_project(Path(directory) / "sample", "app", "v0.6.7")
            sdk = self._make_sdk(directory, "v0.6.7")
            store = factory.return_value
            store.get_installed.return_value = sdk
            manifest = load_manifest(root)
            manifest["build_dir"] = "out/custom"
            (root / "enm-project.json").write_text(json.dumps(manifest))
            for path in (root / "out/custom/app", root / "out/custom/lib.so.1",
                         root / "out/custom/assets/icon", sdk.path / "share/eui-neo/licenses/LICENSE"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test")
            stage = deploy(root, store)
            (stage / "keep").touch()
            with self.assertRaises(ReleaseError):
                deploy(root, store, root / "dist", force=True)
            for fmt in ("zip", "tar.gz"):
                self.assertEqual(main(["package", "--project", str(root), "--format", fmt]), 0)
                self.assertTrue((stage / "keep").exists())
                archive = next((root / "dist").glob(f"*.{fmt}"))
                with zipfile.ZipFile(archive) if fmt == "zip" else tarfile.open(archive) as package:
                    names = package.namelist() if fmt == "zip" else package.getnames()
                    for name in ("app", "lib.so.1", "assets/icon", "licenses/eui-neo/LICENSE", "enm-package.json"):
                        self.assertIn(f"{stage.name}/{name}", names)
                    self.assertNotIn(f"{stage.name}/keep", names)
                digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                self.assertEqual(Path(str(archive) + ".sha256").read_text().strip(), f"{digest}  {archive.name}")


if __name__ == "__main__":
    unittest.main()
