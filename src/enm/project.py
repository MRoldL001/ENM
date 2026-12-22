from __future__ import annotations

import json
import locale
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from .github import (
    Asset, ReleaseError, download_asset, extract_archive, normalize_arch, normalize_platform,
    validate_sdk_source,
)
from .msvc import check_sdk_abi
from .state import InstalledSdk, StateStore
from .toolchain import (
    VersionConstraint, cmake_toolchain_args, compiler_meets_minimum, select_build_tools,
)
from .ui import Spinner


MANIFEST = "enm-project.json"


def _safe_name(name: str) -> str:
    target = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip().replace("-", "_"))
    if not re.match(r"^[A-Za-z_]", target) or target.lower() in {
        "all", "clean", "help", "install", "test", "package", "edit_cache", "rebuild_cache",
        "all_build", "zero_check", "run_tests",
    }:
        target = f"app_{target}"
    return target


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def create_project(
    destination: Path, name: str, version: str, force: bool = False, *, sdk_source: str = "github"
) -> Path:
    destination = destination.resolve()
    if destination.exists() and any(destination.iterdir()) and not force:
        raise ReleaseError(f"destination is not empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    target = _safe_name(name)
    numeric_version = version.removeprefix("v")
    manifest = {
        "schema": 3,
        "name": name,
        "version": "0.1.0",
        "target": target,
        "eui": {"version": version, "source": sdk_source, "requires": {}},
        "build_dir": "build/default",
        "toolchain": {},
    }
    _validate_manifest(manifest, destination)
    _write(destination / MANIFEST, json.dumps(manifest, indent=2) + "\n")
    # Keep names like "app" and "test" from replacing parts of CMake commands.
    target = "${ENM_TARGET}"
    name = json.dumps(name, ensure_ascii=False)[1:-1]
    _write(
        destination / "CMakeLists.txt",
        f'''cmake_minimum_required(VERSION 3.14)\nproject({target} VERSION 0.1.0 LANGUAGES C CXX)\n\nset(CMAKE_CXX_STANDARD 17)\nset(CMAKE_CXX_STANDARD_REQUIRED ON)\n\nfind_package(EuiNeo {numeric_version} EXACT CONFIG REQUIRED)\nadd_executable({target} src/app.cpp)\n\nif(COMMAND eui_neo_configure_app)\n    eui_neo_configure_app({target})\nelse()\n    set(_enm_legacy_source "$ENV{{EUI_NEO_LEGACY_SOURCE}}")\n    if(NOT EXISTS "${{_enm_legacy_source}}/core/app/glfw_app_main.cpp")\n        message(FATAL_ERROR "ENM legacy compatibility source is missing; run enm configure again while online.")\n    endif()\n    get_target_property(_enm_eui_definitions eui::neo INTERFACE_COMPILE_DEFINITIONS)\n    set(_enm_app_main "${{_enm_legacy_source}}/core/app/glfw_app_main.cpp")\n    if("${{_enm_eui_definitions}}" MATCHES "EUI_WINDOW_BACKEND_SDL2")\n        set(_enm_app_main "${{_enm_legacy_source}}/core/app/sdl2_app_main.cpp")\n    endif()\n    target_sources({target} PRIVATE "${{_enm_app_main}}")\n    target_include_directories({target} PRIVATE "${{_enm_legacy_source}}")\n    target_link_libraries({target} PRIVATE eui::neo)\n    if(MSVC)\n        target_compile_options({target} PRIVATE /O1 /GS- /sdl- /utf-8 /wd4819)\n        target_link_options({target} PRIVATE /OPT:REF /OPT:ICF /ENTRY:mainCRTStartup /SUBSYSTEM:WINDOWS)\n        set_target_properties({target} PROPERTIES VS_GLOBAL_VcpkgXUseBuiltInApplocalDeps true)\n    elseif(APPLE)\n        target_compile_options({target} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Os -fno-exceptions -fno-rtti>)\n        target_link_options({target} PRIVATE -Wl,-dead_strip)\n    else()\n        target_compile_options({target} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Os -fno-exceptions -fno-rtti>)\n        target_link_options({target} PRIVATE -Wl,--gc-sections -s)\n    endif()\n    if(EXISTS "${{_enm_legacy_source}}/assets")\n        add_custom_command(TARGET {target} POST_BUILD\n            COMMAND ${{CMAKE_COMMAND}} -E make_directory "$<TARGET_FILE_DIR:{target}>/assets"\n            COMMAND ${{CMAKE_COMMAND}} -E copy_directory "${{_enm_legacy_source}}/assets" "$<TARGET_FILE_DIR:{target}>/assets")\n    endif()\nendif()\n\ninclude(CTest)\nif(BUILD_TESTING)\n    add_executable({target}_tests EXCLUDE_FROM_ALL tests/app_config_test.cpp src/app.cpp)\n    target_link_libraries({target}_tests PRIVATE eui::neo)\n    if(MSVC)\n        target_compile_options({target}_tests PRIVATE /utf-8)\n    endif()\n    add_test(NAME {target}.app_config COMMAND {target}_tests)\nendif()\n''',
    )
    target = manifest["target"]
    _write(
        destination / "src/app.cpp",
        f'''#include "eui_neo.h"\n\nnamespace app {{\n\nconst DslAppConfig& dslAppConfig() {{\n    static const DslAppConfig config = DslAppConfig{{}}\n        .title("{name}")\n        .pageId("{target}")\n        .windowSize(960, 640);\n    return config;\n}}\n\nvoid compose(eui::Ui& ui, const eui::Screen& screen) {{\n    ui.column("root")\n        .size(screen.width, screen.height)\n        .padding(32.0f)\n        .content([&] {{\n            ui.text("title")\n                .text("Hello from {name}")\n                .fontSize(28.0f)\n                .build();\n        }})\n        .build();\n}}\n\n}} // namespace app\n''',
    )
    _write(
        destination / "tests/app_config_test.cpp",
        r'''#include "eui_neo.h"
#include <iostream>
#include <string>

int main() {
    const auto& config = app::dslAppConfig();
    if (std::string(config.titleValue).empty() || std::string(config.pageIdValue).empty() ||
        config.windowWidthValue <= 0 || config.windowHeightValue <= 0) {
        std::cerr << "Expected a title, page ID and positive window dimensions\n";
        return 1;
    }
    return 0;
}
''',
    )
    cmake_path = destination / "CMakeLists.txt"
    cmake_content = cmake_path.read_text(encoding="utf-8")
    cmake_content = cmake_content.replace(
        "project(${ENM_TARGET} VERSION 0.1.0 LANGUAGES C CXX)",
        '''if(NOT DEFINED ENM_TARGET OR NOT DEFINED ENM_PROJECT_VERSION OR NOT DEFINED ENM_EUI_VERSION)
    message(FATAL_ERROR "Missing ENM project configuration. Run 'enm configure' instead of invoking CMake directly.")
endif()
project(${ENM_TARGET} VERSION ${ENM_PROJECT_VERSION} LANGUAGES C CXX)''',
    )
    cmake_content = cmake_content.replace(
        f"find_package(EuiNeo {numeric_version} EXACT CONFIG REQUIRED)",
        "find_package(EuiNeo ${ENM_EUI_VERSION} EXACT CONFIG REQUIRED)",
    )
    _write(
        cmake_path,
        cmake_content.replace(
            "tests/app_config_test.cpp src/app.cpp", "tests/app_config_test.cpp"
        ),
    )
    test_path = destination / "tests/app_config_test.cpp"
    _write(
        test_path,
        test_path.read_text(encoding="utf-8").replace(
            '#include "eui_neo.h"', '#include "../src/app.cpp"'
        ),
    )
    _write(destination / ".gitignore", "/build/\n/dist/\n")
    return destination


def find_project(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / MANIFEST).is_file():
            return candidate
    raise ReleaseError(f"{MANIFEST} was not found from {current}")


def load_manifest(root: Path) -> dict[str, Any]:
    try:
        manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"invalid {MANIFEST}: {exc}") from exc
    _validate_manifest(manifest, root)
    return manifest


