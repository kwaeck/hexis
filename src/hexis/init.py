"""Safe, atomic, idempotent Hexis project initializer, regenerator, and drift checker."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from hexis import core as hx
from hexis.detect import detect_stack

TARGETS = {
    "claude": Path(".claude/rules/hexis.md"),
    "codex": Path("AGENTS.md"),
    "antigravity": Path(".agents/rules/hexis.md"),
}

MANAGED_START = "<!-- HEXIS:START (managed by Hexis — edit .hexis.json or .hexis/ instead) -->"
MANAGED_END = "<!-- HEXIS:END -->"
MANAGED_START_RE = re.compile(r"<!-- HEXIS:START[^\n]*-->")
MANAGED_END_RE = re.compile(r"<!-- HEXIS:END -->")
MANAGED_RE = re.compile(
    r"<!-- HEXIS:START[^\n]*-->\n.*?\n<!-- HEXIS:END -->",
    re.DOTALL,
)
ANTIGRAVITY_FRONTMATTER = "---\ntrigger: always_on\n---\n\n"
CONTEXT_MANIFEST = ".managed-files.json"


def _sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _context_rel_prefix_for_target(key: str) -> str:
    depth = len(TARGETS[key].parts) - 1
    up = "../" * depth
    return f"{up}.hexis/context"


def _wrapper_overhead(key: str) -> int:
    base = len(f"{MANAGED_START}\n\n{MANAGED_END}\n".encode("utf-8"))
    if key == "antigravity":
        base += len(ANTIGRAVITY_FRONTMATTER.encode("utf-8"))
    return base


def _library_groups(ref: dict[str, Any]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for lib_id in sorted(ref.get("library", {})):
        group, _ = lib_id.split("/", 1)
        groups.setdefault(group, []).append(lib_id)
    return groups


def _default_library_selectors(ref: dict[str, Any], resolved_profiles: list[str]) -> list[str]:
    groups = _library_groups(ref)
    selectors = [f"{p}/*" for p in resolved_profiles if p in groups]
    selectors.append("local/*")
    return selectors


def print_catalog(ref: dict[str, Any], registry: dict[str, Any]) -> None:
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


def _validate_rel_context_path(rel: str) -> None:
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        raise hx.HexisError(f"Unsafe context manifest path: {rel!r}")
    parts = Path(rel).parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise hx.HexisError(f"Escaping context manifest path: {rel!r}")


def _assert_safe_inside(root: Path, path: Path) -> None:
    """Reject path traversal or symlink components inside project_dir."""
    root_res = root.resolve()
    try:
        rel = path.relative_to(root)
    except ValueError as exc:
        raise hx.HexisError(f"Path escapes project root: {path}") from exc
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise hx.HexisError(f"Refusing to follow symlink in managed path: {cur}")
    if path.exists():
        try:
            path.resolve().relative_to(root_res)
        except ValueError as exc:
            raise hx.HexisError(f"Resolved path escapes project root: {path}") from exc


def _read_context_manifest(ctx_dir: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Read and validate .hexis/context/.managed-files.json as untrusted input.

    Returns (manifest_dict, error_reason).
    """
    mf = ctx_dir / CONTEXT_MANIFEST
    if not mf.exists():
        return None, "missing"
    if mf.is_symlink() or not mf.is_file():
        return None, "invalid manifest file type (symlink or directory)"
    try:
        raw = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"corrupt JSON ({exc})"

    # Support upgrading legacy v1 list format cleanly
    if isinstance(raw, list):
        for rel in raw:
            try:
                _validate_rel_context_path(rel)
            except hx.HexisError as exc:
                return None, str(exc)
        return {"manifest_version": 1, "targets": {}, "files": {r: "" for r in raw}}, None

    if not isinstance(raw, dict) or raw.get("manifest_version") != 2:
        return None, "unsupported or malformed manifest shape"
    targets = raw.get("targets")
    files = raw.get("files")
    if not isinstance(targets, dict) or not isinstance(files, dict):
        return None, "malformed 'targets' or 'files' mapping"

    for tname, tdata in targets.items():
        if tname not in TARGETS or not isinstance(tdata, dict):
            return None, f"invalid target entry {tname!r}"
        cfiles = tdata.get("context_files")
        if not isinstance(cfiles, list):
            return None, f"invalid context_files for target {tname!r}"
        for rel in cfiles:
            try:
                _validate_rel_context_path(rel)
            except hx.HexisError as exc:
                return None, str(exc)

    for rel, digest in files.items():
        try:
            _validate_rel_context_path(rel)
        except hx.HexisError as exc:
            return None, str(exc)
        if not isinstance(digest, str):
            return None, f"invalid digest for {rel!r}"

    return raw, None


