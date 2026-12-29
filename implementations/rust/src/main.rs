//! Standalone Hexis LLM instruction extractor (Schema 3, full & compact modes).

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::env;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const MAX_BYTES: u64 = 512 * 1024;
const DEFAULT_COMPACT_BUDGET: usize = 24 * 1024;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Reference {
    schema: u8,
    #[serde(default)]
    files: BTreeMap<String, String>,
    #[serde(default)]
    library: BTreeMap<String, RawLibraryEntry>,
    #[serde(default)]
    profile_order: BTreeMap<String, Vec<String>>,
    #[serde(default)]
    #[allow(dead_code)]
    checks: Vec<serde_json::Value>,
    version: String,
    profiles: BTreeMap<String, BTreeMap<String, String>>,
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Layer {
    version: Option<String>,
    profiles: Option<Vec<String>>,
    library: Option<Vec<String>>,
    rules: BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct Manifest {
    version: String,
    #[serde(default)]
    layers: Vec<ManifestLayer>,
    #[serde(default)]
    bundles: Vec<ManifestBundleRef>,
}

#[derive(Deserialize)]
struct ManifestLayer {
    id: String,
    #[serde(default = "default_order")]
    order: i32,
}

fn default_order() -> i32 {
    99
}

#[derive(Deserialize)]
struct ManifestBundleRef {
    id: String,
    path: String,
}

#[derive(Deserialize)]
struct BundleMeta {
    id: String,
    #[serde(default)]
    layer: String,
    #[serde(default)]
    requires: Vec<String>,
    #[serde(default)]
    conflicts_with: Vec<String>,
    #[serde(default)]
    compatible_languages: Vec<String>,
}

struct BundleEntry {
    meta: BundleMeta,
    rel_path: String,
    manifest_index: usize,
    layer_order: i32,
}

struct Registry {
    bundles: BTreeMap<String, BundleEntry>,
}

#[derive(Clone, Deserialize)]
struct RawLibraryEntry {
    #[serde(default)]
    capability: String,
    #[serde(default)]
    status: String,
    #[serde(default)]
    approved_package_or_implementation: String,
    #[serde(default)]
    reference_example: String,
    #[serde(default)]
    rules: Vec<String>,
    #[serde(default)]
    verification: String,
    #[serde(default)]
    exceptions: String,
}

#[derive(Clone, Serialize)]
struct LibraryEntry {
    id: String,
    source: String,
    capability: String,
    status: String,
    approved_package_or_implementation: String,
    reference_example: String,
    rules: Vec<String>,
    verification: String,
    exceptions: String,
}

#[derive(Serialize)]
struct OrderedRule {
    key: String,
    short_key: String,
    source: String,
    text: String,
}

#[derive(Serialize)]
struct DropInFile {
    name: String,
    text: String,
}

#[derive(Serialize)]
struct ExtractedDoc {
    version: String,
    profiles: Vec<String>,
    rules: Vec<OrderedRule>,
    local_guidance: Vec<DropInFile>,
    library: Vec<LibraryEntry>,
    local_artifacts: Vec<DropInFile>,
    #[serde(skip_serializing)]
    bundle_artifacts: BTreeMap<String, BTreeMap<String, String>>,
}

#[derive(Serialize)]
struct CompactJsonDoc<'a> {
    version: &'a str,
    profiles: &'a [String],
    rules: &'a [OrderedRule],
    local_guidance: &'a [DropInFile],
    library: &'a [LibraryEntry],
    local_artifacts: &'a [DropInFile],
    mode: &'static str,
    rendered_bytes: usize,
    context_files: Vec<String>,
}

fn valid_ident(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 80
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

fn valid_lib_id(s: &str) -> bool {
    s.split_once('/')
        .is_some_and(|(g, slug)| valid_ident(g) && valid_ident(slug))
}

fn valid_selector(s: &str) -> bool {
    let pat = s.strip_prefix('!').unwrap_or(s);
    pat.split_once('/')
        .is_some_and(|(g, slug)| valid_ident(g) && (slug == "*" || valid_ident(slug)))
}

fn valid_version(v: &str) -> bool {
    let parts: Vec<_> = v.split('.').collect();
    if parts.len() != 3 {
        return false;
    }
    parts
        .iter()
        .all(|p| p.parse::<u32>().is_ok_and(|n| n.to_string() == *p))
}

fn read_bounded(path: &Path) -> Result<String, String> {
    let file = fs::File::open(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut buf = Vec::new();
    file.take(MAX_BYTES + 1)
        .read_to_end(&mut buf)
        .map_err(|e| format!("{}: {e}", path.display()))?;
    if buf.len() as u64 > MAX_BYTES {
        return Err(format!("File exceeds {MAX_BYTES} bytes: {}", path.display()));
    }
    String::from_utf8(buf).map_err(|e| format!("{}: {e}", path.display()))
}

fn normalize_entry(id: String, raw: RawLibraryEntry, source: &str) -> LibraryEntry {
    LibraryEntry {
        id,
        source: source.to_string(),
        capability: raw.capability,
        status: raw.status,
        approved_package_or_implementation: raw.approved_package_or_implementation,
        reference_example: raw.reference_example,
        rules: raw.rules,
        verification: raw.verification,
        exceptions: raw.exceptions,
    }
}

fn load_reference(path: &Path) -> Result<Reference, String> {
    let raw = read_bounded(path)?;
    let r: Reference = serde_json::from_str(&raw).map_err(|e| format!("{}: {e}", path.display()))?;
    if !matches!(r.schema, 3 | 4) || !valid_version(&r.version) {
        return Err(format!(
            "Unsupported Hexis schema {} or version {:?} (supported schemas: 3, 4)",
            r.schema, r.version
        ));
    }
    if r.files.is_empty() || !r.profiles.contains_key("general") {
        return Err("Reference missing required files or 'general' profile".into());
    }
    for (p, rules) in &r.profiles {
        if !valid_ident(p) || rules.is_empty() {
            return Err(format!("Invalid or empty profile {p:?}"));
        }
        for (k, v) in rules {
            if !valid_ident(k) || v.trim().is_empty() {
                return Err(format!("Invalid or empty rule {p}.{k}"));
            }
        }
        if r.schema == 4 {
            let order = r
                .profile_order
                .get(p)
                .ok_or_else(|| format!("Schema 4 missing profile_order for {p:?}"))?;
            let order_set: BTreeSet<&String> = order.iter().collect();
            let rule_set: BTreeSet<&String> = rules.keys().collect();
            if order.len() != order_set.len() || order_set != rule_set {
                return Err(format!("Invalid or incomplete profile_order for {p:?}"));
            }
        }
    }
    for lib_id in r.library.keys() {
        if !valid_lib_id(lib_id) {
            return Err(format!("Invalid library id in reference: {lib_id:?}"));
        }
    }
    Ok(r)
}

fn load_registry(r: &Reference) -> Result<Registry, String> {
    let manifest_raw = r
        .files
        .get("manifest.yml")
        .ok_or("Missing manifest.yml in Hexis reference")?;
    let manifest: Manifest =
        serde_yaml_ng::from_str(manifest_raw).map_err(|e| format!("manifest.yml: {e}"))?;
    if manifest.version != r.version {
        return Err("Manifest version does not match reference version".into());
    }
    let layer_order: BTreeMap<String, i32> = manifest
        .layers
        .into_iter()
        .map(|l| (l.id, l.order))
        .collect();
    let mut bundles = BTreeMap::new();
    for (idx, b) in manifest.bundles.into_iter().enumerate() {
        if !valid_ident(&b.id) {
            return Err(format!("Invalid bundle id {:?}", b.id));
        }
        let meta_key = format!("{}/bundle.yml", b.path);
        let meta_raw = r
            .files
            .get(&meta_key)
            .ok_or_else(|| format!("Missing {meta_key}"))?;
        let meta: BundleMeta =
            serde_yaml_ng::from_str(meta_raw).map_err(|e| format!("{meta_key}: {e}"))?;
        if meta.id != b.id {
            return Err(format!("Mismatched bundle id {:?}", b.id));
        }
        let order = layer_order.get(&meta.layer).copied().unwrap_or(99);
        bundles.insert(
            b.id,
            BundleEntry {
                meta,
                rel_path: b.path,
                manifest_index: idx,
                layer_order: order,
            },
        );
    }
    Ok(Registry { bundles })
}

fn load_layer(path: Option<&Path>) -> Result<Layer, String> {
    let Some(p) = path else {
        return Ok(Layer::default());
    };
    if !p.exists() {
        return Ok(Layer::default());
    }
    let raw = read_bounded(p)?;
    serde_json::from_str(&raw).map_err(|e| format!("{}: {e}", p.display()))
}

fn resolve_bundles(reg: &Registry, profiles: &[String]) -> Result<Vec<String>, String> {
    let mut selected = BTreeSet::new();
    let mut queue = Vec::new();
    for pid in profiles {
        let target = if pid == "general" {
            "engineering-foundations"
        } else {
            pid.as_str()
        };
        if reg.bundles.contains_key(target) {
            queue.push(target.to_string());
        }
    }

    while let Some(bid) = queue.pop() {
        if !selected.insert(bid.clone()) {
            continue;
        }
        let entry = &reg.bundles[&bid];
        for req in &entry.meta.requires {
            if !reg.bundles.contains_key(req) {
                return Err(format!("Bundle {bid:?} requires unknown bundle {req:?}"));
            }
            if !selected.contains(req) {
                queue.push(req.clone());
            }
        }
    }

    let mut ordered_bundles: Vec<String> = selected.into_iter().collect();
    ordered_bundles.sort_by_key(|bid| {
        let e = &reg.bundles[bid];
        (e.layer_order, e.manifest_index)
    });

    let mut resolved = profiles.to_vec();
    for bid in ordered_bundles {
        if !resolved.contains(&bid) {
            resolved.push(bid);
        }
    }

    let active_bundles: Vec<&String> = resolved
        .iter()
        .filter(|id| reg.bundles.contains_key(*id))
        .collect();
    let active_set: BTreeSet<&str> = active_bundles.iter().map(|s| s.as_str()).collect();

    for bid in &active_bundles {
        let meta = &reg.bundles[*bid].meta;
        for conflict in &meta.conflicts_with {
            if active_set.contains(conflict.as_str()) {
                return Err(format!("Conflicting bundles selected: {bid} and {conflict}"));
            }
        }
    }

    let active_languages: BTreeSet<&str> = active_bundles
        .iter()
        .filter(|id| reg.bundles[**id].meta.layer == "language")
        .map(|id| id.as_str())
        .collect();

    for bid in &active_bundles {
        let compat = &reg.bundles[*bid].meta.compatible_languages;
        if !compat.is_empty()
            && !compat.iter().any(|l| l == "any")
            && !compat.iter().any(|l| active_languages.contains(l.as_str()))
        {
            return Err(format!(
                "Bundle {bid:?} requires one of languages {compat:?}, but active languages are {active_languages:?}"
            ));
        }
    }

    Ok(resolved)
}

fn overlay_library_dir(
    pool: &mut BTreeMap<String, LibraryEntry>,
    lib_dir: &Path,
    source: &str,
) -> Result<(), String> {
    if !lib_dir.is_dir() {
        return Ok(());
    }
    let mut group_dirs: Vec<PathBuf> = fs::read_dir(lib_dir)
        .map_err(|e| format!("{}: {e}", lib_dir.display()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("{}: {e}", lib_dir.display()))?
        .into_iter()
        .map(|e| e.path())
        .filter(|p| p.is_dir())
        .collect();
    group_dirs.sort();

    for group_dir in group_dirs {
        let group = group_dir
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or_else(|| format!("Invalid group directory: {}", group_dir.display()))?;
        if !valid_ident(group) {
            return Err(format!("Invalid library group {group:?}"));
        }
        let mut files: Vec<PathBuf> = fs::read_dir(&group_dir)
            .map_err(|e| format!("{}: {e}", group_dir.display()))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("{}: {e}", group_dir.display()))?
            .into_iter()
            .map(|e| e.path())
            .filter(|p| p.is_file())
            .collect();
        files.sort();

        for path in files {
            let ext = path
                .extension()
                .and_then(|s| s.to_str())
                .map(str::to_ascii_lowercase)
                .unwrap_or_default();
            if ext != "yml" && ext != "yaml" {
                continue;
            }
            let slug = path
                .file_stem()
                .and_then(|s| s.to_str())
                .ok_or_else(|| format!("Invalid library filename: {}", path.display()))?;
            if !valid_ident(slug) {
                return Err(format!("Invalid library slug {slug:?}"));
            }
            let entry_id = format!("{group}/{slug}");
            let raw = read_bounded(&path)?;
            let parsed: RawLibraryEntry =
                serde_yaml_ng::from_str(&raw).map_err(|e| format!("{}: {e}", path.display()))?;
            pool.insert(entry_id.clone(), normalize_entry(entry_id, parsed, source));
        }
    }
    Ok(())
}

fn select_library(
    pool: &BTreeMap<String, LibraryEntry>,
    selectors: &[String],
) -> Result<Vec<LibraryEntry>, String> {
    let mut selected_ids: Vec<String> = Vec::new();
    for selector in selectors {
        if !valid_selector(selector) {
            return Err(format!("Invalid library selector: {selector:?}"));
        }
        let (exclude, pattern) = match selector.strip_prefix('!') {
            Some(rest) => (true, rest),
            None => (false, selector.as_str()),
        };
        let (group, slug) = pattern.split_once('/').unwrap();
        if exclude {
            if slug == "*" {
                let prefix = format!("{group}/");
                selected_ids.retain(|sid| !sid.starts_with(&prefix));
            } else {
                selected_ids.retain(|sid| sid != pattern);
            }
        } else if slug == "*" {
            let prefix = format!("{group}/");
            for lib_id in pool.keys() {
                if lib_id.starts_with(&prefix) && !selected_ids.contains(lib_id) {
                    selected_ids.push(lib_id.clone());
                }
            }
        } else {
            if !pool.contains_key(pattern) {
                return Err(format!("Unknown library entry: {pattern:?}"));
            }
            if !selected_ids.iter().any(|sid| sid == pattern) {
                selected_ids.push(pattern.to_string());
            }
        }
    }
    Ok(selected_ids
        .into_iter()
        .map(|id| pool[&id].clone())
        .collect())
}

fn collect_dropins(dirs: &[PathBuf], exts: &[&str]) -> Result<Vec<(String, PathBuf)>, String> {
    let mut found = Vec::new();
    for dir in dirs {
        if !dir.is_dir() {
            continue;
        }
        let mut entries: Vec<(String, PathBuf)> = Vec::new();
        for item in fs::read_dir(dir).map_err(|e| format!("{}: {e}", dir.display()))? {
            let item = item.map_err(|e| format!("{}: {e}", dir.display()))?;
            let path = item.path();
            if path.is_file() {
                let ext = path
                    .extension()
                    .and_then(|s| s.to_str())
                    .map(|s| format!(".{}", s.to_ascii_lowercase()))
                    .unwrap_or_default();
                if exts.iter().any(|wanted| *wanted == ext) {
                    let name = item.file_name().to_string_lossy().into_owned();
                    entries.push((name, path));
                }
            }
        }
        entries.sort_by(|a, b| a.0.cmp(&b.0));
        found.extend(entries);
    }
    Ok(found)
}

fn extract(
    reference_path: &Path,
    project_dir: &Path,
    user_config_path: Option<&Path>,
) -> Result<ExtractedDoc, String> {
    let r = load_reference(reference_path)?;
    let user_layer = load_layer(user_config_path)?;
    let project_layer_path = project_dir.join(".hexis.json");
    let project_layer = load_layer(Some(&project_layer_path))?;

    let pinned = project_layer
        .version
        .as_deref()
        .or(user_layer.version.as_deref());
    if let Some(v) = pinned {
        if v != r.version {
            return Err(format!(
                "Pinned Hexis version {v} does not match reference {}",
                r.version
            ));
        }
    }

    let raw_profiles = project_layer
        .profiles
        .or(user_layer.profiles)
        .unwrap_or_else(|| vec!["general".into()]);
    if raw_profiles.is_empty() {
        return Err("Choose at least one Hexis profile".into());
    }
    let unique: BTreeSet<&String> = raw_profiles.iter().collect();
    if unique.len() != raw_profiles.len() {
        return Err("Duplicate profile in selection".into());
    }

    let registry = load_registry(&r)?;
    let profiles = resolve_bundles(&registry, &raw_profiles)?;

    let mut rules: BTreeMap<String, (String, &'static str)> = BTreeMap::new();
    for profile in &profiles {
        let map = r
            .profiles
            .get(profile)
            .ok_or_else(|| format!("Unknown Hexis profile: {profile}"))?;
        for (k, v) in map {
            rules.insert(format!("{profile}.{k}"), (v.clone(), "reference"));
        }
    }

    for (source, overrides) in [("user", user_layer.rules), ("project", project_layer.rules)] {
        for (k, v) in overrides {
            if source == "user"
                && k.split_once('.')
                    .is_some_and(|(p, _)| !profiles.iter().any(|s| s == p))
            {
                continue;
            }
            if !rules.contains_key(&k) || v.trim().is_empty() {
                return Err(format!("Unknown or empty Hexis override: {k}"));
            }
            rules.insert(k, (v, source));
        }
    }

    let mut ordered_rules = Vec::new();
    for profile in &profiles {
        let keys: Vec<&String> = if r.schema == 4 {
            r.profile_order[profile].iter().collect()
        } else {
            let mut ks: Vec<&String> = r.profiles[profile].keys().collect();
            if let Some((_, md)) = r
                .files
                .iter()
                .find(|(p, _)| p.ends_with(&format!("/{profile}/development-guidance.md")))
            {
                ks.sort_by_key(|k| md.find(&r.profiles[profile][*k]).unwrap_or(usize::MAX));
            }
            ks
        };
        for k in keys {
            let full_key = format!("{profile}.{k}");
            let (text, source) = &rules[&full_key];
            ordered_rules.push(OrderedRule {
                key: full_key,
                short_key: k.clone(),
                source: (*source).to_string(),
                text: text.clone(),
            });
        }
    }

    let user_ext_dir = user_config_path.and_then(|p| p.parent().map(Path::to_path_buf));
    let project_ext_dir = project_dir.join(".hexis");

    let mut pool: BTreeMap<String, LibraryEntry> = r
        .library
        .into_iter()
        .map(|(id, raw)| (id.clone(), normalize_entry(id, raw, "reference")))
        .collect();
    if let Some(u) = &user_ext_dir {
        overlay_library_dir(&mut pool, &u.join("library"), "user")?;
    }
    overlay_library_dir(&mut pool, &project_ext_dir.join("library"), "project")?;

    let library_selectors = project_layer
        .library
        .or(user_layer.library)
        .unwrap_or_default();
    let library = select_library(&pool, &library_selectors)?;

    let mut guidance_dirs = Vec::new();
    if let Some(u) = &user_ext_dir {
        guidance_dirs.push(u.join("development-guidance.d"));
    }
    guidance_dirs.push(project_ext_dir.join("development-guidance.d"));
    let mut local_guidance = Vec::new();
    for (name, p) in collect_dropins(&guidance_dirs, &[".md"])? {
        local_guidance.push(DropInFile {
            name,
            text: read_bounded(&p)?.trim().to_string(),
        });
    }

    let mut artifact_dirs = Vec::new();
    if let Some(u) = &user_ext_dir {
        artifact_dirs.push(u.join("artifacts.d"));
    }
    artifact_dirs.push(project_ext_dir.join("artifacts.d"));
    let mut local_artifacts = Vec::new();
    for (name, p) in collect_dropins(&artifact_dirs, &[".md", ".yml", ".yaml", ".txt"])? {
        local_artifacts.push(DropInFile {
            name,
            text: read_bounded(&p)?.trim().to_string(),
        });
    }

    let mut bundle_artifacts: BTreeMap<String, BTreeMap<String, String>> = BTreeMap::new();
    for profile in &profiles {
        if let Some(bundle) = registry.bundles.get(profile) {
            let prefix = format!("{}/artifacts/", bundle.rel_path);
            let mut arts = BTreeMap::new();
            for (rel, content) in &r.files {
                if let Some(art_name) = rel.strip_prefix(&prefix) {
                    arts.insert(art_name.to_string(), content.clone());
                }
            }
            if !arts.is_empty() {
                bundle_artifacts.insert(profile.clone(), arts);
            }
        }
    }

    Ok(ExtractedDoc {
        version: r.version,
        profiles,
        rules: ordered_rules,
        local_guidance,
        library,
        local_artifacts,
        bundle_artifacts,
    })
}

fn render_markdown(doc: &ExtractedDoc) -> String {
    let mut out = format!("## Hexis {} · {}\n\n", doc.version, doc.profiles.join(", "));
    for rule in &doc.rules {
        if rule.short_key.starts_with("doc-") {
            out.push_str(&format!(
                "\n<!-- {} ({}) -->\n{}\n",
                rule.key, rule.source, rule.text
            ));
        } else {
            out.push_str(&format!(
                "- **{}** ({}) — {}\n",
                rule.key, rule.source, rule.text
            ));
        }
    }

    if !doc.local_guidance.is_empty() {
        out.push_str("\n### Local development guidance\n");
        for item in &doc.local_guidance {
            out.push_str(&format!(
                "\n<!-- local:development-guidance.d/{} -->\n{}\n",
                item.name, item.text
            ));
        }
    }

    if !doc.library.is_empty() {
        out.push_str("\n### Software library\n\n");
        for entry in &doc.library {
            out.push_str(&format!(
                "- **{}** ({}) · {} ({}) — {}\n",
                entry.id,
                entry.source,
                entry.capability,
                entry.status,
                entry.approved_package_or_implementation
            ));
            for rule_text in &entry.rules {
                out.push_str(&format!("  - {rule_text}\n"));
            }
            if !entry.reference_example.is_empty() {
                out.push_str(&format!("  - *Example*: {}\n", entry.reference_example));
            }
            if !entry.verification.is_empty() {
                out.push_str(&format!("  - *Verification*: {}\n", entry.verification));
            }
            if !entry.exceptions.is_empty() {
                out.push_str(&format!("  - *Exceptions*: {}\n", entry.exceptions));
            }
        }
    }

    if !doc.local_artifacts.is_empty() {
        out.push_str("\n### Local artifacts\n");
        for item in &doc.local_artifacts {
            out.push_str(&format!(
                "\n<!-- local:artifacts.d/{} -->\n{}\n",
                item.name, item.text
            ));
        }
    }

    out
}

fn strip_mandatory_prefix(line: &str) -> String {
    let s = line.trim();
    for prefix in ["* **`[Mandatory]`**", "- **`[Mandatory]`**", "**`[Mandatory]`**"] {
        if let Some(rest) = s.strip_prefix(prefix) {
            return rest.trim_start_matches([':', ' ']).trim().to_string();
        }
    }
    s.trim_start_matches(['*', '-', ' ']).trim().to_string()
}

fn rebase_bundle_artifact_links(text: &str, profile: &str, context_rel_prefix: Option<&str>) -> String {
    let Some(raw_prefix) = context_rel_prefix else {
        return text.to_string();
    };
    let base = raw_prefix.trim_end_matches('/');
    let mut out = String::with_capacity(text.len());
    let mut rest = text;
    while let Some(idx) = rest.find("](artifacts/") {
        out.push_str(&rest[..idx]);
        out.push_str(&format!("]({base}/bundles/{profile}/artifacts/"));
        rest = &rest[idx + "](artifacts/".len()..];
    }
    out.push_str(rest);
    out
}

fn extract_mandatory_blocks(
    text: &str,
    prof: &str,
    context_rel_prefix: Option<&str>,
) -> Vec<String> {
    let mut blocks = Vec::new();
    let lines: Vec<&str> = text.lines().collect();
    let mut in_fence = false;
    let mut i = 0;
    while i < lines.len() {
        let line = lines[i];
        let stripped = line.trim();
        if stripped.starts_with("```") {
            in_fence = !in_fence;
            i += 1;
            continue;
        }
        if in_fence {
            i += 1;
            continue;
        }
        if line.contains("`[Mandatory]`")
            && !stripped.starts_with("* **`[Mandatory]`**: Non-negotiable")
        {
            if !(stripped.starts_with('*') || stripped.starts_with('-')) {
                i += 1;
                continue;
            }
            let base_indent = line.len() - line.trim_start_matches(' ').len();
            let mut block_lines = vec![format!("- ({prof}) {}", strip_mandatory_prefix(line))];
            let mut j = i + 1;
            let mut sub_fence = false;
            while j < lines.len() {
                let nxt = lines[j];
                let nxt_stripped = nxt.trim();
                if nxt_stripped.is_empty() {
                    if sub_fence {
                        block_lines.push(String::new());
                        j += 1;
                        continue;
                    }
                    let mut k = j + 1;
                    while k < lines.len() && lines[k].trim().is_empty() {
                        k += 1;
                    }
                    if k < lines.len() {
                        let la = lines[k];
                        let la_indent = la.len() - la.trim_start_matches(' ').len();
                        if la_indent > base_indent {
                            block_lines.push(String::new());
                            j += 1;
                            continue;
                        }
                    }
                    break;
                }
                let nxt_indent = nxt.len() - nxt.trim_start_matches(' ').len();
                if sub_fence {
                    block_lines.push(nxt.to_string());
                    if nxt_stripped.starts_with("```") {
                        sub_fence = false;
                    }
                    j += 1;
                    continue;
                }
                if nxt_indent > base_indent {
                    if nxt_stripped.starts_with("```") {
                        sub_fence = true;
                    }
                    block_lines.push(nxt.to_string());
                    j += 1;
                } else {
                    break;
                }
            }
            while block_lines.last().is_some_and(|l| l.trim().is_empty()) {
                block_lines.pop();
            }
            let block_text = format!("{}\n", block_lines.join("\n"));
            blocks.push(rebase_bundle_artifact_links(&block_text, prof, context_rel_prefix));
            i = j;
        } else {
            i += 1;
        }
    }
    blocks
}

fn build_context_files(doc: &ExtractedDoc) -> BTreeMap<String, String> {
    let mut ctx = BTreeMap::new();

    let mut by_profile: BTreeMap<&str, Vec<&OrderedRule>> = BTreeMap::new();
    for rule in &doc.rules {
        if rule.short_key.starts_with("doc-") {
            let prof = rule.key.split_once('.').map(|(p, _)| p).unwrap_or("");
            by_profile.entry(prof).or_default().push(rule);
        }
    }

    for prof in &doc.profiles {
        if let Some(secs) = by_profile.get(prof.as_str()) {
            let mut body = format!("<!-- Hexis {} supplementary guidance: {} -->\n", doc.version, prof);
            for r in secs {
                body.push_str(&format!("\n<!-- {} ({}) -->\n{}\n", r.key, r.source, r.text));
            }
            ctx.insert(format!("bundles/{prof}/development-guidance.md"), body);
        }
        if let Some(arts) = doc.bundle_artifacts.get(prof.as_str()) {
            for (art_name, art_content) in arts {
                ctx.insert(format!("bundles/{prof}/artifacts/{art_name}"), art_content.clone());
            }
        }
    }

    let mut by_group: BTreeMap<&str, Vec<&LibraryEntry>> = BTreeMap::new();
    for entry in &doc.library {
        let group = entry.id.split_once('/').map(|(g, _)| g).unwrap_or("");
        by_group.entry(group).or_default().push(entry);
    }

    for (group, entries) in by_group {
        let mut body = format!("# Hexis Software Library — {group}\n\n");
        for e in entries {
            body.push_str(&format!("## {} ({}) — {}\n\n", e.id, e.source, e.capability));
            body.push_str(&format!("- **Status**: {}\n", e.status));
            body.push_str(&format!("- **Approved**: {}\n", e.approved_package_or_implementation));
            if !e.reference_example.is_empty() {
                body.push_str(&format!("- **Example**: {}\n", e.reference_example));
            }
            if !e.rules.is_empty() {
                body.push_str("- **Rules**:\n");
                for r in &e.rules {
                    body.push_str(&format!("  - {r}\n"));
                }
            }
            if !e.verification.is_empty() {
                body.push_str(&format!("- **Verification**: {}\n", e.verification));
            }
            if !e.exceptions.is_empty() {
                body.push_str(&format!("- **Exceptions**: {}\n", e.exceptions));
            }
            body.push('\n');
        }
        ctx.insert(format!("library/{group}.md"), body);
    }

    for item in &doc.local_artifacts {
        ctx.insert(format!("artifacts/{}", item.name), format!("{}\n", item.text));
    }

    ctx
}

fn write_context_files(context_dir: &Path, ctx_files: &BTreeMap<String, String>) -> Result<(), String> {
    for (rel, content) in ctx_files {
        let dest = context_dir.join(rel);
        if let Some(parent) = dest.parent() {
            fs::create_dir_all(parent).map_err(|e| format!("{}: {e}", parent.display()))?;
        }
        fs::write(&dest, content).map_err(|e| format!("{}: {e}", dest.display()))?;
    }
    Ok(())
}

fn render_compact_markdown(
    doc: &ExtractedDoc,
    max_bytes: usize,
    context_rel_prefix: &str,
) -> Result<String, String> {
    let prefix = context_rel_prefix.trim_end_matches('/');
    let header = format!(
        "## Hexis {} (compact) · {}\n\n",
        doc.version,
        doc.profiles.join(", ")
    );

    // 1. Project overrides & local guidance
    let mut sec1_body = String::new();
    for rule in &doc.rules {
        if rule.source == "user" || rule.source == "project" {
            let prof = rule.key.split_once('.').map(|(p, _)| p).unwrap_or("");
            let body = rebase_bundle_artifact_links(&rule.text, prof, Some(prefix));
            sec1_body.push_str(&format!(
                "- **{}** ({}) — {body}\n",
                rule.key, rule.source
            ));
        }
    }
    for item in &doc.local_guidance {
        sec1_body.push_str(&format!(
            "\n<!-- local:development-guidance.d/{} -->\n{}\n",
            item.name, item.text
        ));
    }
    let sec1 = if sec1_body.is_empty() {
        String::new()
    } else {
        format!("### 1. Project overrides & local guidance\n\n{sec1_body}\n")
    };

    // 2. Mandatory engineering constraints (full semantic blocks)
    let mut sec2_body = String::new();
    for rule in &doc.rules {
        if rule.source == "user" || rule.source == "project" {
            continue;
        }
        if !rule.short_key.starts_with("doc-") {
            sec2_body.push_str(&format!("- **{}** — {}\n", rule.key, rule.text));
        } else {
            let prof = rule.key.split_once('.').map(|(p, _)| p).unwrap_or("");
            for block in extract_mandatory_blocks(&rule.text, prof, Some(prefix)) {
                sec2_body.push_str(&block);
            }
        }
    }
    let sec2 = if sec2_body.is_empty() {
        String::new()
    } else {
        format!("### 2. Mandatory engineering constraints\n\n{sec2_body}\n")
    };

    // 3. Mandatory software capabilities (status == Mandatory ONLY; precedence != obligation)
    let mandatory_libs: Vec<&LibraryEntry> = doc
        .library
        .iter()
        .filter(|e| e.status.eq_ignore_ascii_case("mandatory"))
        .collect();
    let mut recommended_libs: Vec<&LibraryEntry> = doc
        .library
        .iter()
        .filter(|e| !e.status.eq_ignore_ascii_case("mandatory"))
        .collect();
    recommended_libs.sort_by_key(|e| if e.source == "project" { 0 } else { 1 });

    let mut sec3_body = String::new();
    for e in &mandatory_libs {
        sec3_body.push_str(&format!(
            "- **{}** ({}) · {} — {}\n",
            e.id, e.source, e.capability, e.approved_package_or_implementation
        ));
        for r in &e.rules {
            sec3_body.push_str(&format!("  - {r}\n"));
        }
        if !e.exceptions.trim().is_empty() && !e.exceptions.trim().eq_ignore_ascii_case("none") {
            sec3_body.push_str(&format!("  - *Exceptions*: {}\n", e.exceptions));
        }
    }
    let sec3 = if sec3_body.is_empty() {
        String::new()
    } else {
        format!("### 3. Mandatory software capabilities\n\n{sec3_body}\n")
    };

    // 4. Verification requirements
    let mut verif_seen = BTreeSet::new();
    let mut sec4_body = String::new();
    for e in &mandatory_libs {
        let v = e.verification.trim();
        if !v.is_empty() && verif_seen.insert(v.to_string()) {
            sec4_body.push_str(&format!("- ({}) {v}\n", e.id));
        }
    }
    for item in &doc.local_artifacts {
        sec4_body.push_str(&format!(
            "- Local artifact `{}`: consult `{context_rel_prefix}/artifacts/{}`\n",
            item.name, item.name
        ));
    }
    let sec4 = if sec4_body.is_empty() {
        String::new()
    } else {
        format!("### 4. Verification requirements\n\n{sec4_body}\n")
    };

    // 6. On-demand guidance index
    let ctx_files = build_context_files(doc);
    let mut sec6_body =
        String::from("Consult these local files on demand before working in the corresponding area:\n\n");
    for rel in ctx_files.keys() {
        if let Some(rest) = rel.strip_prefix("bundles/") {
            if let Some(bundle) = rest.strip_suffix("/development-guidance.md") {
                sec6_body.push_str(&format!(
                    "- **{bundle} guidance** (architecture, rationale, non-mandatory practices): `{context_rel_prefix}/{rel}`\n"
                ));
            }
        } else if let Some(rest) = rel.strip_prefix("library/") {
            let group = rest.strip_suffix(".md").unwrap_or(rest);
            let prefix = format!("{group}/");
            let count = doc.library.iter().filter(|e| e.id.starts_with(&prefix)).count();
            sec6_body.push_str(&format!(
                "- **{group} library** ({count} capabilities with examples, rules & verification): `{context_rel_prefix}/{rel}`\n"
            ));
        } else if let Some(name) = rel.strip_prefix("artifacts/") {
            sec6_body.push_str(&format!(
                "- **local artifact `{name}`**: `{context_rel_prefix}/{rel}`\n"
            ));
        }
    }
    let sec6 = format!("### 6. On-demand guidance index\n\n{sec6_body}");

    let mandatory_total = header.len() + sec1.len() + sec2.len() + sec3.len() + sec4.len() + sec6.len();
    if mandatory_total > max_bytes {
        return Err(format!(
            "Compact budget exceeded: mandatory content requires {mandatory_total} UTF-8 bytes (budget: {max_bytes} bytes).\n\
              Header:                         {} bytes\n\
              1. Project overrides & local:   {} bytes\n\
              2. Mandatory constraints:       {} bytes\n\
              3. Mandatory capabilities:      {} bytes\n\
              4. Verification requirements:   {} bytes\n\
              6. On-demand guidance index:    {} bytes\n\
            Increase --max-bytes or narrow active profiles/local overrides.",
            header.len(),
            sec1.len(),
            sec2.len(),
            sec3.len(),
            sec4.len(),
            sec6.len()
        ));
    }

    // 5. Recommended software capabilities (fit cleanly within remaining budget)
    let mut sec5 = String::new();
    if !recommended_libs.is_empty() {
        let sec5_header = "### 5. Recommended software capabilities\n\n";
        let mut sec5_lines = String::new();
        let mut omitted = 0usize;
        let mut remaining = max_bytes.saturating_sub(mandatory_total + sec5_header.len() + 1);
        let footer_reserve = 96usize;
        for e in recommended_libs {
            let group = e.id.split_once('/').map(|(g, _)| g).unwrap_or("");
            let src_tag = if e.source != "reference" {
                format!(" ({})", e.source)
            } else {
                String::new()
            };
            let line = format!(
                "- **{}**{src_tag} · {} ({}) — {} (see `{context_rel_prefix}/library/{group}.md`)\n",
                e.id, e.capability, e.status, e.approved_package_or_implementation
            );
            if remaining >= footer_reserve && line.len() <= remaining - footer_reserve {
                remaining -= line.len();
                sec5_lines.push_str(&line);
            } else {
                omitted += 1;
            }
        }
        if omitted > 0 {
            sec5_lines.push_str(&format!(
                "- *({omitted} additional recommendations available in `{context_rel_prefix}/library/`)*\n"
            ));
        }
        if !sec5_lines.is_empty() {
            sec5 = format!("{sec5_header}{sec5_lines}\n");
        }
    }

    let result = format!("{header}{sec1}{sec2}{sec3}{sec4}{sec5}{sec6}");
    if result.len() > max_bytes {
        return Err(format!(
            "Rendered compact output ({} bytes) exceeds budget ({max_bytes} bytes)",
            result.len()
        ));
    }
    Ok(result)
}

fn format_stats(doc: &ExtractedDoc, rendered: &str, mode: &str) -> String {
    let mut by_profile: BTreeMap<&str, usize> = BTreeMap::new();
    for r in &doc.rules {
        let prof = r.key.split_once('.').map(|(p, _)| p).unwrap_or("");
        *by_profile.entry(prof).or_default() += r.text.len();
    }
    let mut by_group: BTreeMap<&str, usize> = BTreeMap::new();
    for e in &doc.library {
        let group = e.id.split_once('/').map(|(g, _)| g).unwrap_or("");
        let sz = e.capability.len()
            + e.approved_package_or_implementation.len()
            + e.rules.iter().map(String::len).sum::<usize>()
            + e.reference_example.len()
            + e.verification.len()
            + e.exceptions.len();
        *by_group.entry(group).or_default() += sz;
    }
    let local_g: usize = doc.local_guidance.iter().map(|i| i.text.len()).sum();
    let local_a: usize = doc.local_artifacts.iter().map(|i| i.text.len()).sum();

    let mut out = format!(
        "Hexis stats ({mode} mode): {} UTF-8 bytes total\n  Profiles (source text):\n",
        rendered.len()
    );
    for prof in &doc.profiles {
        if let Some(sz) = by_profile.get(prof.as_str()) {
            out.push_str(&format!("    - {prof:26} {sz:7} bytes\n"));
        }
    }
    if !by_group.is_empty() {
        out.push_str("  Library groups (source text):\n");
        for (g, sz) in by_group {
            out.push_str(&format!("    - {g:26} {sz:7} bytes\n"));
        }
    }
    out.push_str(&format!("  Local guidance drop-ins:     {local_g:7} bytes\n"));
    out.push_str(&format!("  Local artifacts drop-ins:    {local_a:7} bytes\n"));
    out
}

fn default_user_config() -> Option<PathBuf> {
    let base = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|h| PathBuf::from(h).join(".config")))?;
    let candidate = base.join("hexis/hexis.json");
    candidate.exists().then_some(candidate)
}

fn print_usage() {
    eprintln!(
        "Usage: hexis-extract [--reference <path>] [--project <dir>] [--user-config <path>] [--no-user-config] [--mode full|compact] [--max-bytes <n>] [--context-dir <dir>] [--stats] [--format markdown|json] [--output <path>]"
    );
}

fn run() -> Result<(), String> {
    let mut reference = PathBuf::from("hexis.json");
    let mut project = PathBuf::from(".");
    let mut user_config: Option<PathBuf> = None;
    let mut no_user_config = false;
    let mut mode = "full".to_string();
    let mut max_bytes: Option<usize> = None;
    let mut context_dir: Option<PathBuf> = None;
    let mut stats = false;
    let mut format = "markdown".to_string();
    let mut output: Option<PathBuf> = None;

    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--reference" => {
                reference = PathBuf::from(args.next().ok_or("Missing value for --reference")?);
            }
            "--project" => {
                project = PathBuf::from(args.next().ok_or("Missing value for --project")?);
            }
            "--user-config" => {
                user_config = Some(PathBuf::from(
                    args.next().ok_or("Missing value for --user-config")?,
                ));
            }
            "--no-user-config" => no_user_config = true,
            "--mode" => {
                mode = args.next().ok_or("Missing value for --mode")?;
                if mode != "full" && mode != "compact" {
                    return Err(format!("Unsupported mode: {mode}"));
                }
            }
            "--max-bytes" => {
                let raw = args.next().ok_or("Missing value for --max-bytes")?;
                max_bytes = Some(raw.parse::<usize>().map_err(|_| format!("Invalid --max-bytes: {raw}"))?);
            }
            "--context-dir" => {
                context_dir = Some(PathBuf::from(
                    args.next().ok_or("Missing value for --context-dir")?,
                ));
            }
            "--stats" => stats = true,
            "--format" => {
                format = args.next().ok_or("Missing value for --format")?;
                if format != "markdown" && format != "json" {
                    return Err(format!("Unsupported format: {format}"));
                }
            }
            "--output" => {
                output = Some(PathBuf::from(args.next().ok_or("Missing value for --output")?));
            }
            "-h" | "--help" => {
                print_usage();
                return Ok(());
            }
            other => return Err(format!("Unknown argument: {other}")),
        }
    }

    let resolved_user = if no_user_config {
        None
    } else {
        user_config.or_else(default_user_config)
    };

    let doc = extract(&reference, &project, resolved_user.as_deref())?;
    let markdown = if mode == "compact" {
        let budget = max_bytes.unwrap_or(DEFAULT_COMPACT_BUDGET);
        let md = render_compact_markdown(&doc, budget, ".hexis/context")?;
        if let Some(dir) = &context_dir {
            write_context_files(dir, &build_context_files(&doc))?;
        }
        md
    } else {
        let md = render_markdown(&doc);
        if let Some(limit) = max_bytes {
            if md.len() > limit {
                return Err(format!(
                    "Full output ({} UTF-8 bytes) exceeds --max-bytes ({limit})",
                    md.len()
                ));
            }
        }
        md
    };

    let rendered = if format == "json" {
        if mode == "compact" {
            let ctx_keys: Vec<String> = build_context_files(&doc).into_keys().collect();
            let compact_doc = CompactJsonDoc {
                version: &doc.version,
                profiles: &doc.profiles,
                rules: &doc.rules,
                local_guidance: &doc.local_guidance,
                library: &doc.library,
                local_artifacts: &doc.local_artifacts,
                mode: "compact",
                rendered_bytes: markdown.len(),
                context_files: ctx_keys,
            };
            format!(
                "{}\n",
                serde_json::to_string_pretty(&compact_doc).map_err(|e| e.to_string())?
            )
        } else {
            format!(
                "{}\n",
                serde_json::to_string_pretty(&doc).map_err(|e| e.to_string())?
            )
        }
    } else {
        markdown.clone()
    };

    if stats {
        eprint!("{}", format_stats(&doc, &markdown, &mode));
    }

    if let Some(path) = output {
        fs::write(&path, rendered).map_err(|e| format!("{}: {e}", path.display()))?;
    } else {
        print!("{rendered}");
    }
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("error: {err}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn repo_root() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .unwrap()
            .parent()
            .unwrap()
            .to_path_buf()
    }

    #[test]
    fn examples_project_extracts_full_and_compact() {
        let root = repo_root();
        let doc = extract(&root.join("hexis.json"), &root.join("examples/project"), None)
            .expect("extract examples/project");
        let full = render_markdown(&doc);
        assert!(full.contains("local/feature-flags"));
        let compact = render_compact_markdown(&doc, DEFAULT_COMPACT_BUDGET, ".hexis/context")
            .expect("compact fits 24 KiB");
        assert!(compact.len() <= DEFAULT_COMPACT_BUDGET);
        assert!(compact.contains("local/feature-flags"));
        assert!(compact.contains("### 6. On-demand guidance index"));
    }

    #[test]
    fn compact_fails_explicitly_on_tiny_budget() {
        let root = repo_root();
        let doc = extract(&root.join("hexis.json"), &root.join("examples/project"), None).unwrap();
        let err = render_compact_markdown(&doc, 256, ".hexis/context").unwrap_err();
        assert!(err.contains("Compact budget exceeded"));
    }

    #[test]
    fn mandatory_block_preserves_blank_line_continuations() {
        let md = "* **`[Mandatory]`** Show both states.\n\n  1. Loading\n  2. Ready\n* **`[Recommended]`** Next peer.\n";
        let blocks = extract_mandatory_blocks(md, "ui", None);
        assert_eq!(blocks.len(), 1);
        assert!(blocks[0].contains("1. Loading"));
        assert!(blocks[0].contains("2. Ready"));
        assert!(!blocks[0].contains("Next peer"));
    }

    #[test]
    fn schema_3_fixture_loads_and_extracts() {
        let root = repo_root();
        let fixture = root.join("tests/fixtures/hexis-0.3.2.json");
        if fixture.exists() {
            let r = load_reference(&fixture).expect("load schema 3 fixture");
            assert_eq!(r.schema, 3);
            assert_eq!(r.version, "0.3.2");
        }
    }
}