SDK_OPTIONS = {
    "window_backend": ("glfw", "sdl2"),
    "render_backend": ("opengl", "vulkan"),
    "markdown": (True, False),
    "modules": (True, False),
}


def _validate_manifest(manifest: Any, root: Path) -> None:
    if not isinstance(manifest, dict) or type(manifest.get("schema")) is not int or manifest["schema"] not in (1, 2, 3):
        raise ReleaseError(f"unsupported or incomplete {MANIFEST}")
    for key in ("name", "version", "target", "build_dir"):
        value = manifest.get(key, "build/default" if key == "build_dir" else None)
        if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
            raise ReleaseError(f"invalid {key} in {MANIFEST}")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", manifest["target"]):
        raise ReleaseError(f"invalid target in {MANIFEST}")
    if not re.fullmatch(r"\d+(?:\.\d+){0,3}", manifest["version"]):
        raise ReleaseError(f"invalid project version in {MANIFEST}")
    build = (root / manifest.get("build_dir", "build/default")).resolve()
    if root.resolve() not in build.parents or (root / "dist").resolve() in (build, *build.parents):
        raise ReleaseError(f"build_dir must stay inside the project and outside dist in {MANIFEST}")
    eui = manifest.get("eui")
    if not isinstance(eui, dict) or not isinstance(eui.get("version"), str) or not re.fullmatch(
        r"v\d+(?:\.\d+){1,3}(?:-[A-Za-z0-9.-]+)?", eui["version"]
    ):
        raise ReleaseError(f"invalid eui.version in {MANIFEST}, expected a tag such as v0.6.7")
    if manifest["schema"] < 3 and ("source" in eui or "sha256" in eui):
        raise ReleaseError("eui.source and eui.sha256 require schema 3")
    validate_sdk_source(eui.get("source", "github"))
    pins = eui.get("sha256", {})
    if not isinstance(pins, dict):
        raise ReleaseError("eui.sha256 must map platform-arch to SHA-256 digests")
    for key, digest in pins.items():
        if not re.fullmatch(r"(windows|linux|macos)-(x64|arm64)", key):
            raise ReleaseError(f"invalid eui.sha256 platform: {key}")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise ReleaseError(f"invalid eui.sha256.{key}: expected 64 hexadecimal digits")
    requires = eui.get("requires", {})
    if not isinstance(requires, dict):
        raise ReleaseError(f"invalid eui.requires in {MANIFEST}")
    for key, value in requires.items():
        if key not in SDK_OPTIONS or type(value) is not type(SDK_OPTIONS[key][0]) or value not in SDK_OPTIONS[key]:
            raise ReleaseError(f"invalid eui.requires.{key} in {MANIFEST}")
    toolchain = manifest.get("toolchain", {})
    if not isinstance(toolchain, dict) or toolchain.get("compiler") not in (None, "gcc", "msvc", "clang"):
        raise ReleaseError(f"invalid toolchain in {MANIFEST}")
    if "version" in toolchain:
        try:
            if not toolchain.get("compiler") or not isinstance(toolchain["version"], str):
                raise ValueError
            VersionConstraint.parse(toolchain["version"])
        except ValueError as exc:
            raise ReleaseError(f"invalid toolchain.version in {MANIFEST}") from exc