def _preflight_paths(
    project_dir: Path,
    dirs_to_create: list[Path],
    files_to_write: list[Path],
) -> None:
    if project_dir.exists() and (project_dir.is_symlink() or not project_dir.is_dir()):
        raise hx.HexisError(f"Project path exists and is not a regular directory: {project_dir}")

    check_dirs: set[Path] = set(dirs_to_create)
    for f in files_to_write:
        _assert_safe_inside(project_dir, f)
        check_dirs.add(f.parent)
        if f.exists() and (f.is_dir() or f.is_symlink()):
            raise hx.HexisError(f"Target file path is an existing directory or symlink: {f}")

    for d in sorted(check_dirs):
        _assert_safe_inside(project_dir, d)
        cur = project_dir
        rel = d.relative_to(project_dir)
        for part in rel.parts:
            cur = cur / part
            if cur.is_symlink():
                raise hx.HexisError(f"Refusing to traverse symlink directory: {cur}")
            if cur.exists() and not cur.is_dir():
                raise hx.HexisError(
                    f"Cannot create directory {d}: conflicting non-directory exists at {cur}"
                )


def _wrap_managed(body: str) -> str:
    return f"{MANAGED_START}\n{body.rstrip()}\n{MANAGED_END}"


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
    starts = MANAGED_START_RE.findall(existing)
    ends = MANAGED_END_RE.findall(existing)
    if len(starts) > 1 or len(ends) > 1 or len(starts) != len(ends):
        raise hx.HexisError(
            f"{dest} contains duplicate or mismatched HEXIS:START/HEXIS:END markers "
            f"(found {len(starts)} start, {len(ends)} end). Fix markers manually or pass --force."
        )

    if len(starts) == 1:
        updated = MANAGED_RE.sub(lambda _: managed, existing, count=1)
        action = "unchanged" if updated == existing else "update-managed"
        return action, updated

    sep = "\n\n" if existing.strip() else ""
    base = existing.rstrip("\n")
    return "append-managed", f"{base}{sep}{managed}\n"


