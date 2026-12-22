from __future__ import annotations

import os
import locale
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from .github import ReleaseError, normalize_arch, normalize_platform
from .msvc import VisualStudio, check_sdk_abi
from .project import _cmake_text, _legacy_source, check_requirements, load_manifest, sdk_options
from .state import InstalledSdk, StateStore
from .toolchain import (
    COMPILER_MINIMUMS, BuildTools, Compiler, cmake_toolchain_args,
    compiler_meets_minimum, select_build_tools,
)
from .ui import GREEN, RED, RESET, Spinner


@dataclass
class Check:
    name: str
    status: str
    detail: str
    path: str | None = None
    required: bool = True
    parent: str | None = None


# EUI-NEO upstream requirements (from README and CMakeLists.txt)
CMAKE_MINIMUM = (3, 14)  # EUI-NEO through v0.6.7
CTEST_MINIMUM = (3, 20)  # ENM uses ctest --test-dir
VS_MINIMUM = (17, 0)  # ENM selects Visual Studio 17 2022


def _probe(
    command: str,
    args: list[str],
    minimum: tuple[int, int] | None = None,
    *,
    missing_status: str = "missing",
) -> Check:
    is_optional = missing_status == "optional"
    executable = shutil.which(command)
    if not executable:
        return Check(command, missing_status, "not found on PATH", required=not is_optional)
    try:
        result = subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Check(command, "error", str(exc), executable, required=not is_optional)
    output = (result.stdout or result.stderr).strip().splitlines()
    detail = output[0] if output else f"exit code {result.returncode}"
    status = "ok" if result.returncode == 0 else "error"
    if minimum and status == "ok":
        match = re.search(r"(\d+)\.(\d+)", detail)
        if not match:
            status = "error"
            detail += "; could not determine version"
        elif tuple(map(int, match.groups())) < minimum:
            status = "unsupported"
            detail += f"; requires >= {minimum[0]}.{minimum[1]}"
    return Check(command, status, detail, executable, required=not is_optional)


def _minimum_label(minimum: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in minimum)


@dataclass
class SdkFiles:
    sdk: InstalledSdk
    config: Path | None
    content: str
    targets: str
    files: set[Path]
    helper: bool

    @classmethod
    def inspect(cls, sdk: InstalledSdk) -> SdkFiles:
        files = {p for p in sdk.path.rglob("*") if p.is_file()}
        config = min((p for p in files if p.name == "EuiNeoConfig.cmake"), default=None)
        content = _cmake_text(config) if config else ""
        exports = [_cmake_text(p) for p in files if config and p.parent == config.parent
                   and p.match("EuiNeoTargets*.cmake")]
        targets = "\n".join([content, *exports])
        helper = bool(re.search(r"(?im)^\s*(?:function|macro)\s*\(\s*eui_neo_configure_app\b", content))
        return cls(sdk, config, content, targets, files, helper)


def _cmake_minimum(project_root: Path | None, sdk: SdkFiles | None) -> tuple[int, int]:
    minimum = CMAKE_MINIMUM
    sources = [sdk.content] if sdk else []
    if project_root and (project_root / "CMakeLists.txt").is_file():
        sources.append(_cmake_text(project_root / "CMakeLists.txt"))
    for content in sources:
        match = re.search(r'(?im)^\s*cmake_minimum_required\s*\(\s*VERSION\s+"?(\d+)\.(\d+)', content)
        if match:
            minimum = max(minimum, (int(match[1]), int(match[2])))
    return minimum


def _tool_versions(
    project_root: Path | None = None, sdk: SdkFiles | None = None, family: str | None = None
) -> tuple[Check, ...]:
    ninja_required = os.name == "nt" and family not in (None, "msvc")
    minimum = _cmake_minimum(project_root, sdk)
    if os.name == "nt" and not ninja_required:
        minimum = max(minimum, (3, 21))  # Visual Studio 17 2022 generator
    checks = [
        _probe("cmake", ["--version"], minimum),
        _probe("ctest", ["--version"], CTEST_MINIMUM),
    ]
    if ninja_required or (os.name != "nt" and shutil.which("ninja")):
        checks.append(_probe("ninja", ["--version"]))
    elif os.name != "nt":
        checks.append(_probe("make", ["--version"]))
    elif project_root is None:
        checks.append(_probe("ninja", ["--version"], missing_status="optional"))
    # Xmake support was removed in EUI-NEO v0.5.9.
    version = sdk.sdk.version if sdk else ""
    if project_root is None and re.fullmatch(r"v\d+\.\d+\.\d+", version) and (
        tuple(map(int, version[1:].split("."))) < (0, 5, 9)
    ):
        checks.append(_probe("xmake", ["--version"], missing_status="optional"))
    return tuple(checks)


