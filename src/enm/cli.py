from __future__ import annotations

import argparse
import contextlib
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import __version__
from .doctor import Check, checks_as_dict, fix_missing_dependencies, run_doctor
from .github import (
    ReleaseClient, ReleaseError, normalize_arch, normalize_platform, normalize_tag,
    pinned_sdk_release, validate_sdk_source,
)
from .package import deploy, package_stage
from .project import (
    build,
    check_sdk_digest,
    configure,
    create_project,
    find_project,
    generate_ci,
    load_manifest,
    supports_external_apps,
    test,
)
from .state import StateStore
from .toolchain import Compiler, compiler_meets_minimum, detect_compilers
from .ui import CYAN, GREEN, RED, YELLOW, Spinner, color, level_label, yes_no


def _store(args: argparse.Namespace) -> StateStore:
    root = Path(args.home).expanduser() if getattr(args, "home", None) else None
    return StateStore(root)


def _release_version(args: argparse.Namespace, store: StateStore) -> str:
    if getattr(args, "version", None):
        if args.version == "latest":
            return ReleaseClient().get_release("latest").tag
        return normalize_tag(args.version)
    try:
        return store.active().version
    except ReleaseError:
        return ReleaseClient().get_release("latest").tag


def _print_checks(checks: list, *, json_output: bool = False) -> int:
    if json_output:
        print(json.dumps(checks_as_dict(checks), indent=2))
    else:
        symbols = {"ok": "OK", "optional": "--", "missing": "!!", "unsupported": "!!", "error": "!!", "fixed": "++"}
        children_by_parent: dict[str, list] = {}
        top_level = []
        for check in checks:
            if getattr(check, "parent", None):
                children_by_parent.setdefault(check.parent, []).append(check)
            else:
                top_level.append(check)

        def _render_check(check, level: int = 0) -> None:
            location = f" [{check.path}]" if check.path else ""
            symbol = symbols.get(check.status, "??")
            symbol_color = (
                GREEN if check.status in {"ok", "fixed"}
                else RED if check.status in {"missing", "unsupported", "error"}
                else YELLOW if symbol == "??"
                else None
            )
            rendered = color(f"{symbol:>2}", symbol_color) if symbol_color else f"{symbol:>2}"
            required_marker = " (optional)" if not check.required and check.status != "unknown" else ""
            prefix = "  " * level
            print(f"{prefix}{rendered} {check.name:<18} {check.detail}{required_marker}{location}")
            for child in children_by_parent.get(check.name, []):
                _render_check(child, level=level + 1)

        for check in top_level:
            _render_check(check)
    return 1 if any(
        check.status in {"missing", "error", "unsupported"} and check.required
        for check in checks
    ) else 0


def _doctor_run_and_print(args: argparse.Namespace) -> int:
    checks = run_doctor(
        _store(args),
        project_root=Path(args.project) if getattr(args, "project", None) else None,
        deep=args.deep,
    )
    return _print_checks(checks, json_output=args.json)


def cmd_doctor(args: argparse.Namespace) -> int:
    return _doctor_run_and_print(args)


def cmd_doctor_fix(args: argparse.Namespace) -> int:
    if args.yes and args.force:
        print("error: --yes cannot be combined with --force to avoid accidental optional installs", file=sys.stderr)
        return 2
    json_output = getattr(args, "json", False)
    if json_output and not args.yes:
        print("error: doctor fix --json requires --yes because JSON mode cannot prompt interactively", file=sys.stderr)
        return 2
    checks = run_doctor(
        _store(args),
        project_root=Path(args.project) if getattr(args, "project", None) else None,
        deep=args.deep,
    )
    with contextlib.redirect_stdout(sys.stderr) if json_output else contextlib.nullcontext():
        checks = fix_missing_dependencies(checks, yes=args.yes, force=args.force, sdk_home=args.home)
    fixed_names = {check.name for check in checks if check.status == "fixed"}
    # Re-run doctor to verify fixes if anything was marked fixed.
    if fixed_names:
        print("\nRe-running doctor to verify fixes...", file=sys.stderr if json_output else sys.stdout)
        checks = run_doctor(
            _store(args),
            project_root=Path(args.project) if getattr(args, "project", None) else None,
            deep=args.deep,
        )
        for index, check in enumerate(checks):
            if check.name in fixed_names and check.status == "ok":
                checks[index] = Check(check.name, "fixed", check.detail, check.path, check.required)
    return _print_checks(checks, json_output=json_output)


