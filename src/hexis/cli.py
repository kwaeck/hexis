"""Unified `hexis` console CLI entry point."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hexis import __version__
from hexis import core as hx
from hexis import init as hx_init
from hexis import sbom as hx_sbom
from hexis import scan as hx_scan


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--reference",
        type=Path,
        default=None,
        help="Path to hexis.json (defaults to the packaged Hexis reference)",
    )
    parser.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Project directory (default: current directory)",
    )
    parser.add_argument(
        "--no-user-config",
        action="store_true",
        help="Ignore user-level ~/.config/hexis/ configuration",
    )


def _resolve_ref(arg: Path | None) -> Path:
    return arg if arg is not None else hx.default_reference_path()


def _cmd_init(args: argparse.Namespace) -> int:
    ref_path = _resolve_ref(args.reference)
    if args.list:
        try:
            ref = hx.load_reference(ref_path)
            hx_init.print_catalog(ref, hx.load_registry(ref))
            return 0
        except hx.HexisError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    user_cfg = None if args.no_user_config else hx.default_user_config()
    return hx_init.run_init(
        reference_path=ref_path,
        project_dir=args.project,
        user_config_path=user_cfg,
        regenerate=False,
        check_only=False,
        preset=args.preset,
        profiles_csv=args.profiles,
        library_csv=args.library,
        no_default_library=args.no_default_library,
        auto_detect=args.auto,
        mode=args.mode,
        max_bytes=args.max_bytes,
        target=args.target,
        force=args.force,
        dry_run=args.dry_run,
        json_output=args.json,
    )


def _cmd_regenerate(args: argparse.Namespace) -> int:
    user_cfg = None if args.no_user_config else hx.default_user_config()
    return hx_init.run_init(
        reference_path=_resolve_ref(args.reference),
        project_dir=args.project,
        user_config_path=user_cfg,
        regenerate=True,
        check_only=False,
        mode=args.mode,
        max_bytes=args.max_bytes,
        target=args.target,
        force=args.force,
        dry_run=args.dry_run,
        json_output=args.json,
    )


def _cmd_check(args: argparse.Namespace) -> int:
    user_cfg = None if args.no_user_config else hx.default_user_config()
    return hx_init.run_init(
        reference_path=_resolve_ref(args.reference),
        project_dir=args.project,
        user_config_path=user_cfg,
        regenerate=True,
        check_only=True,
        mode=args.mode,
        max_bytes=args.max_bytes,
        target=args.target,
        json_output=args.json,
    )


def _cmd_extract(args: argparse.Namespace) -> int:
    ref_path = _resolve_ref(args.reference)
    user_cfg = None if args.no_user_config else (args.user_config or hx.default_user_config())
    try:
        doc = hx.extract(ref_path, args.project, user_cfg)
        if args.mode == "compact":
            budget = args.max_bytes if args.max_bytes is not None else hx.DEFAULT_COMPACT_BUDGET
            markdown = hx.render_compact_markdown(doc, max_bytes=budget, context_rel_prefix=args.context_prefix)
            if args.context_dir is not None:
                hx.write_context_files(args.context_dir, hx.build_context_files(doc))
        else:
            markdown = hx.render_markdown(doc, context_rel_prefix=args.context_prefix if args.context_dir else None)
            if args.max_bytes is not None and len(markdown.encode("utf-8")) > args.max_bytes:
                raise hx.HexisError(
                    f"Full output ({len(markdown.encode('utf-8'))} UTF-8 bytes) exceeds --max-bytes ({args.max_bytes})"
                )
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.format == "json":
        payload = {k: v for k, v in doc.items() if not k.startswith("_")}
        if args.mode == "compact":
            payload["mode"] = "compact"
            payload["rendered_bytes"] = len(markdown.encode("utf-8"))
            payload["context_files"] = sorted(hx.build_context_files(doc).keys())
        rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    else:
        rendered = markdown

    if args.stats:
        sys.stderr.write(hx.format_stats(hx.compute_stats(doc, markdown, args.mode)))
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


def _cmd_scan(args: argparse.Namespace, *, force_review: bool = False) -> int:
    ref_path = _resolve_ref(args.reference)
    user_cfg = None if args.no_user_config else hx.default_user_config()
    try:
        result = hx_scan.execute_scan(
            reference_path=ref_path,
            project_dir=args.project,
            user_config_path=user_cfg,
            external_checks_dir=getattr(args, "checks_dir", None),
            allow_empty_checks=getattr(args, "allow_empty_checks", False),
            run_auditors=getattr(args, "run_auditors", False),
        )
    except (hx.HexisError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    fmt = "review-prompt" if force_review else args.format
    if fmt == "json":
        payload = {k: v for k, v in result.items() if not k.startswith("_")}
        rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    elif fmt == "sarif":
        rendered = json.dumps(hx_scan.render_sarif(result), indent=2, ensure_ascii=False) + "\n"
    elif fmt == "review-prompt":
        rendered = hx_scan.render_review_prompt(result)
    else:
        rendered = hx_scan.render_text(result)

    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    if force_review:
        return 0
    return hx_scan.exit_code_for_result(result, fail_on=args.fail_on, strict=args.strict)


def _cmd_sbom(args: argparse.Namespace) -> int:
    ref_path = _resolve_ref(args.reference)
    user_cfg = None if args.no_user_config else hx.default_user_config()
    try:
        hx_scan.validate_project_dir(args.project)
        doc = hx.extract(ref_path, args.project, user_cfg)
    except (hx.HexisError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    sbom, coverage = hx_sbom.generate_sbom(
        args.project,
        doc,
        allow_bun_adapter=args.allow_bun_adapter,
    )
    rendered = json.dumps(sbom, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    if args.coverage_out:
        args.coverage_out.write_text(json.dumps(coverage, indent=2) + "\n", encoding="utf-8")

    if coverage["status"] in ("partial", "unsupported"):
        sys.stderr.write(f"hexis-sbom: coverage={coverage['status']} ({coverage['total_components']} components)\n")
        for m in coverage["manifests"]:
            if m["status"] in ("unsupported", "malformed"):
                sys.stderr.write(f"  - {m['manifest']} [{m['status']}]: {m['note']}\n")
        if not args.best_effort:
            return 1
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    ref_path = _resolve_ref(args.reference)
    user_cfg = None if args.no_user_config else hx.default_user_config()
    rc_check = hx_init.run_init(
        reference_path=ref_path,
        project_dir=args.project,
        user_config_path=user_cfg,
        regenerate=True,
        check_only=True,
        mode=None,
        target=args.target,
    )
    scan_ns = argparse.Namespace(
        reference=ref_path,
        project=args.project,
        no_user_config=args.no_user_config,
        checks_dir=None,
        allow_empty_checks=False,
        run_auditors=args.run_auditors,
        format="text",
        output=None,
        fail_on="error",
        strict=args.strict,
    )
    rc_scan = _cmd_scan(scan_ns, force_review=False)
    return 0 if (rc_check == 0 and rc_scan == 0) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hexis",
        description="Hexis — engineering guidance, software library, security scanner, and SBOM CLI.",
    )
    parser.add_argument("--version", action="version", version=f"hexis {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Detect stack and safely initialise Hexis in a project")
    _add_common(p_init)
    p_init.add_argument("--list", action="store_true", help="List presets, bundles, and library groups")
    p_init.add_argument("--auto", action="store_true", help="Accept detected stack without prompting")
    p_init.add_argument("--preset", type=str, default=None, help="Preset ID from manifest.yml")
    p_init.add_argument("--profiles", type=str, default=None, help="Comma-separated profile/bundle IDs")
    p_init.add_argument("--library", type=str, default=None, help="Comma-separated library selectors")
    p_init.add_argument("--no-default-library", action="store_true", help="Skip default library selectors")
    p_init.add_argument("--mode", choices=("compact", "full"), default="compact")
    p_init.add_argument("--max-bytes", type=int, default=None)
    p_init.add_argument("--target", choices=("claude", "codex", "antigravity", "all", "none"), default=None)
    p_init.add_argument("--force", action="store_true")
    p_init.add_argument("--dry-run", action="store_true")
    p_init.add_argument("--json", action="store_true", help="Emit JSON for dry-run or detection ambiguity")
    p_init.set_defaults(func=_cmd_init)

    # regenerate
    p_regen = sub.add_parser("regenerate", help="Recompile managed outputs from existing .hexis.json")
    _add_common(p_regen)
    p_regen.add_argument("--mode", choices=("compact", "full"), default=None)
    p_regen.add_argument("--max-bytes", type=int, default=None)
    p_regen.add_argument("--target", choices=("claude", "codex", "antigravity", "all", "none"), default=None)
    p_regen.add_argument("--force", action="store_true")
    p_regen.add_argument("--dry-run", action="store_true")
    p_regen.add_argument("--json", action="store_true")
    p_regen.set_defaults(func=_cmd_regenerate)

    # check
    p_chk = sub.add_parser("check", help="Read-only drift check on managed instructions and context")
    _add_common(p_chk)
    p_chk.add_argument("--mode", choices=("compact", "full"), default=None)
    p_chk.add_argument("--max-bytes", type=int, default=None)
    p_chk.add_argument("--target", choices=("claude", "codex", "antigravity", "all", "none"), default=None)
    p_chk.add_argument("--json", action="store_true")
    p_chk.set_defaults(func=_cmd_check)

    # extract
    p_ext = sub.add_parser("extract", help="Extract compiled LLM instructions to stdout or file")
    _add_common(p_ext)
    p_ext.add_argument("--user-config", type=Path, default=None)
    p_ext.add_argument("--mode", choices=("full", "compact"), default="full")
    p_ext.add_argument("--max-bytes", type=int, default=None)
    p_ext.add_argument("--context-dir", type=Path, default=None)
    p_ext.add_argument("--context-prefix", type=str, default=".hexis/context")
    p_ext.add_argument("--stats", action="store_true")
    p_ext.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_ext.add_argument("--output", type=Path, default=None)
    p_ext.set_defaults(func=_cmd_extract)

    # scan
    p_scan = sub.add_parser("scan", help="Run stack-aware security checks against a project")
    _add_common(p_scan)
    p_scan.add_argument("--checks-dir", type=Path, default=None)
    p_scan.add_argument("--allow-empty-checks", action="store_true")
    p_scan.add_argument("--format", choices=("text", "json", "sarif", "review-prompt"), default="text")
    p_scan.add_argument("--fail-on", choices=("error", "warning", "none"), default="error")
    p_scan.add_argument("--strict", action="store_true", help="Fail on empty_scope or filename_only_ok")
    p_scan.add_argument("--run-auditors", action="store_true")
    p_scan.add_argument("--output", type=Path, default=None)
    p_scan.set_defaults(func=lambda a: _cmd_scan(a, force_review=False))

    # review
    p_rev = sub.add_parser("review", help="Generate a grounded local security review brief")
    _add_common(p_rev)
    p_rev.add_argument("--checks-dir", type=Path, default=None)
    p_rev.add_argument("--allow-empty-checks", action="store_true")
    p_rev.add_argument("--output", type=Path, default=None)
    p_rev.set_defaults(func=lambda a: _cmd_scan(a, force_review=True))

    # sbom
    p_sbom = sub.add_parser("sbom", help="Generate a CycloneDX 1.5 JSON SBOM with coverage reporting")
    _add_common(p_sbom)
    p_sbom.add_argument("--output", type=Path, default=None)
    p_sbom.add_argument("--coverage-out", type=Path, default=None, help="Write JSON coverage report to file")
    p_sbom.add_argument("--best-effort", action="store_true", help="Exit 0 even if some manifests are unsupported")
    p_sbom.add_argument("--allow-bun-adapter", action="store_true", help="Allow decoding legacy bun.lockb via local bun")
    p_sbom.set_defaults(func=_cmd_sbom)

    # verify
    p_ver = sub.add_parser("verify", help="Run project drift check and security scan together")
    _add_common(p_ver)
    p_ver.add_argument("--target", choices=("claude", "codex", "antigravity", "all"), default=None)
    p_ver.add_argument("--strict", action="store_true")
    p_ver.add_argument("--run-auditors", action="store_true")
    p_ver.set_defaults(func=_cmd_verify)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