def _cpp17_probe(path: Path, family: str, temp_root: Path | None = None, visual_studio=None) -> Check:
    code = (
        '#include <optional>\n'
        '#include <string_view>\n'
        'int main() {\n'
        '    std::optional<int> value = 17;\n'
        '    std::string_view text = "ok";\n'
        '    return value.value_or(0) == 17 && text.size() == 2 ? 0 : 1;\n'
        '}\n'
    )
    with tempfile.TemporaryDirectory(prefix="enm-doctor-", dir=temp_root) as directory:
        source = Path(directory) / "probe.cpp"
        source.write_text(code, encoding="utf-8")
        output = Path(directory) / ("probe.exe" if os.name == "nt" else "probe")
        if family == "msvc":
            # cl.exe needs the VS developer environment. Use vcvarsall.bat if available.
            # Explicit object path keeps probe.obj inside the temp directory.
            obj = output.with_suffix(".obj")
            vcvarsall = visual_studio.path / "VC/Auxiliary/Build/vcvarsall.bat" if visual_studio else None
            if vcvarsall and vcvarsall.is_file():
                command = f'"{vcvarsall}" x64 && "{path}" /nologo /EHsc /std:c++17 "{source}" /Fo:"{obj}" /Fe:"{output}"'
                shell = True
            else:
                command = [str(path), "/nologo", "/EHsc", "/std:c++17", str(source), f"/Fo:{obj}", f"/Fe:{output}"]
                shell = False
        else:
            command = [str(path), "-std=c++17", str(source), "-o", str(output)]
            shell = False
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding=locale.getpreferredencoding(False),
                errors="replace",
                timeout=30,
                check=False,
                shell=shell,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Check("c++17", "error", f"probe failed: {exc}", str(path))
        if result.returncode == 0 and output.is_file():
            return Check("c++17", "ok", "compiler supports C++17", str(path))
        detail = (result.stderr or result.stdout or "probe did not compile").strip().splitlines()[0]
        return Check("c++17", "unsupported", detail, str(path))


def _compiler_check(tools: BuildTools, temp_root: Path | None) -> list[Check]:
    selected = tools.selected
    if not selected:
        return []
    return [_cpp17_probe(selected.path, selected.family, temp_root, tools.visual_studio)]


def _compiler_family_checks(tools: BuildTools) -> list[Check]:
    selected = tools.selected
    by_family = {c.family: c for c in tools.compilers}
    if selected is None:
        parent = Check("compiler", "missing", "no compiler matches the requested toolchain or generator")
    else:
        by_family[selected.family] = selected
        supported = compiler_meets_minimum(selected)
        detail = f"selected compiler: {selected.family} {_minimum_label(selected.version)}"
        parent = Check("compiler", "ok" if supported else "unsupported", detail, str(selected.path))
    checks = [parent]
    for family, minimum in COMPILER_MINIMUMS.items():
        compiler = by_family.get(family)
        active = compiler is not None and compiler == selected
        if not compiler:
            checks.append(Check(family, "optional", "not found", required=False, parent="compiler"))
            continue
        detail = _minimum_label(compiler.version)
        status = "ok"
        if not compiler_meets_minimum(compiler):
            status = "unsupported" if active else "optional"
            detail += f" requires >= {_minimum_label(minimum)}"
        checks.append(Check(family, status, detail, str(compiler.path), required=active, parent="compiler"))
    return checks


def _toolchain_constraint_checks(manifest: dict, tools: BuildTools) -> list[Check]:
    toolchain = manifest.get("toolchain") or {}
    family = toolchain.get("compiler")
    if not family:
        return []
    version = toolchain.get("version", "")
    if tools.selected:
        compiler = tools.selected
        detail = f"{family} {_minimum_label(compiler.version)} matches the project constraint {version}".strip()
        return [Check("toolchain", "ok", detail, str(compiler.path))]
    expected = f"project requires {family} {version}".strip()
    current = tools.default or next(iter(tools.compilers), None)
    if not current:
        return [Check("toolchain", "missing", expected + " but no compiler was found")]
    return [Check("toolchain", "unsupported",
                  f"{expected} but current compiler is {current.family} {_minimum_label(current.version)}",
                  str(current.path))]


def _visual_studio_check(vs=None) -> list[Check]:
    if os.name != "nt":
        return []
    if not vs:
        return [Check("visual-studio", "missing", "Visual Studio 2022 with the C++ desktop workload not found")]
    checks = [
        Check(
            "visual-studio",
            "ok" if vs.complete else "error",
            f"VS {vs.version}; MSVC toolset {vs.toolset_version}"
            + ("; installation/update is incomplete" if not vs.complete else ""),
            str(vs.path),
        )
    ]
    # ENM explicitly selects the VS 2022 generator.
    version_tuple = tuple(int(part) for part in re.findall(r"\d+", vs.version))
    if version_tuple[:1] != VS_MINIMUM[:1]:
        checks.append(
            Check(
                "vs-version",
                "unsupported",
                f"Visual Studio {vs.version} does not match the Visual Studio 2022 generator",
                str(vs.path),
            )
        )
    else:
        checks.append(Check("vs-version", "ok", f"Visual Studio 2022 ({vs.version})", str(vs.path)))
    return checks