def _cmake_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    # Remove comments, preserving quoted strings and line boundaries.
    text = re.sub(r'#\[(=*)\[.*?\]\1\]', '\n', text, flags=re.S)
    return re.sub(r'"(?:\\.|[^"\\])*"|#[^\n]*', lambda m: "" if m[0].startswith("#") else m[0], text)


def sdk_options(sdk: InstalledSdk, content: str | None = None) -> dict[str, Any]:
    if content is None:
        config = next(sdk.path.rglob("EuiNeoConfig.cmake"), None)
        if not config:
            return {}
        content = _cmake_text(config)
    options = {}
    for key, choices in SDK_OPTIONS.items():
        flag = isinstance(choices[0], bool)
        variable = ("ENABLE_" if flag else "") + key.upper()
        match = re.search(rf'(?im)^\s*set\(\s*EUI_NEO_{variable}\s+"?(\w+)"?\s*\)', content)
        if match:
            value = match[1].lower()
            if flag and value in ("on", "off", "true", "false", "1", "0"):
                options[key] = value in ("on", "true", "1")
            elif not flag:
                options[key] = value
    return options


def check_sdk_digest(eui: dict[str, Any], sdk: InstalledSdk) -> None:
    expected = eui.get("sha256", {}).get(sdk.key)
    if expected and expected.lower() != sdk.sha256.lower():
        raise ReleaseError(
            f"installed SDK {sdk.version} does not match eui.sha256.{sdk.key}. "
            "Check the project digest before reinstalling with 'enm sdk install --project . --force'."
        )


