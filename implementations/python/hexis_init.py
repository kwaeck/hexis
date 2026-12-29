#!/usr/bin/env python3
"""Safe, idempotent Hexis project initializer and regenerator (Schema 3)."""
from __future__ import annotations

import argparse
import json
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


def _plan_target_content(
    dest: Path,
    key: str,
    markdown: str,
    force: bool,
) -> tuple[str, str]:
    """Return (action, final_content) without mutating disk.

    Preserves handwritten content outside the managed block unless --force is set.
    """
    managed = _wrap_managed(markdown)
    if not dest.exists() or force:
        action = "overwrite" if dest.exists() else "create"
        if key == "antigravity":
            return action, f"---\ntrigger: always_on\n---\n\n{managed}\n"
        return action, f"{managed}\n"

    existing = dest.read_text(encoding="utf-8")
    if MANAGED_RE.search(existing):
        updated = MANAGED_RE.sub(lambda _: managed, existing, count=1)
        action = "unchanged" if updated == existing else "update-managed"
        return action, updated

    # Existing handwritten file without Hexis markers: preserve handwritten text and append managed block
    sep = "\n\n" if existing.strip() else ""
    base = existing.rstrip("\n")
    return "append-managed", f"{base}{sep}{managed}\n"


def _validate_with_candidate_config(
    reference_path: Path,
    project_dir: Path,
    candidate_config: dict[str, Any] | None,
    mode: str,
    max_bytes: int | None,
) -> tuple[dict[str, Any], str, dict[str, str]]:
    """Validate config, extract doc, and render output completely in memory before any writes."""
    if candidate_config is not None:
        with tempfile.TemporaryDirectory() as td:
            staging = Path(td)
            (staging / ".hexis.json").write_text(
                json.dumps(candidate_config, indent=2) + "\n", encoding="utf-8"
            )
            # Symlink-free read of existing .hexis/ overlays if present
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
        budget = max_bytes if max_bytes is not None else hx.DEFAULT_COMPACT_BUDGET
        markdown = hx.render_compact_markdown(doc, max_bytes=budget)
        ctx_files = hx.build_context_files(doc)
    else:
        markdown = hx.render_markdown(doc)
        if max_bytes is not None and len(markdown.encode("utf-8")) > max_bytes:
            raise hx.HexisError(
                f"Full output ({len(markdown.encode('utf-8'))} UTF-8 bytes) exceeds --max-bytes ({max_bytes})"
            )
        ctx_files = {}
    return doc, markdown, ctx_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safe, idempotent Hexis project initializer and instruction regenerator."
    )
    parser.add_argument(
        "--reference",
        type=Path,
        default=REPO_ROOT / "hexis.json",
        help="Path to hexis.json reference file",
    )
    parser.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Target project directory",
    )
    parser.add_argument("--list", action="store_true", help="List available presets, bundles, and library groups")
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="Recompile agent instructions and .hexis/context/ from existing .hexis.json without resetting it",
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
        help=f"Maximum UTF-8 byte budget (default: {hx.DEFAULT_COMPACT_BUDGET} in compact mode)",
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

        # Validate everything in memory BEFORE touching any file on disk
        doc, markdown, ctx_files = _validate_with_candidate_config(
            args.reference,
            project_dir,
            candidate_config,
            args.mode,
            args.max_bytes,
        )
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # Plan all target writes
    target_keys = [] if target == "none" else (list(TARGETS.keys()) if target == "all" else [target])
    planned_targets: list[tuple[Path, str, str]] = []
    for key in target_keys:
        dest = project_dir / TARGETS[key]
        action, content = _plan_target_content(dest, key, markdown, force=args.force)
        planned_targets.append((dest, action, content))

    if args.dry_run:
        print(f"[dry-run] Hexis {ref['version']} ({args.mode} mode, {len(markdown.encode('utf-8'))} UTF-8 bytes)")
        if candidate_config is not None:
            cfg_action = "overwrite" if config_path.exists() else "create"
            print(f"  [{cfg_action}] {config_path}")
        else:
            print(f"  [keep]      {config_path}")
        if ctx_files:
            print(f"  [write]     {project_dir / '.hexis/context'} ({len(ctx_files)} supplementary files)")
        for dest, action, _ in planned_targets:
            print(f"  [{action:14s}] {dest}")
        return 0

    # Perform writes only after full validation succeeded
    project_dir.mkdir(parents=True, exist_ok=True)
    ext_root = project_dir / ".hexis"
    for sub in ("library/local", "development-guidance.d", "artifacts.d"):
        (ext_root / sub).mkdir(parents=True, exist_ok=True)

    if candidate_config is not None:
        config_path.write_text(json.dumps(candidate_config, indent=2) + "\n", encoding="utf-8")

    if ctx_files:
        ctx_dir = ext_root / "context"
        hx.write_context_files(ctx_dir, ctx_files)

    for dest, action, content in planned_targets:
        if action != "unchanged":
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

    verb = "Regenerated" if args.regenerate else "Initialized"
    print(f"{verb} Hexis {ref['version']} in {project_dir} ({args.mode} mode, {len(markdown.encode('utf-8'))} bytes)")
    print(f"  Config:   {config_path}")
    print(f"  Profiles: {', '.join(doc['profiles'])}")
    print(f"  Library:  {len(doc['library'])} entries selected")
    if ctx_files:
        print(f"  Context:  {ext_root / 'context'} ({len(ctx_files)} on-demand files)")
    for dest, action, _ in planned_targets:
        print(f"  Output:   {dest} ({action})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