def _pkg_config_version(module: str) -> str | None:
    pkg_config = shutil.which("pkg-config")
    if not pkg_config:
        return None
    try:
        result = subprocess.run(
            [pkg_config, "--modversion", module],
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            timeout=5,
            check=False,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def _is_darwin() -> bool:
    return os.name == "posix" and os.uname().sysname == "Darwin"


def _opengl_check() -> Check:
    if os.name == "nt":
        return Check("opengl", "ok", "OpenGL is provided by the Windows SDK")
    if _is_darwin():
        framework = Path("/System/Library/Frameworks/OpenGL.framework")
        if framework.exists():
            return Check("opengl", "ok", "OpenGL framework found", str(framework))
        return Check("opengl", "missing", "OpenGL framework not found; install Xcode Command Line Tools", required=True)
    # Linux / other Unix
    version = _pkg_config_version("gl")
    if version:
        return Check("opengl", "ok", f"OpenGL {version} via pkg-config")
    return Check("opengl", "missing", "OpenGL development files not found; install mesa/libgl1-mesa-dev", required=True)


def _is_linux() -> bool:
    return os.name == "posix" and os.uname().sysname != "Darwin"


def _linux_system_deps(window_backend: str = "glfw", sdk: SdkFiles | None = None) -> list[Check]:
    if not _is_linux():
        return []
    required_modules = {
        "x11": "libx11-dev",
        "xrandr": "libxrandr-dev",
        "xinerama": "libxinerama-dev",
        "xcursor": "libxcursor-dev",
        "xi": "libxi-dev",
    }
    if window_backend != "glfw":
        required_modules.clear()
    if sdk and re.search(r"(?i)if\((?:ON|TRUE|1)\)\s*find_dependency\(X11\)", sdk.content):
        required_modules["x11"] = "libx11-dev"
    if not sdk or re.search(r"(?i)find_dependency\s*\(\s*CURL\b", sdk.content):
        required_modules["libcurl"] = "libcurl4-openssl-dev"
    if not shutil.which("pkg-config"):
        return [Check("pkg-config", "missing", "install pkg-config to check Linux development packages")]
    checks: list[Check] = []
    for module, package in required_modules.items():
        version = _pkg_config_version(module)
        if version:
            checks.append(Check(module, "ok", f"{version}"))
        else:
            checks.append(Check(module, "missing", f"{module} not found; install {package}", required=True))
    # Tray backend: either glib/gio (SNI, preferred) or GTK3 + libappindicator
    gio_version = _pkg_config_version("gio-2.0")
    appindicator_version = _pkg_config_version("appindicator3-0.1")
    gtk3_version = _pkg_config_version("gtk+-3.0")
    if gio_version:
        checks.append(Check("tray-backend", "ok", f"glib/gio {gio_version} (StatusNotifierItem tray)"))
    elif appindicator_version and gtk3_version:
        checks.append(Check("tray-backend", "ok", f"GTK3 + libappindicator {appindicator_version} (legacy tray)"))
    else:
        checks.append(
            Check(
                "tray-backend",
                "optional",
                "neither glib/gio nor GTK3+libappindicator found; tray support will fail unless disabled with -DEUI_ENABLE_TRAY=OFF",
                required=False,
            )
        )
    return checks


def _cmake_probe(root: Path, name: str, compiler: Compiler | None, vs: VisualStudio | None,
                 sdk: InstalledSdk | None, success: str) -> Check:
    build = root / "build"
    path = str(sdk.path) if sdk and name == "sdk-toolchain" else None
    configure = ["cmake", "-S", str(root), "-B", str(build)]
    if sdk:
        configure.append(f"-DCMAKE_PREFIX_PATH={sdk.path.as_posix()}")
    try:
        configure.extend(cmake_toolchain_args(compiler, vs))
    except ReleaseError as exc:
        return Check(name, "error", str(exc), path)

    for stage, command, timeout in (
        ("configure", configure, 120),
        ("build/link", ["cmake", "--build", str(build), "--config", "Release"], 180),
    ):
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding=locale.getpreferredencoding(False),
                                    errors="replace", timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Check(name, "error", f"{stage} failed: {exc}", path)
        if result.returncode:
            output = (result.stderr or "") + "\n" + (result.stdout or "")
            lines = [line.strip() for line in output.splitlines() if line.strip()]
            index = next((i for i, line in enumerate(lines) if re.search("error|fatal", line, re.I)), 0)
            excerpt = " | ".join(lines[index:index + 4]) or f"exit code {result.returncode}"
            return Check(name, "unsupported", f"{stage} failed: {excerpt}", path)
    return Check(name, "ok", success, path)


def _backend_check(name: str, tools: BuildTools, files: SdkFiles | None, temp_root: Path | None) -> Check:
    """Verify headers and libraries without starting a GUI or requiring a GPU."""
    compiler = tools.selected
    if not compiler or not compiler_meets_minimum(compiler):
        return Check(name, "unknown", "requires a working compiler", required=False)
    if name == "sdl2":
        package, mode, target = "SDL2", " CONFIG", "SDL2::SDL2"
        source = "#define SDL_MAIN_HANDLED\n#include <SDL.h>\nint main() { return SDL_Init(0); }\n"
    else:
        package, mode, target = "Vulkan", "", "Vulkan::Vulkan"
        source = ("#include <vulkan/vulkan.h>\nint main() { uint32_t count = 0;\n"
                  "return vkEnumerateInstanceExtensionProperties(nullptr, &count, nullptr); }\n")
    match = re.search(rf"(?i)find_dependency\s*\(\s*{package}\s+(\d+(?:\.\d+)*)", files.content if files else "")
    version = f" {match[1]}" if match else ""
    with tempfile.TemporaryDirectory(prefix="enm-doctor-", dir=temp_root) as directory:
        root = Path(directory)
        (root / "probe.cpp").write_text(source, encoding="utf-8")
        (root / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.14)\nproject(enm_backend LANGUAGES C CXX)\n"
            f"find_package({package}{version}{mode} REQUIRED)\n"
            "add_executable(probe probe.cpp)\n"
            f"target_link_libraries(probe PRIVATE {target})\n", encoding="utf-8",
        )
        return _cmake_probe(root, name, compiler, tools.visual_studio, files.sdk if files else None,
                            f"{package} configured and linked")