def check_requirements(manifest: dict[str, Any], sdk: InstalledSdk, options: dict | None = None) -> None:
    check_sdk_digest(manifest["eui"], sdk)
    requires = manifest["eui"].get("requires", {})
    if requires:
        actual = options if options is not None else sdk_options(sdk)
        for key, value in requires.items():
            if actual.get(key) != value:
                raise ReleaseError(f"project requires {key}={value}, SDK {sdk.version} reports {actual.get(key, 'unknown')}")


def _write_cmake_initial_cache(root: Path, manifest: dict[str, Any]) -> Path:
    cache = root / manifest.get("build_dir", "build/default") / "enm-config.cmake"
    values = {
        "ENM_TARGET": str(manifest["target"]),
        "ENM_PROJECT_VERSION": str(manifest["version"]),
        "ENM_EUI_VERSION": manifest["eui"]["version"].removeprefix("v").split("-", 1)[0],
    }
    for key, value in values.items():
        if not re.fullmatch(r"[A-Za-z0-9_.+-]+", value):
            raise ReleaseError(f"unsafe {key} value in {MANIFEST}: {value}")
    lines = [
        f'set({key} "{value}" CACHE STRING "Generated by ENM" FORCE)\n'
        for key, value in values.items()
    ]
    _write(cache, "".join(lines))
    return cache


def has_configure_helper(sdk: InstalledSdk) -> bool:
    return any(re.search(r"(?im)^\s*(?:function|macro)\s*\(\s*eui_neo_configure_app\b", _cmake_text(path))
               for path in sdk.path.rglob("EuiNeoConfig.cmake"))


def supports_external_apps(sdk: InstalledSdk) -> bool:
    return has_configure_helper(sdk) or any(
        re.search(r'(?im)^\s*add_library\s*\(\s*"?eui::neo"?\s+', _cmake_text(path))
        for path in sdk.path.rglob("EuiNeoTargets.cmake")
    )