def cmd_about(args: argparse.Namespace) -> int:
    banner = (
        "███████╗███╗   ██╗███╗   ███╗\n"
        "██╔════╝████╗  ██║████╗ ████║\n"
        "█████╗  ██╔██╗ ██║██╔████╔██║\n"
        "██╔══╝  ██║╚██╗██║██║╚██╔╝██║\n"
        "███████╗██║ ╚████║██║ ╚═╝ ██║\n"
        "╚══════╝╚═╝  ╚═══╝╚═╝     ╚═╝"
    )
    print(color(banner, CYAN))
    print()
    print(color(f"ENM v{__version__} · maintained by MRoldL001 · MITNC-1.0", CYAN))
    print()

    done = threading.Event()

    def _wait_for_enter() -> None:
        try:
            input()
        finally:
            done.set()

    threading.Thread(target=_wait_for_enter, daemon=True).start()
    with Spinner("Press Enter to continue..."):
        while not done.is_set():
            time.sleep(0.05)
    return 0


def cmd_lock_compiler(args: argparse.Namespace) -> int:
    root = _project(args)
    manifest = load_manifest(root)
    compilers = [c for c in detect_compilers() if compiler_meets_minimum(c)]
    if not compilers:
        print("error: no supported compiler found (msvc, gcc, clang)", file=sys.stderr)
        return 2
    if len(compilers) == 1:
        selected = compilers[0]
    else:
        print("Multiple compilers detected. Select one:")
        for index, compiler in enumerate(compilers, 1):
            version = ".".join(str(part) for part in compiler.version)
            print(f"  {index}. {compiler.family} {version} ({compiler.path})")
        selected = None
        while selected is None:
            try:
                choice = int(input("Enter number: ")) - 1
                if 0 <= choice < len(compilers):
                    selected = compilers[choice]
            except ValueError:
                pass
            if selected is None:
                print("Invalid choice.")

    manifest.setdefault("toolchain", {})
    manifest["toolchain"]["compiler"] = selected.family
    if len(selected.version) >= 2:
        version_constraint = f"={selected.version[0]}.{selected.version[1]}"
    elif len(selected.version) == 1:
        version_constraint = f"={selected.version[0]}"
    else:
        version_constraint = ""
    manifest["toolchain"]["version"] = version_constraint
    (root / "enm-project.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"locked toolchain: {selected.family} {version_constraint}".strip())
    return 0


def cmd_sdk_list(args: argparse.Namespace) -> int:
    store = _store(args)
    with Spinner("Reading EUI-NEO Releases"):
        client = ReleaseClient()
        releases = (
            [client.get_release(args.version, include_prerelease=args.include_prerelease)]
            if args.version
            else client.list_releases(include_prerelease=args.include_prerelease)
        )
    state = store.load()
    platform_name = normalize_platform()
    arch = normalize_arch()
    key = f"{platform_name}-{arch}"
    rows = []
    for release in releases:
        available = any(f"-{key}-sdk." in asset.name.lower() for asset in release.assets)
        rows.append(
            {
                "version": release.tag,
                "published_at": release.published_at,
                "prerelease": release.prerelease,
                "sdk_available": available,
                "installed": key in state["installed"].get(release.tag, {}),
                "active": state["active"].get(key) == release.tag,
            }
        )
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(f"{'VERSION':<18} {'PUBLISHED':<12} {'HOST SDK':<8} {'INSTALLED':<9} ACTIVE")
        for row in rows:
            print(
                f"{row['version']:<18} {row['published_at'][:10]:<12} "
                f"{yes_no(row['sdk_available']):<17} "
                f"{yes_no(row['installed']):<18} "
                f"{'*' if row['active'] else ''}"
            )
    return 0


def cmd_sdk_installed(args: argparse.Namespace) -> int:
    state = _store(args).load()
    key = f"{normalize_platform()}-{normalize_arch()}"
    active = state["active"].get(key)
    rows = [
        {
            "version": version,
            "active": version == active,
            "path": details[key]["path"],
            "platform": key,
            "source": details[key].get("source", "github"),
            "sha256": details[key]["sha256"],
        }
        for version, details in sorted(state["installed"].items(), reverse=True)
        if key in details
    ]
    if args.json:
        print(json.dumps(rows, indent=2))
    elif not rows:
        print(f"No SDKs are installed for {key}.")
    else:
        print(f"{'VERSION':<18} {'ACTIVE':<7} PATH")
        for row in rows:
            print(f"{row['version']:<18} {('*' if row['active'] else ''):<7} {row['path']}")
    return 0


def cmd_sdk_install(args: argparse.Namespace) -> int:
    store = _store(args)
    platform_name = normalize_platform()
    arch = normalize_arch()
    version = args.version or "latest"
    eui = {}
    if args.project:
        if args.version:
            raise ReleaseError("choose either VERSION or --project")
        eui = load_manifest(_project(args))["eui"]
        version = eui["version"]
    source = args.source if args.source is not None else eui.get("source", "github")
    validate_sdk_source(source)
    pin = eui.get("sha256", {}).get(f"{platform_name}-{arch}")
    if args.allow_unverified and (source != "github" or pin):
        raise ReleaseError("--allow-unverified cannot be used with mirrors or a project SHA-256 pin")
    if args.project and not args.force:
        try:
            existing = store.get_installed(version, platform_name, arch)
        except ReleaseError:
            pass
        else:
            check_sdk_digest(eui, existing)
            print(f"already installed {version} at {existing.path}")
            return 0
    with Spinner("Downloading and installing EUI-NEO SDK"):
        if pin:
            release = pinned_sdk_release(version, platform_name, arch, pin)
            if release.prerelease and not args.include_prerelease:
                raise ReleaseError(f"{version} is a prerelease; pass --include-prerelease to use it")
        else:
            release = ReleaseClient().get_release(
                version, include_prerelease=args.include_prerelease
            )
        installed = store.install(
            release,
            platform_name,
            arch,
            force=args.force,
            allow_unverified=args.allow_unverified,
            source=source,
        )
    active = store.active(platform_name, arch)
    if active.version == installed.version:
        print(f"installed and activated {installed.version} at {installed.path}")
    else:
        print(f"installed {installed.version} at {installed.path}")
        print(f"active SDK remains {active.version}; run 'enm sdk use {installed.version}' to switch")
    return 0


def cmd_sdk_use(args: argparse.Namespace) -> int:
    installed = _store(args).set_active(
        normalize_tag(args.version), normalize_platform(), normalize_arch()
    )
    print(f"active SDK: {installed.version} ({installed.platform}-{installed.arch})")
    print(installed.path)
    return 0


def cmd_sdk_path(args: argparse.Namespace) -> int:
    print(_store(args).active().path)
    return 0


def cmd_sdk_uninstall(args: argparse.Namespace) -> int:
    version = normalize_tag(args.version)
    removed = _store(args).uninstall(
        version,
        normalize_platform(),
        normalize_arch(),
        force=args.force,
    )
    print(f"removed SDK {version}: {removed}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    if args.ci and not args.install_spec:
        raise ReleaseError("--ci github requires --install-spec with a real ENM source")
    if (args.install_spec or args.platform != "host") and not args.ci:
        raise ReleaseError("--install-spec and --platform require --ci github")
    store = _store(args)
    version = _release_version(args, store)
    try:
        selected_sdk = store.get_installed(version, normalize_platform(), normalize_arch())
    except ReleaseError:
        selected_sdk = None
    if selected_sdk and not supports_external_apps(selected_sdk):
        raise ReleaseError(
            f"EUI-NEO SDK {version} cannot create an external application because it exports "
            "neither eui_neo_configure_app() nor eui::neo. Install a compatible SDK, activate it with "
            "'enm sdk use VERSION', or pass 'enm init --version VERSION'."
        )
    destination = Path(args.path or args.name)
    result = create_project(destination, args.name, version, force=args.force, sdk_source=args.sdk_source)
    print(f"created {result}")
    print(f"pinned EUI-NEO release: {version}")
    if args.ci:
        path = generate_ci(result, args.install_spec, args.platform, args.force)
        print(f"created GitHub Actions workflow: {path}")
    return 0


def _project(args: argparse.Namespace) -> Path:
    return find_project(Path(args.project) if args.project else None)


def _extra(args: argparse.Namespace) -> list[str]:
    return args.extra[1:] if args.extra[:1] == ["--"] else args.extra


def cmd_configure(args: argparse.Namespace) -> int:
    return configure(_project(args), _store(args), _extra(args), force=args.force)


def cmd_build(args: argparse.Namespace) -> int:
    return build(_project(args), _store(args), _extra(args), force=args.force)


def cmd_test(args: argparse.Namespace) -> int:
    return test(_project(args), _store(args), _extra(args), force=args.force)


def cmd_deploy(args: argparse.Namespace) -> int:
    root = _project(args)
    result = deploy(
        root,
        _store(args),
        destination=Path(args.destination) if args.destination else None,
        binary=Path(args.binary) if args.binary else None,
        force=args.force,
    )
    print(result)
    return 0


def cmd_package(args: argparse.Namespace) -> int:
    root = _project(args)
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist, prefix=".enm-") as temporary:
        stage = deploy(root, _store(args), binary=Path(args.binary) if args.binary else None,
                       staging_root=Path(temporary))
        archive, sidecar = package_stage(stage, args.format, dist)
    print(archive)
    print(sidecar)
    return 0


def cmd_ci_init(args: argparse.Namespace) -> int:
    root = _project(args)
    path = generate_ci(root, args.install_spec, args.platform, args.force)
    print(path)
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="enm", description="ENM - unofficial EUI-NEO toolchain manager")
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    root.add_argument("--home", help="override ENM state directory")
    commands = root.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="inspect the local build environment")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--project", help="project directory to infer backend requirements from")
    doctor.add_argument("--deep", action="store_true", help="configure and link a real application against the active SDK")
    doctor.set_defaults(func=cmd_doctor)

    doctor_sub = doctor.add_subparsers(dest="doctor_command")
    doctor_fix = doctor_sub.add_parser("fix", help="install missing dependencies")
    doctor_fix.add_argument("--yes", action="store_true", help="auto-confirm required dependency installations")
    doctor_fix.add_argument("--force", action="store_true", help="also offer to install optional dependencies (cannot be combined with --yes)")
    doctor_fix.add_argument("--project", default=argparse.SUPPRESS, help="project directory to infer backend requirements from")
    doctor_fix.add_argument("--deep", action="store_true", default=argparse.SUPPRESS, help="configure and link a real application against the selected SDK")
    doctor_fix.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    doctor_fix.set_defaults(func=cmd_doctor_fix)

    sdk = commands.add_parser("sdk", help="manage SDKs from GitHub Releases")
    sdk_commands = sdk.add_subparsers(dest="sdk_command", required=True)
    sdk_list = sdk_commands.add_parser("list", help="list versions from GitHub Releases")
    sdk_list.add_argument("version", nargs="?", help="show only this EUI release tag")
    sdk_list.add_argument("--include-prerelease", action="store_true")
    sdk_list.add_argument("--json", action="store_true")
    sdk_list.set_defaults(func=cmd_sdk_list)
    installed = sdk_commands.add_parser("installed", help="list SDKs installed for this computer")
    installed.add_argument("--json", action="store_true")
    installed.set_defaults(func=cmd_sdk_installed)
    install = sdk_commands.add_parser("install", help="download and verify a release SDK")
    install.add_argument("version", nargs="?")
    install.add_argument("--project", help="install the SDK pinned by this project if missing")
    install.add_argument("--source", help="override SDK source for this install: github or HTTPS mirror base URL")
    install.add_argument("--include-prerelease", action="store_true")
    install.add_argument("--force", action="store_true")
    install.add_argument("--allow-unverified", action="store_true")
    install.set_defaults(func=cmd_sdk_install)
    use = sdk_commands.add_parser("use", help="activate an installed SDK")
    use.add_argument("version")
    use.set_defaults(func=cmd_sdk_use)
    sdk_path = sdk_commands.add_parser("path", help="print the active SDK path")
    sdk_path.set_defaults(func=cmd_sdk_path)
    uninstall = sdk_commands.add_parser("uninstall", help="remove one installed SDK version")
    uninstall.add_argument("version", help="required EUI release tag, for example v0.6.7")
    uninstall.add_argument("--force", action="store_true", help="allow removing the active SDK")
    uninstall.set_defaults(func=cmd_sdk_uninstall)

    init = commands.add_parser("init", help="create an external EUI application")
    init.add_argument("name")
    init.add_argument("--path")
    init.add_argument("--version", help="EUI release tag; defaults to active or latest")
    init.add_argument("--sdk-source", default="github", help="save github or an HTTPS mirror base URL in eui.source")
    init.add_argument("--force", action="store_true")
    init.add_argument("--ci", choices=("github",), help="also initialize a CI provider")
    init.add_argument("--install-spec", help="pip source for ENM; required with --ci")
    init.set_defaults(func=cmd_init)

    for name, function, help_text in (
        ("configure", cmd_configure, "configure the current project"),
        ("build", cmd_build, "build the current project"),
        ("test", cmd_test, "test the current project"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--project")
        command.add_argument("--force", action="store_true", help="ignore toolchain and EUI SDK mismatch warnings")
        command.add_argument("extra", nargs=argparse.REMAINDER)
        command.set_defaults(func=function)

    deploy_parser = commands.add_parser("deploy", help="stage a built application")
    deploy_parser.add_argument("--project")
    deploy_parser.add_argument("--destination")
    deploy_parser.add_argument("--binary")
    deploy_parser.add_argument("--force", action="store_true")
    deploy_parser.set_defaults(func=cmd_deploy)

    package_parser = commands.add_parser("package", help="stage and archive a built application")
    package_parser.add_argument("--project")
    package_parser.add_argument("--binary")
    package_parser.add_argument("--format", choices=("zip", "tar.gz"), default="zip")
    package_parser.set_defaults(func=cmd_package)

    about_parser = commands.add_parser("about", help="show ENM banner, version, and credits")
    about_parser.set_defaults(func=cmd_about)

    lock_compiler_parser = commands.add_parser("lock-compiler", help="lock the current compiler into the project manifest")
    lock_compiler_parser.add_argument("--project", help="project directory")
    lock_compiler_parser.set_defaults(func=cmd_lock_compiler)

    ci = commands.add_parser("ci", help="manage consumer CI")
    ci_commands = ci.add_subparsers(dest="ci_command", required=True)
    ci_init = ci_commands.add_parser("init", help="initialize CI for a project")
    ci_init.add_argument("provider", choices=("github",))
    ci_init.add_argument("--project")
    ci_init.add_argument("--install-spec", required=True, help="pip source for ENM")
    ci_init.add_argument("--force", action="store_true", help="replace an existing workflow")
    for command in (init, ci_init):
        command.add_argument("--platform", choices=("host", "windows", "linux", "macos", "all"),
                             default="host", help="GitHub Actions build platform (default: host)")
    ci_init.set_defaults(func=cmd_ci_init)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ReleaseError, OSError) as exc:
        print(f"{level_label('error', sys.stderr)}: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("cancelled", file=sys.stderr)
        return 130