def _network_check(fetch_mode: bool) -> Check:
    try:
        request = urllib.request.Request(
            "https://github.com",
            headers={"User-Agent": "enm-doctor"},
        )
        with urllib.request.urlopen(request, timeout=5):
            return Check("network", "ok", "can reach GitHub")
    except (OSError, urllib.error.URLError, TimeoutError):
        pass
    status = "missing" if fetch_mode else "optional"
    return Check("network", status, "cannot reach github.com; required when EUI_DEPS_MODE=fetch or legacy source download is needed", required=fetch_mode)


def _scan_cmake_options(root: Path, build_dir: Path) -> dict[str, str]:
    """Read literal backend settings only from the root file and its local includes."""
    options: dict[str, str] = {}
    visited: set[Path] = set()
    excluded = {"build", "dist", "_deps", "cmakefiles", "vendor", "third_party", "3rd", ".git"}
    command = re.compile(
        r'^\s*(set|include)\s*\(\s*"?([^"\s)]+)"?(?:\s+["\x27]?([^"\x27\s)]+))?', re.I | re.M
    )

    def visit(path: Path) -> None:
        path = path.resolve()
        if path in visited or not path.is_relative_to(root) or build_dir in path.parents:
            return
        if excluded.intersection(part.lower() for part in path.relative_to(root).parts) or not path.is_file():
            return
        visited.add(path)
        for match in command.finditer(_cmake_text(path)):
            kind, name, value = match.groups()
            if kind.lower() == "include":
                for variable, base in (("CMAKE_CURRENT_LIST_DIR", path.parent), ("CMAKE_CURRENT_SOURCE_DIR", root),
                                       ("PROJECT_SOURCE_DIR", root), ("CMAKE_SOURCE_DIR", root)):
                    name = name.replace("$" + "{" + variable + "}", base.as_posix())
                if name.lower().endswith(".cmake"):
                    visit(path.parent / name)
            elif value and name in ("EUI_WINDOW_BACKEND", "EUI_RENDER_BACKEND", "EUI_DEPS_MODE"):
                options[name] = value.lower()

    visit(root / "CMakeLists.txt")
    return options


def _detect_backends(project_root: Path | None, manifest: dict | None = None) -> tuple[str, str, bool]:
    if not project_root:
        return "glfw", "opengl", False
    root = project_root.resolve()
    manifest = manifest if manifest is not None else load_manifest(root)
    build = (root / manifest.get("build_dir", "build/default")).resolve()
    options = _scan_cmake_options(root, build)
    cache_file = build / "CMakeCache.txt"
    if cache_file.is_file():
        for line in cache_file.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r"^(EUI_[A-Z0-9_]+):\w+=(.*)$", line.strip())
            if match:
                options[match[1]] = match[2].strip().strip('"').lower()
    # Legacy projects sometimes encode their backends in the build directory.
    name = build.name.lower()
    window = options.get("EUI_WINDOW_BACKEND", "sdl2" if "sdl2" in name else "glfw")
    render = options.get("EUI_RENDER_BACKEND", "vulkan" if "vk" in name or "vulkan" in name else "opengl")
    return ("sdl2" if "sdl2" in window else "glfw",
            "vulkan" if "vulkan" in render or render.startswith("vk") else "opengl",
            options.get("EUI_DEPS_MODE") == "fetch")


def _sdk_check(store: StateStore, files: SdkFiles, tools: BuildTools, deep: bool,
               temp_root: Path | None = None) -> list[Check]:
    sdk = files.sdk
    if not files.config:
        return [Check("eui-sdk", "error", f"{sdk.version} is missing EuiNeoConfig.cmake", str(sdk.path))]

    names = {p.name for p in files.files}
    header = "eui_neo.h" in names
    library = any(re.fullmatch(
        r"(?:eui_neo\.lib|(?:lib)?eui_neo(?:\.a|\.dll\.a|\.so(?:\.\d+)*|(?:\.\d+)*\.dylib))", name
    ) for name in names)
    target = re.search(r'(?im)^\s*add_library\s*\(\s*"?eui::neo"?\s+', files.targets)
    details = [
        f"{sdk.version} ({sdk.key})",
        "headers present" if header else "headers missing",
        "library present" if library else "library missing",
        "eui::neo target available" if target else "missing eui::neo target",
    ]
    if files.helper:
        details.append("eui_neo_configure_app() available")
    elif not target:
        details.append("no supported entry point")

    # Check the package's declared entry and imported files, including bundled dependencies.
    declared = re.findall(
        r'(?im)^\s*(?:IMPORTED_(?:LOCATION|IMPLIB)(?:_\w+)?|set\s*\(\s*EUI_(?:NEO_)?APP_MAIN_SOURCE)'
        r'\s+"\$\{(?:_IMPORT_PREFIX|PACKAGE_PREFIX_DIR)\}/([^"$]+)"', files.targets
    )
    missing = {name for name in declared if sdk.path / name not in files.files}
    if "EuiNeoTargets-*.cmake" in files.targets and not any(
        p.match("EuiNeoTargets-*.cmake") and p.parent == files.config.parent for p in files.files
    ):
        missing.add("EuiNeoTargets-*.cmake")
    if files.config.with_name("EuiNeoConfigVersion.cmake") not in files.files:
        missing.add("EuiNeoConfigVersion.cmake")
    if missing:
        details.append("missing exported files: " + ", ".join(sorted(missing)[:5]))
    valid = header and library and target and not missing
    checks = [Check("eui-sdk", "ok" if valid else "error", "; ".join(details), str(sdk.path))]
    if not valid:
        return checks

    compiler = tools.selected
    if sdk.platform == "windows" and compiler and compiler.family == "msvc":
        abi = check_sdk_abi(sdk, tools.visual_studio)
        checks.append(Check("msvc-sdk-abi", abi.status, abi.detail, str(sdk.path),
                            required=abi.status not in {"optional", "unknown"}))

    if deep and compiler and compiler_meets_minimum(compiler):
        try:
            legacy = None if files.helper else _legacy_source(store, sdk.version)
            checks.append(_deep_sdk_probe(sdk, files.config, compiler, temp_root, legacy, tools.visual_studio))
        except ReleaseError as exc:
            checks.append(Check("sdk-toolchain", "error", str(exc), str(sdk.path)))
    return checks