def _legacy_source(store: StateStore, version: str) -> Path:
    destination = store.sources_dir / version
    marker = destination / "core/app/glfw_app_main.cpp"
    if marker.is_file():
        return destination
    store.ensure()
    archive = store.tmp_dir / f"eui-neo-{version}.zip"
    staging = store.tmp_dir / f"eui-neo-source-{uuid.uuid4().hex}"
    asset = Asset(
        name=f"EUI-NEO-{version}-source.zip",
        url=f"https://github.com/sudoevolve/EUI-NEO/archive/refs/tags/{version}.zip",
        size=0,
        digest=None,
    )
    try:
        download_asset(asset, archive)
        extract_archive(archive, staging)
        roots = [path for path in staging.iterdir() if path.is_dir()]
        if len(roots) != 1 or not (roots[0] / "core/app/glfw_app_main.cpp").is_file():
            raise ReleaseError(f"EUI-NEO {version} source does not contain a compatible application entry")
        if destination.exists():
            shutil.rmtree(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        roots[0].replace(destination)
    finally:
        archive.unlink(missing_ok=True)
        if staging.exists():
            shutil.rmtree(staging)
    return destination


def project_sdk(root: Path, store: StateStore) -> InstalledSdk:
    manifest = load_manifest(root)
    sdk = _resolve_project_sdk(root, store)
    _check_build_cache(root, manifest, sdk)
    return sdk


def _check_build_cache(root: Path, manifest: dict[str, Any], sdk: InstalledSdk) -> None:
    """Avoid building or labeling a previous configuration as the newly pinned SDK."""
    cache = root / manifest.get("build_dir", "build/default") / "CMakeCache.txt"
    if not cache.is_file():
        return
    values = {
        "ENM_TARGET": manifest["target"],
        "ENM_PROJECT_VERSION": manifest["version"],
        "ENM_EUI_VERSION": sdk.version.removeprefix("v").split("-", 1)[0],
    }
    for line in cache.read_text(encoding="utf-8", errors="replace").splitlines():
        key, _, value = line.partition("=")
        key = key.partition(":")[0]
        if key in values and values[key] != value:
            raise ReleaseError(f"{key} changed since configuration. Run 'enm configure' and 'enm build'.")


def _resolve_project_sdk(root: Path, store: StateStore, force: bool = False) -> InstalledSdk:
    """Resolve the SDK for a project, with optional fallback to the active SDK."""
    manifest = load_manifest(root)
    version = manifest.get("eui", {}).get("version")
    if not version:
        raise ReleaseError(f"{MANIFEST} does not pin an EUI-NEO release")

    try:
        sdk = store.get_installed(version, normalize_platform(), normalize_arch())
    except ReleaseError as exc:
        if not force:
            raise ReleaseError(
                f"{exc}. Run 'enm configure --force' (or 'enm build --force') to use the active SDK instead."
            ) from exc
        try:
            sdk = store.active()
        except ReleaseError as active_exc:
            raise ReleaseError(
                f"{exc}; no active SDK is available to use with --force"
            ) from active_exc
        print(f"warning: project SDK {version} is not installed; using active SDK {sdk.version}")

    if not supports_external_apps(sdk):
        raise ReleaseError(
            f"EUI-NEO SDK {sdk.version} exports neither eui_neo_configure_app() nor eui::neo; "
            "install and select a compatible release SDK"
        )
    check_requirements(manifest, sdk)
    return sdk


def _run(
    command: list[str], root: Path, sdk: InstalledSdk, extra_environment: dict[str, str] | None = None
) -> int:
    environment = os.environ.copy()
    environment["EUI_NEO_SDK_ROOT"] = str(sdk.path)
    environment.update(extra_environment or {})
    with Spinner(f"Running {Path(command[0]).name}"):
        result = subprocess.run(
            command,
            cwd=root,
            env=environment,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    if result.stdout:
        stream = getattr(sys.stdout, "buffer", None)
        if stream is not None:
            stream.write(result.stdout)
            stream.flush()
        else:
            print(result.stdout.decode(locale.getpreferredencoding(False), errors="replace"), end="")
    output = (result.stdout or b"").decode(locale.getpreferredencoding(False), errors="replace")
    if result.returncode and any(
        symbol in output
        for symbol in ("__std_search_1", "__std_find_end_1", "__std_find_first_of_trivial_pos_1")
    ):
        print(
            "\nENM diagnosis: the published SDK was built with a newer MSVC STL "
            "than the local linker provides. Update Visual Studio 2022 Build Tools, then "
            "reconfigure from a clean build directory.",
            file=sys.stderr,
        )
    return result.returncode


def configure(root: Path, store: StateStore, extra: list[str] | None = None, force: bool = False) -> int:
    manifest = load_manifest(root)
    sdk = _resolve_project_sdk(root, store, force=force)

    tools = select_build_tools(manifest)
    compiler = tools.selected
    toolchain = manifest.get("toolchain") or {}
    if toolchain.get("compiler") and compiler is None and not force:
        raise ReleaseError(
            f"project requires {toolchain['compiler']} {toolchain.get('version', '')} "
            "but no matching compiler was found. "
            "Run 'enm configure --force' to ignore the toolchain constraint."
        )

    if compiler is None and force and toolchain.get("compiler"):
        tools = select_build_tools({})
        compiler = tools.selected
    if not force and (compiler is None or not compiler_meets_minimum(compiler)):
        raise ReleaseError("No supported C++ compiler selected. Run 'enm doctor --project .' for details.")
    generator_args = cmake_toolchain_args(compiler, tools.visual_studio)
    extra_environment: dict[str, str] = {}
    if not has_configure_helper(sdk):
        with Spinner(f"Preparing EUI-NEO {sdk.version} compatibility source"):
            extra_environment["EUI_NEO_LEGACY_SOURCE"] = str(_legacy_source(store, sdk.version))
    if os.name == "nt" and compiler and compiler.family == "msvc":
        compatibility = check_sdk_abi(sdk, tools.visual_studio)
        if compatibility.status == "unsupported":
            raise ReleaseError(compatibility.detail)
    build_dir = manifest.get("build_dir", "build/default")
    manifest["eui"]["version"] = sdk.version
    initial_cache = _write_cmake_initial_cache(root, manifest)
    command = [
        "cmake",
        "-U", "EuiNeo_DIR",
        "-C",
        str(initial_cache),
        "-S",
        ".",
        "-B",
        build_dir,
        f"-DCMAKE_PREFIX_PATH={sdk.path}",
    ]
    command.extend(generator_args)
    return _run([*command, *(extra or [])], root, sdk, extra_environment)


def build(root: Path, store: StateStore, extra: list[str] | None = None, force: bool = False) -> int:
    manifest = load_manifest(root)
    sdk = _resolve_project_sdk(root, store, force=force)
    _check_build_cache(root, manifest, sdk)
    return _run(
        ["cmake", "--build", manifest.get("build_dir", "build/default"), "--config", "Release", *(extra or [])],
        root,
        sdk,
    )


def test(root: Path, store: StateStore, extra: list[str] | None = None, force: bool = False) -> int:
    manifest = load_manifest(root)
    sdk = _resolve_project_sdk(root, store, force=force)
    _check_build_cache(root, manifest, sdk)
    build_dir = manifest.get("build_dir", "build/default")
    result = _run(
        [
            "cmake",
            "--build",
            build_dir,
            "--config",
            "Release",
            "--target",
            f"{manifest['target']}_tests",
        ],
        root,
        sdk,
    )
    if result:
        return result
    return _run(
        ["ctest", "--test-dir", build_dir, "-C", "Release", "--output-on-failure", "--no-tests=error", *(extra or [])],
        root,
        sdk,
    )


RUNNERS = {"windows": "windows-2022", "linux": "ubuntu-24.04", "macos": "macos-15"}


def generate_ci(root: Path, install_spec: str, platform_name: str = "host", force: bool = False) -> Path:
    load_manifest(root)
    path = root / ".github/workflows/build.yml"
    if path.exists() and not force:
        raise ReleaseError(f"{path} already exists; use --force to replace it")
    if not install_spec.strip() or "${{" in install_spec or any(ord(c) < 32 for c in install_spec):
        raise ReleaseError("expected a literal, single-line ENM install specification")
    if platform_name == "host":
        platform_name = normalize_platform()
    runners = list(RUNNERS.values()) if platform_name == "all" else [RUNNERS[platform_name]]
    workflow = '''name: Build application

on: [push, pull_request, workflow_dispatch]

permissions:
  contents: read

jobs:
  build:
    strategy:
      fail-fast: false
      matrix:
        os: @RUNNERS@
    runs-on: ${{ matrix.os }}
    timeout-minutes: 30
    defaults:
      run:
        shell: bash
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-python@v7
        with:
          python-version: "3.13"
      - name: Install Linux build dependencies
        if: runner.os == 'Linux'
        run: |
          sudo apt-get update
          sudo apt-get install -y ninja-build libx11-dev libxrandr-dev libxinerama-dev libxcursor-dev libxi-dev libglib2.0-dev libgl1-mesa-dev libcurl4-openssl-dev
      - name: Install ENM
        env:
          ENM_INSTALL_SPEC: @SPEC@
        run: python -m pip install -- "$ENM_INSTALL_SPEC"
      - name: Install project SDK
        env:
          GITHUB_TOKEN: ${{ github.token }}
        run: enm sdk install --project .
      - run: enm configure
      - run: enm build
      - run: enm test
      - run: enm package --format ${{ runner.os == 'Windows' && 'zip' || 'tar.gz' }}
      - uses: actions/upload-artifact@v7
        with:
          name: application-${{ runner.os }}-${{ runner.arch }}
          path: |
            dist/*.zip
            dist/*.tar.gz
            dist/*.sha256
          if-no-files-found: error
'''
    _write(path, workflow.replace("@RUNNERS@", json.dumps(runners)).replace("@SPEC@", json.dumps(install_spec)))
    return path
