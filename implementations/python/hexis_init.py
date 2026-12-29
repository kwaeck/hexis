#!/usr/bin/env python3
"""Safe, atomic, idempotent Hexis project initializer, regenerator, and drift checker (Schema 3)."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hexis_extract as hx  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]

TARGETS = {
    "claude": Path(".claude/rules/hexis.md"),
    "codex": Path("AGENTS.md"),
    "antigravity": Path(".agents/rules/hexis.md"),
}

MANAGED_START = "<!-- HEXIS:START (managed by Hexis — edit .hexis.json or .hexis/ instead) -->"
MANAGED_END = "<!-- HEXIS:END -->"
MANAGED_RE = re.compile(
    r"<!-- HEXIS:START[^\n]*-->\n.*?\n<!-- HEXIS:END -->",
    re.DOTALL,
)
ANTIGRAVITY_FRONTMATTER = "---\ntrigger: always_on\n---\n\n"
CONTEXT_MANIFEST = ".managed-files.json"


def _wrapper_overhead(target_keys: list[str]) -> int:
    base = len(f"{MANAGED_START}\n\n{MANAGED_END}\n".encode("utf-8"))
    if "antigravity" in target_keys:
        base += len(ANTIGRAVITY_FRONTMATTER.encode("utf-8"))
    return base


def _library_groups(ref: dict[str, Any]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for lib_id in sorted(ref.get("library", {})):
        group, _ = lib_id.split("/", 1)
        groups.setdefault(group, []).append(lib_id)
    return groups


def _print_catalog(ref: dict[str, Any], registry: dict[str, Any]) -> None:
    manifest = registry["manifest"]
    bundles = registry["bundles"]

    print(f"Hexis {ref['version']} (Schema {ref['schema']}) — Presets\n")
    for preset in manifest.get("presets", []):
        print(f"  {preset['id']:26s} {preset['name']} ({', '.join(preset['bundles'])})")

    print("\nBundles by layer\n")
    for layer in sorted(manifest.get("layers", []), key=lambda l: int(l.get("order", 99))):
        lid = layer["id"]
        print(f"  [{layer['label']}] — {layer.get('description', '')}")
        for bid in registry["bundle_order"]:
            meta = bundles[bid]
            if meta.get("layer") != lid:
                continue
            extras = []
            if meta.get("requires"):
                extras.append("requires: " + ", ".join(meta["requires"]))
            if meta.get("conflicts_with"):
                extras.append("conflicts: " + ", ".join(meta["conflicts_with"]))
            suffix = f" ({'; '.join(extras)})" if extras else ""
            print(f"    - {bid:24s} {meta.get('summary', '')}{suffix}")
        print()

    extra_profiles = [p for p in sorted(ref["profiles"]) if p not in bundles]
    if extra_profiles:
        print("Standalone profiles:", ", ".join(extra_profiles))

    groups = _library_groups(ref)
    print("\nSoftware library groups (use '<group>/*' or '<group>/<slug>' in .hexis.json)\n")
    for group, ids in sorted(groups.items()):
        print(f"  {group:24s} {len(ids):2d} entries")


def _prompt_multi(title: str, items: list[tuple[str, str]], default_ids: list[str] | None = None) -> list[str]:
    print(f"\n{title}")
    for idx, (item_id, desc) in enumerate(items, start=1):
        mark = " *" if default_ids and item_id in default_ids else ""
        print(f"  {idx}) {item_id:24s} {desc}{mark}")
    hint = "comma-separated numbers or IDs, Enter for default/none"
    raw = input(f"Select ({hint}): ").strip()
    if not raw:
        return list(default_ids or [])
    chosen: list[str] = []
    by_id = {item_id for item_id, _ in items}
    for token in (t.strip() for t in raw.split(",") if t.strip()):
        if token.isdigit():
            pos = int(token)
            if 1 <= pos <= len(items):
                chosen.append(items[pos - 1][0])
            else:
                print(f"  ignoring out-of-range index {token}")
        elif token in by_id:
            chosen.append(token)
        else:
            print(f"  ignoring unknown selection {token!r}")
    return list(dict.fromkeys(chosen))


def _default_library_selectors(ref: dict[str, Any], resolved_profiles: list[str]) -> list[str]:
    groups = _library_groups(ref)
    selectors = [f"{p}/*" for p in resolved_profiles if p in groups]
    selectors.append("local/*")
    return selectors


def _interactive_choose(ref: dict[str, Any], registry: dict[str, Any]) -> tuple[list[str], list[str], str]:
    manifest = registry["manifest"]
    bundles = registry["bundles"]
    presets = manifest.get("presets", [])

    print(f"=== Hexis {ref['version']} Interactive Setup ===\n")
    print("Choose a starter preset or build a custom stack:")
    print("  0) Custom stack (pick foundations, languages, frameworks, add-ons)")
    for idx, preset in enumerate(presets, start=1):
        print(f"  {idx}) {preset['name']:30s} [{', '.join(preset['bundles'])}]")

    choice = input("\nSelection [0]: ").strip() or "0"
    selected: list[str] = ["general"]

    if choice.isdigit() and 1 <= int(choice) <= len(presets):
        preset = presets[int(choice) - 1]
        for bid in preset["bundles"]:
            if bid != "engineering-foundations" and bid not in selected:
                selected.append(bid)
    else:
        for layer in sorted(manifest.get("layers", []), key=lambda l: int(l.get("order", 99))):
            lid = layer["id"]
            layer_items = [
                (bid, bundles[bid].get("summary", ""))
                for bid in registry["bundle_order"]
                if bundles[bid].get("layer") == lid
            ]
            if lid == "framework":
                chosen_langs = {b for b in selected if b in bundles and bundles[b].get("layer") == "language"}
                if chosen_langs:
                    layer_items = [
                        (bid, desc)
                        for bid, desc in layer_items
                        if "any" in (bundles[bid].get("compatible_languages") or ["any"])
                        or bool(chosen_langs & set(bundles[bid].get("compatible_languages") or []))
                    ]
                else:
                    continue
            defaults = ["engineering-foundations"] if lid == "foundation" else []
            picked = _prompt_multi(f"{layer['label']} ({layer.get('description', '')})", layer_items, defaults)
            for bid in picked:
                if bid != "engineering-foundations" and bid not in selected:
                    selected.append(bid)

    if input("\nInclude 'local-first' offline rules? [y/N]: ").strip().lower() in ("y", "yes"):
        selected.append("local-first")

    resolved = hx._resolve_bundles(registry, selected)

    groups = _library_groups(ref)
    default_selectors = _default_library_selectors(ref, resolved)
    include_defaults = input(
        f"\nInclude recommended software library groups ({', '.join(default_selectors)})? [Y/n]: "
    ).strip().lower()
    library_selectors = list(default_selectors) if include_defaults in ("", "y", "yes") else ["local/*"]

    if "common" in groups:
        common_items = [(cid, ref["library"][cid].get("capability", "")) for cid in groups["common"]]
        picked_common = _prompt_multi("Optional cross-cutting services (common/)", common_items, [])
        for cid in picked_common:
            if cid not in library_selectors:
                library_selectors.append(cid)

    print("\nTarget agent file(s):")
    print("  1) claude       -> .claude/rules/hexis.md")
    print("  2) codex        -> AGENTS.md")
    print("  3) antigravity  -> .agents/rules/hexis.md")
    print("  4) all          -> generate all three")
    print("  5) none         -> only create .hexis.json and .hexis/")
    target_map = {"1": "claude", "2": "codex", "3": "antigravity", "4": "all", "5": "none"}
    t_choice = input("Target [4]: ").strip() or "4"
    target = target_map.get(t_choice, t_choice if t_choice in target_map.values() else "all")

    return selected, library_selectors, target


def _wrap_managed(body: str) -> str:
    return f"{MANAGED_START}\n{body.rstrip()}\n{MANAGED_END}"


def _preflight_paths(
    project_dir: Path,
    dirs_to_create: list[Path],
    files_to_write: list[Path],
) -> None:
    """Detect any incompatible filesystem objects before touching disk."""
    if project_dir.exists() and not project_dir.is_dir():
        raise hx.HexisError(f"Project path exists and is not a directory: {project_dir}")

    check_dirs: set[Path] = set(dirs_to_create)
    for f in files_to_write:
        check_dirs.add(f.parent)
        if f.exists() and f.is_dir():
            raise hx.HexisError(f"Target file path is an existing directory: {f}")

    # Check every path component from project_dir down to each required directory
    resolved_root = project_dir.resolve() if project_dir.exists() else project_dir
    for d in sorted(check_dirs):
        cur = project_dir
        try:
            rel = d.relative_to(project_dir)
        except ValueError:
            rel = d.resolve().relative_to(resolved_root)
        for part in rel.parts:
            cur = cur / part
            if cur.exists() and not cur.is_dir():
                raise hx.HexisError(
                    f"Cannot create directory {d}: conflicting non-directory exists at {cur}"
                )


def _plan_target_content(
    dest: Path,
    key: str,
    markdown: str,
    force: bool,
) -> tuple[str, str]:
    managed = _wrap_managed(markdown)
    if not dest.exists() or force:
        action = "overwrite" if dest.exists() else "create"
        if key == "antigravity":
            return action, f"{ANTIGRAVITY_FRONTMATTER}{managed}\n"
        return action, f"{managed}\n"

    existing = dest.read_text(encoding="utf-8")
    if MANAGED_RE.search(existing):
        updated = MANAGED_RE.sub(lambda _: managed, existing, count=1)
        action = "unchanged" if updated == existing else "update-managed"
        return action, updated

    sep = "\n\n" if existing.strip() else ""
    base = existing.rstrip("\n")
    return "append-managed", f"{base}{sep}{managed}\n"


def _validate_with_candidate_config(
    reference_path: Path,
    project_dir: Path,
    candidate_config: dict[str, Any] | None,
    mode: str,
    max_bytes: int | None,
    wrapper_overhead: int,
) -> tuple[dict[str, Any], str, dict[str, str]]:
    if candidate_config is not None:
        with tempfile.TemporaryDirectory() as td:
            staging = Path(td)
            (staging / ".hexis.json").write_text(
                json.dumps(candidate_config, indent=2) + "\n", encoding="utf-8"
            )
            existing_ext = project_dir / ".hexis"
            if existing_ext.is_dir():
                for sub in ("library", "development-guidance.d", "artifacts.d"):
                    src_sub = existing_ext / sub
                    if src_sub.is_dir():
                        for f in src_sub.rglob("*"):
                            if f.is_file() and not f.is_symlink():
                                rel = f.relative_to(existing_ext)
                                dst = staging / ".hexis" / rel
                                dst.parent.mkdir(parents=True, exist_ok=True)
                                dst.write_bytes(f.read_bytes())
            doc = hx.extract(reference_path, staging, user_config_path=None)
    else:
        doc = hx.extract(reference_path, project_dir, user_config_path=None)

    if mode == "compact":
        total_budget = max_bytes if max_bytes is not None else hx.DEFAULT_COMPACT_BUDGET
        body_budget = total_budget - wrapper_overhead
        if body_budget <= 0:
            raise hx.HexisError(
                f"Budget {total_budget} bytes is smaller than managed wrapper overhead ({wrapper_overhead} bytes)"
            )
        markdown = hx.render_compact_markdown(doc, max_bytes=body_budget)
        ctx_files = hx.build_context_files(doc)
    else:
        markdown = hx.render_markdown(doc)
        total_size = len(markdown.encode("utf-8")) + wrapper_overhead
        if max_bytes is not None and total_size > max_bytes:
            raise hx.HexisError(
                f"Full output with wrapper ({total_size} UTF-8 bytes) exceeds --max-bytes ({max_bytes})"
            )
        ctx_files = {}
    return doc, markdown, ctx_files


def _atomic_write(dest: Path, content: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hexis-tmp-", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tmp_path, dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _read_managed_context_manifest(ctx_dir: Path) -> set[str]:
    mf = ctx_dir / CONTEXT_MANIFEST
    if not mf.is_file():
        return set()
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        return set(data) if isinstance(data, list) else set()
    except (OSError, json.JSONDecodeError):
        return set()


def _prune_empty_dirs(root: Path) -> None:
    if not root.is_dir():
        return
    for p in sorted(root.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        if p.is_dir():
            try:
                p.rmdir()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safe, atomic, idempotent Hexis project initializer, regenerator, and drift checker."
    )
    parser.add_argument(
        "--reference",
        type=Path,
        default=REPO_ROOT / "hexis.json",
        help="Path to hexis.json reference file",
    )
    parser.add_argument("--project", type=Path, default=Path("."), help="Target project directory")
    parser.add_argument("--list", action="store_true", help="List available presets, bundles, and library groups")
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="Recompile agent instructions and .hexis/context/ from existing .hexis.json without resetting it",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify managed agent files and .hexis/context/ match current config (exit 1 on drift; implies --regenerate)",
    )
    parser.add_argument("--preset", type=str, default=None, help="Preset ID from manifest.yml")
    parser.add_argument("--profiles", type=str, default=None, help="Comma-separated profile/bundle IDs")
    parser.add_argument(
        "--library",
        type=str,
        default=None,
        help="Comma-separated library selectors (e.g. 'rust/*,!rust/embedded-relational-persistence,common/postgres,local/*')",
    )
    parser.add_argument(
        "--no-default-library",
        action="store_true",
        help="Do not auto-populate library selectors for selected bundles (pure best practices)",
    )
    parser.add_argument(
        "--mode",
        choices=("compact", "full"),
        default="compact",
        help="Extraction mode for generated agent files (default: compact)",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=None,
        help=f"Maximum UTF-8 byte budget including wrappers (default: {hx.DEFAULT_COMPACT_BUDGET} in compact mode)",
    )
    parser.add_argument(
        "--target",
        choices=("claude", "codex", "antigravity", "all", "none"),
        default=None,
        help="Agent instruction file(s) to generate",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting existing .hexis.json and replacing existing agent files wholesale",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration and print planned changes without modifying any files",
    )
    args = parser.parse_args(argv)
    if args.check:
        args.regenerate = True

    try:
        ref = hx.load_reference(args.reference)
        registry = hx.load_registry(ref)
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.list:
        _print_catalog(ref, registry)
        return 0

    project_dir = args.project
    config_path = project_dir / ".hexis.json"

    try:
        if args.regenerate:
            if not config_path.exists():
                raise hx.HexisError(f"Cannot --regenerate: {config_path} does not exist")
            candidate_config: dict[str, Any] | None = None
            target = args.target or "all"
        else:
            if config_path.exists() and not args.force:
                raise hx.HexisError(
                    f"{config_path} already exists. Use --regenerate to recompile from it, "
                    f"or --force to overwrite it."
                )
            if args.preset or args.profiles:
                profiles: list[str] = []
                if args.preset:
                    presets = {p["id"]: p for p in registry["manifest"].get("presets", [])}
                    if args.preset not in presets:
                        raise hx.HexisError(f"Unknown preset {args.preset!r}. Use --list to see presets.")
                    profiles = ["general"] + [
                        b for b in presets[args.preset]["bundles"] if b != "engineering-foundations"
                    ]
                if args.profiles:
                    for p in (x.strip() for x in args.profiles.split(",") if x.strip()):
                        if p not in profiles:
                            profiles.append(p)
                resolved = hx._resolve_bundles(registry, profiles)
                if args.library is not None:
                    library = [x.strip() for x in args.library.split(",") if x.strip()]
                elif args.no_default_library:
                    library = []
                else:
                    library = _default_library_selectors(ref, resolved)
                target = args.target or "all"
            else:
                profiles, library, target = _interactive_choose(ref, registry)

            candidate_config = {"version": ref["version"], "profiles": profiles}
            if library:
                candidate_config["library"] = library

        target_keys = [] if target == "none" else (list(TARGETS.keys()) if target == "all" else [target])
        overhead = _wrapper_overhead(target_keys) if target_keys else 0

        # 1. Validate config, extraction, and budget completely in memory
        doc, markdown, ctx_files = _validate_with_candidate_config(
            args.reference,
            project_dir,
            candidate_config,
            args.mode,
            args.max_bytes,
            overhead,
        )

        # 2. Preflight ALL directories and target files before writing a single byte
        ext_root = project_dir / ".hexis"
        ctx_dir = ext_root / "context"
        dirs_to_create = [
            ext_root / "library/local",
            ext_root / "development-guidance.d",
            ext_root / "artifacts.d",
        ]
        files_to_write: list[Path] = []
        if candidate_config is not None:
            files_to_write.append(config_path)
        for rel in ctx_files:
            files_to_write.append(ctx_dir / rel)
        if ctx_files:
            files_to_write.append(ctx_dir / CONTEXT_MANIFEST)
        for key in target_keys:
            files_to_write.append(project_dir / TARGETS[key])

        _preflight_paths(project_dir, dirs_to_create, files_to_write)

        # 3. Plan target file contents
        planned_targets: list[tuple[Path, str, str]] = []
        for key in target_keys:
            dest = project_dir / TARGETS[key]
            action, content = _plan_target_content(dest, key, markdown, force=args.force)
            planned_targets.append((dest, action, content))
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # Drift-check mode (--check)
    if args.check:
        drifted: list[str] = []
        for dest, action, _ in planned_targets:
            if action != "unchanged":
                drifted.append(f"{dest} ({action})")
        for rel, content in sorted(ctx_files.items()):
            cpath = ctx_dir / rel
            if not cpath.is_file() or cpath.read_text(encoding="utf-8") != content:
                drifted.append(f"{cpath} (outdated)")
        prev_managed = _read_managed_context_manifest(ctx_dir)
        for obsolete in sorted(prev_managed - set(ctx_files.keys())):
            if (ctx_dir / obsolete).exists():
                drifted.append(f"{ctx_dir / obsolete} (obsolete)")
        if drifted:
            print("Hexis drift detected:", file=sys.stderr)
            for item in drifted:
                print(f"  - {item}", file=sys.stderr)
            return 1
        print(f"Hexis {ref['version']} is up to date ({len(planned_targets)} targets checked).")
        return 0

    prev_managed = _read_managed_context_manifest(ctx_dir)
    obsolete_ctx = sorted(prev_managed - set(ctx_files.keys()))

    if args.dry_run:
        print(f"[dry-run] Hexis {ref['version']} ({args.mode} mode, {len(markdown.encode('utf-8'))} body bytes)")
        if candidate_config is not None:
            cfg_action = "overwrite" if config_path.exists() else "create"
            print(f"  [{cfg_action}] {config_path}")
        else:
            print(f"  [keep]      {config_path}")
        if ctx_files:
            print(f"  [write]     {ctx_dir} ({len(ctx_files)} supplementary files)")
        for obs in obsolete_ctx:
            print(f"  [remove]    {ctx_dir / obs}")
        for dest, action, _ in planned_targets:
            print(f"  [{action:14s}] {dest}")
        return 0

    # 4. Perform atomic writes with rollback if any unexpected OS error occurs
    backups: list[tuple[Path, bytes | None]] = []
    created_dirs: list[Path] = []
    try:
        for d in [project_dir, *dirs_to_create]:
            if not d.exists():
                d.mkdir(parents=True, exist_ok=True)
                created_dirs.append(d)

        if candidate_config is not None:
            backups.append((config_path, config_path.read_bytes() if config_path.exists() else None))
            _atomic_write(config_path, json.dumps(candidate_config, indent=2) + "\n")

        for rel, content in sorted(ctx_files.items()):
            dest = ctx_dir / rel
            backups.append((dest, dest.read_bytes() if dest.exists() else None))
            _atomic_write(dest, content)

        # Remove obsolete Hexis-managed context files (never touch unrelated user files)
        for obs in obsolete_ctx:
            obs_path = ctx_dir / obs
            if obs_path.is_file():
                backups.append((obs_path, obs_path.read_bytes()))
                obs_path.unlink()
        if ctx_files or prev_managed:
            mf_path = ctx_dir / CONTEXT_MANIFEST
            backups.append((mf_path, mf_path.read_bytes() if mf_path.exists() else None))
            _atomic_write(mf_path, json.dumps(sorted(ctx_files.keys()), indent=2) + "\n")
            _prune_empty_dirs(ctx_dir)

        for dest, action, content in planned_targets:
            if action != "unchanged":
                backups.append((dest, dest.read_bytes() if dest.exists() else None))
                _atomic_write(dest, content)
    except OSError as exc:
        # Roll back all modified/created files in reverse order
        for path, old_bytes in reversed(backups):
            try:
                if old_bytes is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(old_bytes)
            except OSError:
                pass
        for d in reversed(created_dirs):
            _prune_empty_dirs(d)
            try:
                d.rmdir()
            except OSError:
                pass
        print(f"error: write failed and changes were rolled back: {exc}", file=sys.stderr)
        return 1

    verb = "Regenerated" if args.regenerate else "Initialized"
    print(f"{verb} Hexis {ref['version']} in {project_dir} ({args.mode} mode, {len(markdown.encode('utf-8'))} bytes)")
    print(f"  Config:   {config_path}")
    print(f"  Profiles: {', '.join(doc['profiles'])}")
    print(f"  Library:  {len(doc['library'])} entries selected")
    if ctx_files:
        print(f"  Context:  {ctx_dir} ({len(ctx_files)} on-demand files)")
    if obsolete_ctx:
        print(f"  Removed:  {len(obsolete_ctx)} obsolete context file(s)")
    for dest, action, _ in planned_targets:
        print(f"  Output:   {dest} ({action})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