def _deep_sdk_probe(
    sdk,
    config: Path,
    compiler: Compiler | None = None,
    temp_root: Path | None = None,
    legacy_source: Path | None = None,
    visual_studio: VisualStudio | None = None,
) -> Check:
    """Configure and link a minimal application against the SDK."""
    with tempfile.TemporaryDirectory(prefix="enm-doctor-sdk-", dir=temp_root) as directory:
        root = Path(directory)
        (root / "probe.cpp").write_text(
            '#include "eui_neo.h"\n'
            "namespace app {\n"
            "const DslAppConfig& dslAppConfig() {\n"
            "    static const DslAppConfig config = DslAppConfig{}\n"
            '        .title("probe")\n'
            '        .pageId("probe")\n'
            "        .windowSize(1, 1);\n"
            "    return config;\n"
            "}\n"
            "void compose(eui::Ui&, const eui::Screen&) {}\n"
            "} // namespace app\n",
            encoding="utf-8",
        )
        legacy_cmake = ""
        if legacy_source is not None:
            source = legacy_source.as_posix()
            legacy_cmake = (
                f'    set(_enm_legacy_source "{source}")\n'
                '    get_target_property(_enm_defs eui::neo INTERFACE_COMPILE_DEFINITIONS)\n'
                '    set(_enm_entry "${_enm_legacy_source}/core/app/glfw_app_main.cpp")\n'
                '    if("${_enm_defs}" MATCHES "EUI_WINDOW_BACKEND_SDL2")\n'
                '        set(_enm_entry "${_enm_legacy_source}/core/app/sdl2_app_main.cpp")\n'
                '    endif()\n'
                '    target_sources(probe PRIVATE "${_enm_entry}")\n'
                '    target_include_directories(probe PRIVATE "${_enm_legacy_source}")\n'
            )
        (root / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.14)\n"
            "project(enm_doctor_probe LANGUAGES C CXX)\n"
            "set(CMAKE_CXX_STANDARD 17)\n"
            "set(CMAKE_CXX_STANDARD_REQUIRED ON)\n"
            f'find_package(EuiNeo {sdk.version[1:].split("-", 1)[0]} EXACT CONFIG REQUIRED PATHS "{config.parent.as_posix()}" NO_DEFAULT_PATH)\n'
            "add_executable(probe probe.cpp)\n"
            "if(COMMAND eui_neo_configure_app)\n"
            "    eui_neo_configure_app(probe)\n"
            "else()\n"
            + legacy_cmake +
            "    target_link_libraries(probe PRIVATE eui::neo)\n"
            "endif()\n",
            encoding="utf-8",
        )
        detail = f"with {compiler.family} {_minimum_label(compiler.version)}" if compiler else "with the current toolchain"
        return _cmake_probe(root, "sdk-toolchain", compiler, visual_studio, sdk,
                            f"SDK application configured and linked {detail}")


def run_doctor(
    store: StateStore,
    project_root: Path | None = None,
    deep: bool = False,
    temp_root: Path | None = None,
) -> list[Check]:
    try:
        manifest = load_manifest(project_root) if project_root else {}
    except ReleaseError as exc:
        return [Check("project", "error", str(exc), str(project_root))]

    checks: list[Check] = []
    files = None
    try:
        if project_root:
            version = manifest["eui"]["version"]
            sdk = store.get_installed(version, normalize_platform(), normalize_arch())
        else:
            sdk = store.active()
    except ReleaseError as exc:
        if project_root:
            checks.append(Check("eui-sdk", "missing", f"{exc}; run 'enm sdk install --project \"{project_root}\"'",
                                str(project_root)))
        else:
            checks.append(Check("eui-sdk", "missing", str(exc)))
    else:
        try:
            files = SdkFiles.inspect(sdk)
        except OSError as exc:
            checks.append(Check("eui-sdk", "error", str(exc), str(sdk.path)))

    family = manifest.get("toolchain", {}).get("compiler")
    with Spinner("Checking build tools"):
        checks.extend(_tool_versions(project_root, files, family))
    with Spinner("Checking compiler"):
        tools = select_build_tools(manifest)
        if os.name == "nt" and family in (None, "msvc"):
            checks.extend(_visual_studio_check(tools.visual_studio))
        checks.extend(_compiler_family_checks(tools))
        checks.extend(_compiler_check(tools, temp_root))
        checks.extend(_toolchain_constraint_checks(manifest, tools))

    blocked = [c.name for c in checks if c.required and c.status != "ok"
               and c.name in {"cmake", "make", "ninja", "compiler", "c++17", "visual-studio", "vs-version"}]
    window, render, fetch = _detect_backends(project_root, manifest)
    options = sdk_options(files.sdk, files.content) if files else {}
    requires = manifest.get("eui", {}).get("requires", {})
    if files and manifest:
        try:
            check_requirements(manifest, files.sdk, options)
        except ReleaseError as exc:
            checks.append(Check("sdk-features", "error", str(exc)))
            return checks

    window = options.get("window_backend", requires.get("window_backend", window))
    render = options.get("render_backend", requires.get("render_backend", render))
    for feature in ("markdown", "modules"):
        if feature in options:
            checks.append(Check(feature, "ok", "enabled" if options[feature] else "disabled"))
    checks.extend(_linux_system_deps(window, files))
    checks.append(Check("window-backend", "ok", f"detected window backend: {window}"))
    checks.append(Check("render-backend", "ok", f"detected render backend: {render}"))
    if render == "opengl":
        checks.append(_opengl_check())
    for backend in (window, render):
        if backend in ("sdl2", "vulkan"):
            if blocked:
                checks.append(Check(backend, "unknown", "check blocked by " + ", ".join(blocked), required=False))
            else:
                checks.append(_backend_check(backend, tools, files, temp_root))

    if files:
        with Spinner("Checking SDK and toolchain compatibility" if deep else "Checking SDK"):
            sdk_checks = _sdk_check(store, files, tools, deep and not blocked, temp_root)
            checks.extend(sdk_checks)
            if deep and blocked:
                checks.append(Check("sdk-toolchain", "unknown", "check blocked by " + ", ".join(blocked), required=False))
        if not files.helper and sdk_checks[0].status == "ok":
            fetch |= not (store.sources_dir / files.sdk.version / "core/app/glfw_app_main.cpp").is_file()
    if fetch:
        checks.append(_network_check(True))
    return checks