def _atomic_write(dest: Path, content: str, preserve_mode: int | None = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hexis-tmp-", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        if preserve_mode is not None:
            os.chmod(tmp_path, stat.S_IMODE(preserve_mode))
        os.replace(tmp_path, dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _prune_empty_dirs(root: Path) -> None:
    if not root.is_dir():
        return
    for p in sorted(root.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        if p.is_dir() and not p.is_symlink():
            try:
                p.rmdir()
            except OSError:
                pass


def _extract_candidate(
    reference_path: Path,
    project_dir: Path,
    candidate_config: dict[str, Any] | None,
    user_config_path: Path | None = None,
) -> dict[str, Any]:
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
            return hx.extract(reference_path, staging, user_config_path=user_config_path)
    return hx.extract(reference_path, project_dir, user_config_path=user_config_path)


def run_init(
    *,
    reference_path: Path,
    project_dir: Path,
    user_config_path: Path | None = None,
    regenerate: bool = False,
    check_only: bool = False,
    preset: str | None = None,
    profiles_csv: str | None = None,
    library_csv: str | None = None,
    no_default_library: bool = False,
    auto_detect: bool = False,
    mode: str | None = "compact",
    max_bytes: int | None = None,
    target: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    json_output: bool = False,
) -> int:
    if check_only:
        regenerate = True

    try:
        ref = hx.load_reference(reference_path)
        registry = hx.load_registry(ref)
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    config_path = project_dir / ".hexis.json"
    ext_root = project_dir / ".hexis"
    ctx_dir = ext_root / "context"
    prev_manifest, mf_err = _read_context_manifest(ctx_dir)
    detection: dict[str, Any] | None = None

    try:
        if regenerate:
            if not config_path.exists():
                raise hx.HexisError(f"Cannot regenerate/check: {config_path} does not exist")
            candidate_config: dict[str, Any] | None = None
            if target is not None:
                resolved_target = target
            elif prev_manifest and prev_manifest.get("manifest_version") == 2 and prev_manifest.get("targets"):
                resolved_target = "__saved__"
            elif check_only:
                raise hx.HexisError(
                    f"Cannot infer managed targets: {ctx_dir / CONTEXT_MANIFEST} is {mf_err or 'missing targets'}. "
                    "Pass --target explicitly or run 'hexis regenerate'."
                )
            else:
                resolved_target = "all"
        else:
            if config_path.exists() and not force:
                raise hx.HexisError(
                    f"{config_path} already exists. Use 'hexis regenerate' to recompile from it, "
                    f"or --force to overwrite it."
                )
            if preset or profiles_csv:
                profiles: list[str] = []
                if preset:
                    presets = {p["id"]: p for p in registry["manifest"].get("presets", [])}
                    if preset not in presets:
                        raise hx.HexisError(f"Unknown preset {preset!r}. Use --list to see presets.")
                    profiles = ["general"] + [
                        b for b in presets[preset]["bundles"] if b != "engineering-foundations"
                    ]
                if profiles_csv:
                    for p in (x.strip() for x in profiles_csv.split(",") if x.strip()):
                        if p not in profiles:
                            profiles.append(p)
                resolved = hx._resolve_bundles(registry, profiles)
                if library_csv is not None:
                    library = [x.strip() for x in library_csv.split(",") if x.strip()]
                elif no_default_library:
                    library = []
                else:
                    library = _default_library_selectors(ref, resolved)
                resolved_target = target or "all"
            elif auto_detect or not sys.stdin.isatty():
                detection = detect_stack(project_dir, registry)
                if detection["ambiguous"]:
                    if json_output:
                        print(json.dumps(detection, indent=2))
                    else:
                        print("error: ambiguous stack detected:", file=sys.stderr)
                        for amb in detection["ambiguities"]:
                            print(f"  - {amb['reason']} {amb['action']}", file=sys.stderr)
                    return 2
                profiles = list(detection["recommended_profiles"])
                resolved = hx._resolve_bundles(registry, profiles)
                if library_csv is not None:
                    library = [x.strip() for x in library_csv.split(",") if x.strip()]
                elif no_default_library:
                    library = []
                else:
                    library = _default_library_selectors(ref, resolved)
                resolved_target = target or "all"
            else:
                # Interactive: run detection first to inform the user
                detection = detect_stack(project_dir, registry)
                if detection["recommended_preset"]:
                    print(f"Detected stack: {detection['recommended_preset']} ({', '.join(detection['recommended_profiles'])})")
                    for b, ev in detection["evidence"].items():
                        print(f"  - {b}: {'; '.join(ev)}")
                    ans = input(f"\nAccept detected stack [{detection['recommended_preset']}]? [Y/n]: ").strip().lower()
                    if ans in ("", "y", "yes"):
                        profiles = list(detection["recommended_profiles"])
                    else:
                        raise hx.HexisError("Pass --preset or --profiles to select a different stack.")
                else:
                    profiles = list(detection["recommended_profiles"])
                resolved = hx._resolve_bundles(registry, profiles)
                library = _default_library_selectors(ref, resolved) if not no_default_library else []
                resolved_target = target or "all"

            candidate_config = {"version": ref["version"], "profiles": profiles}
            if library:
                candidate_config["library"] = library

        if resolved_target == "__saved__":
            target_keys = sorted(prev_manifest["targets"].keys())  # type: ignore[index]
        elif resolved_target == "none":
            target_keys = []
        elif resolved_target == "all":
            target_keys = list(TARGETS.keys())
        else:
            target_keys = [resolved_target]

        doc = _extract_candidate(reference_path, project_dir, candidate_config, user_config_path)

        all_current_ctx = hx.build_context_files(doc)
        bundle_artifact_ctx = {
            rel: content
            for rel, content in all_current_ctx.items()
            if rel.startswith("bundles/") and "/artifacts/" in rel
        }

        per_target_md: dict[str, str] = {}
        per_target_mode: dict[str, str] = {}
        per_target_ctx_keys: dict[str, list[str]] = {}
        planned_targets: list[tuple[str, Path, str, str]] = []

        for key in target_keys:
            if mode is not None:
                t_mode = mode
            elif prev_manifest and key in (prev_manifest.get("targets") or {}):
                t_mode = str(prev_manifest["targets"][key].get("mode") or "compact")
            else:
                t_mode = "compact"
            per_target_mode[key] = t_mode

            prefix = _context_rel_prefix_for_target(key)
            overhead = _wrapper_overhead(key)
            if t_mode == "compact":
                total_budget = max_bytes if max_bytes is not None else hx.DEFAULT_COMPACT_BUDGET
                body_budget = total_budget - overhead
                if body_budget <= 0:
                    raise hx.HexisError(
                        f"Budget {total_budget} bytes is smaller than wrapper overhead ({overhead} bytes)"
                    )
                md = hx.render_compact_markdown(doc, max_bytes=body_budget, context_rel_prefix=prefix)
                per_target_ctx_keys[key] = sorted(all_current_ctx.keys())
            else:
                md = hx.render_markdown(doc, context_rel_prefix=prefix)
                total_size = len(md.encode("utf-8")) + overhead
                if max_bytes is not None and total_size > max_bytes:
                    raise hx.HexisError(
                        f"Full output with wrapper ({total_size} UTF-8 bytes) exceeds --max-bytes ({max_bytes})"
                    )
                per_target_ctx_keys[key] = sorted(bundle_artifact_ctx.keys())
            per_target_md[key] = md
            dest = project_dir / TARGETS[key]
            action, content = _plan_target_content(dest, key, md, force=force)
            planned_targets.append((key, dest, action, content))

        # Per-target shared context ownership planning
        new_targets_map: dict[str, dict[str, Any]] = {}
        untouched_targets: list[str] = []
        if prev_manifest and isinstance(prev_manifest.get("targets"), dict):
            for tname, tdata in prev_manifest["targets"].items():
                if (project_dir / TARGETS[tname]).exists():
                    new_targets_map[tname] = dict(tdata)
                    if tname not in target_keys:
                        untouched_targets.append(tname)

        # Guard against single-target regeneration breaking untouched targets after a profile/library change!
        if regenerate and not check_only and untouched_targets:
            broken_for_untouched: list[str] = []
            for tname in untouched_targets:
                for rel in (new_targets_map[tname].get("context_files") or []):
                    if rel not in all_current_ctx:
                        broken_for_untouched.append(f"{tname}:{rel}")
            if broken_for_untouched:
                raise hx.HexisError(
                    f"Cannot regenerate only {', '.join(target_keys)}: untouched managed target(s) "
                    f"({', '.join(sorted(untouched_targets))}) still depend on {len(broken_for_untouched)} "
                    f"context file(s) removed by the updated configuration. "
                    f"Run 'hexis regenerate --target all' to update all managed targets consistently."
                )

        for key in target_keys:
            new_targets_map[key] = {
                "mode": per_target_mode[key],
                "context_files": per_target_ctx_keys[key],
            }

        needed_context_paths: set[str] = set()
        for tdata in new_targets_map.values():
            needed_context_paths.update(tdata.get("context_files") or [])

        files_to_retain: dict[str, str] = {
            rel: all_current_ctx[rel]
            for rel in sorted(needed_context_paths)
            if rel in all_current_ctx
        }

        prev_owned_files = set((prev_manifest or {}).get("files", {}).keys())
        obsolete_candidates = sorted(prev_owned_files - set(files_to_retain.keys()))

        # Separate truly obsolete unmodified files from locally modified files (which we preserve!)
        obsolete_to_remove: list[str] = []
        obsolete_modified_preserved: list[str] = []
        for rel in obsolete_candidates:
            p = ctx_dir / rel
            if not p.exists():
                continue
            _assert_safe_inside(project_dir, p)
            expected_hash = (prev_manifest or {}).get("files", {}).get(rel, "")
            if expected_hash and _sha256_bytes(p.read_bytes()) != expected_hash:
                obsolete_modified_preserved.append(rel)
            else:
                obsolete_to_remove.append(rel)

        # Preflight ALL writes (never mutate before full validation!)
        if not check_only:
            dirs_to_create = [
                ext_root / "library/local",
                ext_root / "development-guidance.d",
                ext_root / "artifacts.d",
            ]
            files_to_write: list[Path] = []
            if candidate_config is not None:
                files_to_write.append(config_path)
            for rel in files_to_retain:
                files_to_write.append(ctx_dir / rel)
            if files_to_retain or prev_manifest is not None:
                files_to_write.append(ctx_dir / CONTEXT_MANIFEST)
            for _, dest, _, _ in planned_targets:
                files_to_write.append(dest)
            _preflight_paths(project_dir, dirs_to_create, files_to_write)
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # --- CHECK MODE (strictly read-only!) ---
    if check_only:
        drifted: list[str] = []
        for key, dest, action, _ in planned_targets:
            if action != "unchanged":
                drifted.append(f"{dest} ({action})")
        if needed_context_paths:
            if mf_err is not None:
                drifted.append(
                    f"{ctx_dir / CONTEXT_MANIFEST} ({mf_err}; run 'hexis regenerate' to rebuild context manifest)"
                )
            elif prev_manifest and prev_manifest.get("manifest_version") != 2:
                drifted.append(f"{ctx_dir / CONTEXT_MANIFEST} (legacy v1 manifest; run 'hexis regenerate')")
        for rel, content in sorted(files_to_retain.items()):
            cpath = ctx_dir / rel
            if not cpath.is_file() or cpath.read_text(encoding="utf-8") != content:
                drifted.append(f"{cpath} (missing or outdated)")
        for obs in obsolete_to_remove:
            if (ctx_dir / obs).exists():
                drifted.append(f"{ctx_dir / obs} (obsolete)")
        if drifted:
            if json_output:
                print(json.dumps({"status": "drift", "drifted": drifted}, indent=2))
            else:
                print("Hexis drift detected:", file=sys.stderr)
                for item in drifted:
                    print(f"  - {item}", file=sys.stderr)
            return 1
        if json_output:
            print(json.dumps({"status": "ok", "version": ref["version"], "targets": target_keys}, indent=2))
        else:
            print(f"Hexis {ref['version']} is up to date ({len(planned_targets)} targets checked).")
        return 0

    # --- DRY-RUN MODE (strictly read-only!) ---
    if dry_run:
        plan_summary = {
            "dry_run": True,
            "version": ref["version"],
            "mode": mode,
            "profiles": doc["profiles"],
            "library_count": len(doc["library"]),
            "detection": detection,
            "config_action": ("overwrite" if config_path.exists() else "create") if candidate_config is not None else "keep",
            "context_files": sorted(files_to_retain.keys()),
            "obsolete_to_remove": obsolete_to_remove,
            "obsolete_preserved_modified": obsolete_modified_preserved,
            "targets": [
                {"target": key, "path": str(dest), "action": action, "bytes": len(content.encode("utf-8"))}
                for key, dest, action, content in planned_targets
            ],
        }
        if json_output:
            print(json.dumps(plan_summary, indent=2))
        else:
            print(f"[dry-run] Hexis {ref['version']} ({mode} mode)")
            if detection and detection.get("package_managers"):
                print(f"  Package managers: {', '.join(detection['package_managers'])}")
            print(f"  Profiles:         {', '.join(doc['profiles'])}")
            print(f"  Library:          {len(doc['library'])} entries")
            print(f"  [{plan_summary['config_action']:14s}] {config_path}")
            if files_to_retain:
                print(f"  [write         ] {ctx_dir} ({len(files_to_retain)} supplementary files)")
            for obs in obsolete_to_remove:
                print(f"  [remove        ] {ctx_dir / obs}")
            for mod in obsolete_modified_preserved:
                print(f"  [preserve-mod  ] {ctx_dir / mod}")
            for key, dest, action, content in planned_targets:
                print(f"  [{action:14s}] {dest} ({len(content.encode('utf-8'))} bytes)")
        return 0

    # --- ATOMIC WRITES WITH ROLLBACK ---
    backups: list[tuple[Path, bytes | None, int | None]] = []
    created_dirs: list[Path] = []
    try:
        for d in [project_dir, ext_root / "library/local", ext_root / "development-guidance.d", ext_root / "artifacts.d"]:
            if not d.exists():
                d.mkdir(parents=True, exist_ok=True)
                created_dirs.append(d)

        if candidate_config is not None:
            old_mode = config_path.stat().st_mode if config_path.exists() else None
            backups.append((config_path, config_path.read_bytes() if config_path.exists() else None, old_mode))
            _atomic_write(config_path, json.dumps(candidate_config, indent=2) + "\n", preserve_mode=old_mode)

        new_file_hashes: dict[str, str] = {}
        for rel, content in sorted(files_to_retain.items()):
            dest = ctx_dir / rel
            old_mode = dest.stat().st_mode if dest.exists() else None
            backups.append((dest, dest.read_bytes() if dest.exists() else None, old_mode))
            _atomic_write(dest, content, preserve_mode=old_mode)
            new_file_hashes[rel] = _sha256_str(content)

        for obs in obsolete_to_remove:
            obs_path = ctx_dir / obs
            if obs_path.is_file():
                backups.append((obs_path, obs_path.read_bytes(), obs_path.stat().st_mode))
                obs_path.unlink()

        if files_to_retain or prev_manifest is not None:
            mf_path = ctx_dir / CONTEXT_MANIFEST
            old_mode = mf_path.stat().st_mode if mf_path.exists() else None
            backups.append((mf_path, mf_path.read_bytes() if mf_path.exists() else None, old_mode))
            manifest_payload = {
                "manifest_version": 2,
                "targets": new_targets_map,
                "files": new_file_hashes,
            }
            _atomic_write(mf_path, json.dumps(manifest_payload, indent=2) + "\n", preserve_mode=old_mode)
            _prune_empty_dirs(ctx_dir)

        for _, dest, action, content in planned_targets:
            if action != "unchanged":
                old_mode = dest.stat().st_mode if dest.exists() else None
                backups.append((dest, dest.read_bytes() if dest.exists() else None, old_mode))
                _atomic_write(dest, content, preserve_mode=old_mode)
    except OSError as exc:
        rollback_errors: list[str] = []
        for path, old_bytes, old_mode in reversed(backups):
            try:
                if old_bytes is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(old_bytes)
                    if old_mode is not None:
                        os.chmod(path, stat.S_IMODE(old_mode))
            except OSError as rb_exc:
                rollback_errors.append(f"{path}: {rb_exc}")
        for d in reversed(created_dirs):
            _prune_empty_dirs(d)
            try:
                d.rmdir()
            except OSError:
                pass
        if rollback_errors:
            print(
                f"error: write failed ({exc}); rollback was INCOMPLETE: {'; '.join(rollback_errors)}",
                file=sys.stderr,
            )
        else:
            print(f"error: write failed and all changes were rolled back: {exc}", file=sys.stderr)
        return 1

    if obsolete_modified_preserved:
        print(
            "warning: preserved locally modified obsolete context file(s): "
            + ", ".join(obsolete_modified_preserved),
            file=sys.stderr,
        )

    verb = "Regenerated" if regenerate else "Initialized"
    print(f"{verb} Hexis {ref['version']} in {project_dir} ({mode} mode)")
    print(f"  Config:   {config_path}")
    print(f"  Profiles: {', '.join(doc['profiles'])}")
    print(f"  Library:  {len(doc['library'])} entries selected")
    if files_to_retain:
        print(f"  Context:  {ctx_dir} ({len(files_to_retain)} on-demand files)")
    if obsolete_to_remove:
        print(f"  Removed:  {len(obsolete_to_remove)} obsolete context file(s)")
    for key, dest, action, content in planned_targets:
        managed_bytes = len(_wrap_managed(per_target_md[key]).encode("utf-8"))
        total_bytes = len(content.encode("utf-8"))
        extra = f", total {total_bytes} bytes incl. handwritten" if total_bytes > managed_bytes + 40 else ""
        print(f"  Output:   {dest} ({action}, {managed_bytes} managed bytes{extra})")
    return 0