# ---------------------------------------------------------------------------
# Dependency auto-fix support
# ---------------------------------------------------------------------------


def _detect_package_manager() -> str | None:
    """Detect a usable system package manager."""
    if os.name == "nt":
        for manager in ("winget", "choco"):
            if shutil.which(manager):
                return manager
        return None
    if _is_darwin():
        if shutil.which("brew"):
            return "brew"
        return None
    if _is_linux():
        for manager in ("apt", "dnf", "yum", "pacman", "zypper"):
            if shutil.which(manager):
                return manager
    return None


def _apt_packages(checks: list[Check], include_optional: bool = False) -> list[str]:
    """Collect apt packages for missing Linux dependency checks."""
    mapping = {
        "cmake": "cmake",
        "ctest": "cmake",
        "make": "make",
        "ninja": "ninja-build",
        "x11": "libx11-dev",
        "xrandr": "libxrandr-dev",
        "xinerama": "libxinerama-dev",
        "xcursor": "libxcursor-dev",
        "xi": "libxi-dev",
        "opengl": "libgl1-mesa-dev",
        "libcurl": "libcurl4-openssl-dev",
        "pkg-config": "pkg-config",
        "sdl2": "libsdl2-dev",
        "vulkan": "libvulkan-dev",
        "tray-backend": "libappindicator3-dev libgtk-3-dev",
    }
    target_statuses = {"missing", "unsupported"}
    if include_optional:
        target_statuses.add("optional")
    packages: list[str] = []
    for check in checks:
        if check.status in target_statuses and check.name in mapping:
            packages.extend(mapping[check.name].split())
    return list(dict.fromkeys(packages))


def _install_command(check: Check, package_manager: str | None) -> tuple[list[str], str] | tuple[None, str]:
    """Return (command_list, description) to install/fix a single check, or (None, reason)."""
    if check.status not in {"missing", "unsupported", "optional"}:
        return None, "already satisfied"

    name = "cmake" if check.name == "ctest" else check.name

    # EUI-NEO SDK: install the exact pinned version via ENM itself.
    if name == "eui-sdk":
        if check.status != "missing":
            return None, "inspect the project configuration and SDK before reinstalling"
        if check.path:
            return [sys.executable, "-m", "enm", "sdk", "install", "--project", check.path], "install project SDK"
        match = re.search(r"EUI-NEO\s+(v[^\s(]+)", check.detail)
        version = match.group(1) if match else "latest"
        return [sys.executable, "-m", "enm", "sdk", "install", version], f"install EUI-NEO {version}"

    # Visual Studio on Windows: winget can install BuildTools but it usually
    # requires administrator privileges and a reboot; provide the command.
    if name in {"visual-studio", "vs-version"}:
        if package_manager == "winget":
            command = [
                "winget", "install", "Microsoft.VisualStudio.2022.BuildTools",
                "--override", "--wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended",
            ]
            return command, "install Visual Studio 2022 Build Tools with C++ workload (may require admin)"
        return None, "install Visual Studio 2022 Build Tools with C++ desktop workload from https://visualstudio.microsoft.com/downloads/"

    if os.name == "nt":
        windows_packages = {
            "cmake": (["winget", "install", "Kitware.CMake"], "CMake"),
            "ninja": (["winget", "install", "Ninja-build.Ninja"], "Ninja"),
            "xmake": (["winget", "install", "Xmake.Xmake"], "xmake"),
            "sdl2": (None, "download SDL2 from https://github.com/libsdl-org/SDL/releases and set SDL2_DIR to its CMake config directory"),
            "vulkan": (None, "download Vulkan SDK from https://vulkan.lunarg.com/sdk/home"),
        }
        if name in windows_packages:
            cmd, desc = windows_packages[name]
            if cmd and package_manager == "winget":
                return cmd, f"install {desc}"
            return None, desc
        return None, "no automated installer available on Windows"

    if _is_darwin():
        if package_manager != "brew":
            return None, "install Homebrew from https://brew.sh to enable automated fixes"
        brew_packages = {
            "cmake": "cmake",
            "ninja": "ninja",
            "xmake": "xmake",
            "sdl2": "sdl2",
            "vulkan": "vulkan-sdk",
        }
        if name in brew_packages:
            return ["brew", "install", brew_packages[name]], f"install {brew_packages[name]}"
        return None, "no automated Homebrew formula for this dependency"

    if _is_linux():
        # apt is handled via grouped install; other package managers use per-check mapping.
        if package_manager == "apt":
            packages = _apt_packages([check], include_optional=True)
            if packages:
                return ["sudo", "apt", "install", "-y", *packages], "install " + " ".join(packages)
            # Single-check fallback for things not grouped (e.g. cmake/ninja/xmake/sdl2/vulkan/pkg-config).
            single = {
                "cmake": "cmake",
                "ninja": "ninja-build",
                "xmake": "xmake",
                "pkg-config": "pkg-config",
                "sdl2": "libsdl2-dev",
                "vulkan": "libvulkan-dev",
            }
            if name in single:
                return ["sudo", "apt", "install", "-y", single[name]], f"install {single[name]}"
            return None, "will be grouped into a single apt install command"
        if package_manager in {"dnf", "yum"}:
            fedora_packages = {
                "make": "make",
                "cmake": "cmake",
                "ninja": "ninja-build",
                "xmake": "xmake",
                "x11": "libX11-devel",
                "xrandr": "libXrandr-devel",
                "xinerama": "libXinerama-devel",
                "xcursor": "libXcursor-devel",
                "xi": "libXi-devel",
                "opengl": "mesa-libGL-devel",
                "libcurl": "libcurl-devel",
                "pkg-config": "pkgconfig",
                "sdl2": "SDL2-devel",
                "vulkan": "vulkan-loader-devel",
                "tray-backend": "libappindicator-gtk3-devel gtk3-devel",
            }
            if name in fedora_packages:
                return ["sudo", package_manager, "install", "-y", *fedora_packages[name].split()], f"install {fedora_packages[name]}"
        if package_manager == "pacman":
            arch_packages = {
                "make": "make",
                "cmake": "cmake",
                "ninja": "ninja",
                "xmake": "xmake",
                "x11": "libx11",
                "xrandr": "libxrandr",
                "xinerama": "libxinerama",
                "xcursor": "libxcursor",
                "xi": "libxi",
                "opengl": "mesa",
                "libcurl": "curl",
                "pkg-config": "pkgconf",
                "sdl2": "sdl2",
                "vulkan": "vulkan-icd-loader",
                "tray-backend": "libappindicator-gtk3 gtk3",
            }
            if name in arch_packages:
                return ["sudo", "pacman", "-S", "--noconfirm", *arch_packages[name].split()], f"install {arch_packages[name]}"
        return None, f"no automated install mapping for {package_manager}"

    return None, "unsupported platform"


def _run_install_command(command: list[str]) -> tuple[bool, str]:
    """Run an install command and return (success, detail)."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    output = (result.stdout or result.stderr or "").strip()
    if result.returncode == 0:
        return True, output.splitlines()[0] if output else "installed"
    return False, output.splitlines()[-1] if output else f"exit code {result.returncode}"


def _prompt(question: str) -> bool:
    """Prompt the user for yes/no input."""
    try:
        answer = input(f"{question} [y/N]: ").strip().lower()
    except (EOFError, OSError):
        return False
    return answer in {"y", "yes"}


def _print_compiler_install_help(family: str, package_manager: str | None) -> None:
    """Print installation instructions for a missing compiler family."""
    if family == "msvc":
        print("MSVC must be installed manually. Download Visual Studio Build Tools from:")
        print("  https://visualstudio.microsoft.com/downloads/")
        return

    if family == "gcc":
        print("Install a matching GCC version, for example:")
        commands = {
            "apt": "sudo apt install g++",
            "brew": "brew install gcc",
            "winget": "install MinGW-w64 and add its bin directory to PATH",
            "dnf": "sudo dnf install gcc-c++",
            "yum": "sudo yum install gcc-c++",
            "pacman": "sudo pacman -S gcc",
        }
    elif family == "clang":
        print("Install a matching Clang version, for example:")
        commands = {
            "apt": "sudo apt install clang",
            "brew": "brew install llvm",
            "winget": "winget install LLVM.LLVM",
            "dnf": "sudo dnf install clang",
            "yum": "sudo yum install clang",
            "pacman": "sudo pacman -S clang",
        }
    else:
        print(f"Install a matching {family} compiler using your system package manager.")
        return

    command = commands.get(package_manager)
    if command:
        print(f"  {command}")
    else:
        print(f"  install {family}++ using your system package manager")


def _toolchain_fix_guidance(check: Check, package_manager: str | None) -> None:
    """Print remediation guidance for a toolchain constraint mismatch."""
    detail = check.detail.lower()

    required_match = re.search(r"requires\s+(\w+)", detail)
    required = required_match.group(1) if required_match else None

    current_match = re.search(r"current\s+(?:compiler\s+)?is\s+(\w+)", detail)
    current = current_match.group(1) if current_match else None

    if required is None:
        print(f"Toolchain constraint not satisfied: {check.detail}")
        print("Alternatively, run 'enm lock-compiler' to update the manifest or 'enm configure --force' to ignore the constraint.")
        return

    if "no compiler was found" in detail:
        print(f"Toolchain constraint requires {required.upper()} but no matching compiler was found.")
        _print_compiler_install_help(required, package_manager)
    elif current and current != required:
        print(f"Project requires {required.upper()} but the active compiler is {current.upper()}.")
        print(f"Run 'enm lock-compiler' to switch this project to {current.upper()}, or run 'enm configure --force' to ignore the constraint.")
        return
    else:
        print(f"Toolchain constraint not satisfied: {check.detail}")
        _print_compiler_install_help(required, package_manager)

    print("Alternatively, run 'enm lock-compiler' to update the manifest or 'enm configure --force' to ignore the constraint.")


def _refresh_windows_path() -> None:
    """Include newly installed tools in this process only, keeping shell-specific paths."""
    if sys.platform != "win32":
        return
    import winreg

    path = os.environ.get("PATH", "").split(os.pathsep)
    seen = {os.path.normcase(os.path.normpath(item)) for item in path}
    added = []
    for hive, key in (
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    ):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value, _ = winreg.QueryValueEx(handle, "Path")
        except OSError:
            continue
        for item in os.path.expandvars(value).split(os.pathsep):
            normalized = os.path.normcase(os.path.normpath(item))
            if item and normalized not in seen:
                seen.add(normalized)
                added.append(item)
    if added:
        os.environ["PATH"] = os.pathsep.join(path + added)


def fix_missing_dependencies(
    checks: list[Check], *, yes: bool = False, force: bool = False, sdk_home: str | None = None
) -> list[Check]:
    """Interactively offer to install missing/unsupported dependencies.

    Prompt once per command. The caller rechecks installed dependencies.
    """
    attempted: dict[tuple[str, ...], int] = {}
    duplicates: dict[int, int] = {}
    package_manager = _detect_package_manager()
    approved_apt: list[tuple[int, Check, list[str], str]] = []

    # Toolchain constraints need guidance rather than automated installation.
    for check in checks:
        if check.name == "toolchain" and check.status in {"missing", "unsupported"}:
            _toolchain_fix_guidance(check, package_manager)

    def _prompt_install_check(check: Check, index: int, auto: bool) -> None:
        command, description = _install_command(check, package_manager)
        if command is None:
            print(f"  Cannot auto-fix {check.name}: {description}")
            return
        if check.name == "eui-sdk" and sdk_home:
            command[3:3] = ["--home", sdk_home]
        if tuple(command) in attempted:
            duplicates[index] = attempted[tuple(command)]
            return
        attempted[tuple(command)] = index
        if not auto:
            if not _prompt(f"Install/fix {check.name} ({description})?"):
                return
        # Batch apt packages to avoid repeated sudo prompts; install others immediately.
        if package_manager == "apt" and len(command) >= 4 and command[:4] == ["sudo", "apt", "install", "-y"]:
            approved_apt.append((index, check, command[4:], description))
            return
        with Spinner(f"Installing {check.name}: {description}"):
            success, detail = _run_install_command(command)
        if success:
            print(f"  {GREEN}ok{RESET}: {check.name} {detail}" if sys.stderr.isatty() else f"  ok: {check.name} {detail}")
            checks[index] = Check(check.name, "fixed", f"installed: {description}", check.path, check.required)
        else:
            print(f"  {RED}failed{RESET}: {check.name} {detail}" if sys.stderr.isatty() else f"  failed: {check.name} {detail}")

    # 1) Required items: auto-install with --yes, otherwise prompt one by one.
    for index, check in enumerate(checks):
        if check.status in {"missing", "unsupported"} and check.required:
            _prompt_install_check(check, index, auto=yes)

    # 2) Optional items: only offered when force=True; always prompt one by one.
    if force:
        for index, check in enumerate(checks):
            if check.status == "optional" and not check.required:
                _prompt_install_check(check, index, auto=False)

    # 3) Install all approved apt packages in one command.
    if approved_apt:
        packages: list[str] = []
        for _index, _check, pkgs, _description in approved_apt:
            packages.extend(pkgs)
        packages = list(dict.fromkeys(packages))
        updated, detail = _run_install_command(["sudo", "apt", "update"])
        if not updated:
            print(f"  failed: apt update: {detail}")
            return checks
        message = f"Installing approved packages via apt: {' '.join(packages)}"
        with Spinner(message):
            success, detail = _run_install_command(["sudo", "apt", "install", "-y", *packages])
        if success:
            print(f"  {GREEN}ok{RESET}: {message} {detail}" if sys.stderr.isatty() else f"  ok: {message} {detail}")
            for index, _check, _pkgs, description in approved_apt:
                checks[index] = Check(_check.name, "fixed", f"installed: {description}", _check.path, _check.required)
        else:
            print(f"  {RED}failed{RESET}: {message} {detail}" if sys.stderr.isatty() else f"  failed: {message} {detail}")

    for index, original in duplicates.items():
        if checks[original].status == "fixed":
            check = checks[index]
            checks[index] = Check(check.name, "fixed", checks[original].detail, check.path, check.required)
    if any(check.status == "fixed" for check in checks):
        _refresh_windows_path()
    return checks


def checks_as_dict(checks: list[Check]) -> list[dict[str, object]]:
    return [asdict(check) for check in checks]
