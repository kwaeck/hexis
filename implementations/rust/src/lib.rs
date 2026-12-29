//! Core Hexis resolver library (Schema 3/4, full & compact modes, write-free resolution).

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

pub const MAX_BYTES: u64 = 512 * 1024;
pub const DEFAULT_COMPACT_BUDGET: usize = 24 * 1024;

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Reference {
    pub schema: u8,
    #[serde(default)]
    pub files: BTreeMap<String, String>,
    #[serde(default)]
    pub library: BTreeMap<String, RawLibraryEntry>,
    #[serde(default)]
    pub profile_order: BTreeMap<String, Vec<String>>,
    #[serde(default)]
    pub checks: Vec<serde_json::Value>,
    pub version: String,
    pub profiles: BTreeMap<String, BTreeMap<String, String>>,
}

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct Layer {
    pub version: Option<String>,
    pub profiles: Option<Vec<String>>,
    pub library: Option<Vec<String>>,
    pub rules: BTreeMap<String, String>,
}

#[derive(Clone, Debug, Deserialize)]
struct Manifest {
    version: String,
    #[serde(default)]
    layers: Vec<ManifestLayer>,
    #[serde(default)]
    bundles: Vec<ManifestBundleRef>,
}

#[derive(Clone, Debug, Deserialize)]
struct ManifestLayer {
    id: String,
    #[serde(default = "default_order")]
    order: i32,
}

fn default_order() -> i32 {
    99
}

#[derive(Clone, Debug, Deserialize)]
struct ManifestBundleRef {
    id: String,
    path: String,
}

#[derive(Clone, Debug, Deserialize)]
pub struct BundleMeta {
    pub id: String,
    #[serde(default)]
    pub layer: String,
    #[serde(default)]
    pub requires: Vec<String>,
    #[serde(default)]
    pub conflicts_with: Vec<String>,
    #[serde(default)]
    pub compatible_languages: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct BundleEntry {
    pub meta: BundleMeta,
    pub rel_path: String,
    pub manifest_index: usize,
    pub layer_order: i32,
}

#[derive(Clone, Debug)]
pub struct Registry {
    pub bundles: BTreeMap<String, BundleEntry>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct RawLibraryEntry {
    #[serde(default)]
    pub capability: String,
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub approved_package_or_implementation: String,
    #[serde(default)]
    pub reference_example: String,
    #[serde(default)]
    pub rules: Vec<String>,
    #[serde(default)]
    pub verification: String,
    #[serde(default)]
    pub exceptions: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct LibraryEntry {
    pub id: String,
    pub source: String,
    pub capability: String,
    pub status: String,
    pub approved_package_or_implementation: String,
    pub reference_example: String,
    pub rules: Vec<String>,
    pub verification: String,
    pub exceptions: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct OrderedRule {
    pub key: String,
    pub short_key: String,
    pub source: String,
    pub text: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct DropInFile {
    pub name: String,
    pub text: String,
    #[serde(skip_serializing)]
    pub source: String,
}

#[derive(Clone, Debug, Default)]
pub struct Provenance {
    pub schema: u8,
    pub version: String,
    pub requested_profiles: Vec<String>,
    pub resolved_profiles: Vec<String>,
    pub pinned_version: Option<String>,
    pub pinned_source: Option<String>,
    pub profiles_source: String,
    pub library_selectors: Vec<String>,
    pub library_selectors_source: String,
    pub user_config_path: Option<PathBuf>,
    pub project_config_path: Option<PathBuf>,
    pub overridden_rule_keys: Vec<String>,
    pub overridden_library_ids: Vec<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct ExtractedDoc {
    pub version: String,
    pub profiles: Vec<String>,
    pub rules: Vec<OrderedRule>,
    pub local_guidance: Vec<DropInFile>,
    pub library: Vec<LibraryEntry>,
    pub local_artifacts: Vec<DropInFile>,
    #[serde(skip_serializing)]
    pub bundle_artifacts: BTreeMap<String, BTreeMap<String, String>>,
    #[serde(skip_serializing)]
    pub provenance: Provenance,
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

/// Explicit resolution inputs. All filesystem access is read-only; no environment
/// variables are consulted by the library.
#[derive(Clone, Debug, Default)]
pub struct ResolveOptions<'a> {
    /// Optional project directory (used to read `.hexis.json` unless `project_layer` is provided,
    /// and `.hexis/` library/drop-in overlays).
    pub project_dir: Option<&'a Path>,
    /// Optional explicit project layer. When `Some`, supersedes reading `<project_dir>/.hexis.json`.
    pub project_layer: Option<Layer>,
    /// Optional explicit project extension directory. Defaults to `<project_dir>/.hexis` when `project_dir` is `Some`.
    pub project_ext_dir: Option<&'a Path>,
    /// Optional personal/user config file path (used to read the personal layer unless `user_layer` is provided,
    /// and whose parent directory supplies personal `library/`, `development-guidance.d/`, `artifacts.d/` unless `user_ext_dir` is set).
    pub user_config_path: Option<&'a Path>,
    /// Optional explicit personal/user layer. When `Some`, supersedes reading `user_config_path`.
    pub user_layer: Option<Layer>,
    /// Optional explicit personal extension directory. Defaults to `user_config_path.parent()`.
    pub user_ext_dir: Option<&'a Path>,
}

pub fn valid_ident(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 80
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

pub fn valid_lib_id(s: &str) -> bool {
    s.split_once('/')
        .is_some_and(|(g, slug)| valid_ident(g) && valid_ident(slug))
}

pub fn valid_selector(s: &str) -> bool {
    let pat = s.strip_prefix('!').unwrap_or(s);
    pat.split_once('/')
        .is_some_and(|(g, slug)| valid_ident(g) && (slug == "*" || valid_ident(slug)))
}

pub fn valid_version(v: &str) -> bool {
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

fn validate_reference(r: Reference) -> Result<Reference, String> {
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

pub fn load_reference_bytes(bytes: &[u8]) -> Result<Reference, String> {
    if bytes.len() as u64 > MAX_BYTES {
        return Err(format!("Reference exceeds {MAX_BYTES} bytes"));
    }
    let raw = std::str::from_utf8(bytes).map_err(|e| format!("reference: {e}"))?;
    let r: Reference = serde_json::from_str(raw).map_err(|e| format!("reference: {e}"))?;
    validate_reference(r)
}

pub fn load_reference_file(path: &Path) -> Result<Reference, String> {
    let raw = read_bounded(path)?;
    let r: Reference = serde_json::from_str(&raw).map_err(|e| format!("{}: {e}", path.display()))?;
    validate_reference(r)
}

pub fn load_registry(r: &Reference) -> Result<Registry, String> {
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

pub fn load_layer_file(path: Option<&Path>) -> Result<Layer, String> {
    let Some(p) = path else {
        return Ok(Layer::default());
    };
    if !p.exists() {
        return Ok(Layer::default());
    }
    let raw = read_bounded(p)?;
    serde_json::from_str(&raw).map_err(|e| format!("{}: {e}", p.display()))
}

pub fn load_layer_bytes(bytes: &[u8]) -> Result<Layer, String> {
    if bytes.len() as u64 > MAX_BYTES {
        return Err(format!("Layer exceeds {MAX_BYTES} bytes"));
    }
    let raw = std::str::from_utf8(bytes).map_err(|e| format!("layer: {e}"))?;
    serde_json::from_str(raw).map_err(|e| format!("layer: {e}"))
}

pub fn resolve_bundles(reg: &Registry, profiles: &[String]) -> Result<Vec<String>, String> {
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

pub fn select_library(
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

fn collect_dropins(
    dirs: &[(&str, PathBuf)],
    exts: &[&str],
) -> Result<Vec<(String, String, PathBuf)>, String> {
    let mut found = Vec::new();
    for (source, dir) in dirs {
        if !dir.is_dir() {
            continue;
        }
        let mut entries: Vec<(String, String, PathBuf)> = Vec::new();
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
                    entries.push(((*source).to_string(), name, path));
                }
            }
        }
        entries.sort_by(|a, b| a.1.cmp(&b.1));
        found.extend(entries);
    }
    Ok(found)
}

pub fn extract_from_reference(
    r: &Reference,
    opts: &ResolveOptions<'_>,
) -> Result<ExtractedDoc, String> {
    let user_layer = match &opts.user_layer {
        Some(layer) => layer.clone(),
        None => load_layer_file(opts.user_config_path)?,
    };

    let project_config_path = opts
        .project_dir
        .map(|d| d.join(".hexis.json"))
        .filter(|p| p.exists());

    let project_layer = match &opts.project_layer {
        Some(layer) => layer.clone(),
        None => {
            if let Some(dir) = opts.project_dir {
                let p = dir.join(".hexis.json");
                load_layer_file(Some(&p))?
            } else {
                Layer::default()
            }
        }
    };

    let (pinned, pinned_source) = match (
        project_layer.version.as_deref(),
        user_layer.version.as_deref(),
    ) {
        (Some(v), _) => (Some(v), Some("project".to_string())),
        (None, Some(v)) => (Some(v), Some("user".to_string())),
        (None, None) => (None, None),
    };
    if let Some(v) = pinned {
        if v != r.version {
            return Err(format!(
                "Pinned Hexis version {v} does not match reference {}",
                r.version
            ));
        }
    }

    let (raw_profiles, profiles_source) = match (project_layer.profiles, user_layer.profiles) {
        (Some(p), _) => (p, "project".to_string()),
        (None, Some(p)) => (p, "user".to_string()),
        (None, None) => (vec!["general".into()], "default".to_string()),
    };
    if raw_profiles.is_empty() {
        return Err("Choose at least one Hexis profile".into());
    }
    let unique: BTreeSet<&String> = raw_profiles.iter().collect();
    if unique.len() != raw_profiles.len() {
        return Err("Duplicate profile in selection".into());
    }

    let registry = load_registry(r)?;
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
    let mut overridden_rule_keys = Vec::new();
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
            if *source != "reference" {
                overridden_rule_keys.push(full_key.clone());
            }
            ordered_rules.push(OrderedRule {
                key: full_key,
                short_key: k.clone(),
                source: (*source).to_string(),
                text: text.clone(),
            });
        }
    }

    let user_ext_dir = opts
        .user_ext_dir
        .map(Path::to_path_buf)
        .or_else(|| opts.user_config_path.and_then(|p| p.parent().map(Path::to_path_buf)));
    let project_ext_dir = opts
        .project_ext_dir
        .map(Path::to_path_buf)
        .or_else(|| opts.project_dir.map(|d| d.join(".hexis")));

    let mut pool: BTreeMap<String, LibraryEntry> = r
        .library
        .iter()
        .map(|(id, raw)| (id.clone(), normalize_entry(id.clone(), raw.clone(), "reference")))
        .collect();
    if let Some(u) = &user_ext_dir {
        overlay_library_dir(&mut pool, &u.join("library"), "user")?;
    }
    if let Some(p) = &project_ext_dir {
        overlay_library_dir(&mut pool, &p.join("library"), "project")?;
    }

    let (library_selectors, library_selectors_source) =
        match (project_layer.library, user_layer.library) {
            (Some(s), _) => (s, "project".to_string()),
            (None, Some(s)) => (s, "user".to_string()),
            (None, None) => (Vec::new(), "default".to_string()),
        };
    let library = select_library(&pool, &library_selectors)?;
    let overridden_library_ids = library
        .iter()
        .filter(|e| e.source != "reference")
        .map(|e| e.id.clone())
        .collect();

    let mut guidance_dirs: Vec<(&str, PathBuf)> = Vec::new();
    if let Some(u) = &user_ext_dir {
        guidance_dirs.push(("user", u.join("development-guidance.d")));
    }
    if let Some(p) = &project_ext_dir {
        guidance_dirs.push(("project", p.join("development-guidance.d")));
    }
    let mut local_guidance = Vec::new();
    for (source, name, p) in collect_dropins(&guidance_dirs, &[".md"])? {
        local_guidance.push(DropInFile {
            name,
            text: read_bounded(&p)?.trim().to_string(),
            source,
        });
    }

    let mut artifact_dirs: Vec<(&str, PathBuf)> = Vec::new();
    if let Some(u) = &user_ext_dir {
        artifact_dirs.push(("user", u.join("artifacts.d")));
    }
    if let Some(p) = &project_ext_dir {
        artifact_dirs.push(("project", p.join("artifacts.d")));
    }
    let mut local_artifacts = Vec::new();
    for (source, name, p) in collect_dropins(&artifact_dirs, &[".md", ".yml", ".yaml", ".txt"])? {
        local_artifacts.push(DropInFile {
            name,
            text: read_bounded(&p)?.trim().to_string(),
            source,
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

    let provenance = Provenance {
        schema: r.schema,
        version: r.version.clone(),
        requested_profiles: raw_profiles,
        resolved_profiles: profiles.clone(),
        pinned_version: pinned.map(str::to_string),
        pinned_source,
        profiles_source,
        library_selectors,
        library_selectors_source,
        user_config_path: opts.user_config_path.map(Path::to_path_buf),
        project_config_path,
        overridden_rule_keys,
        overridden_library_ids,
    };

    Ok(ExtractedDoc {
        version: r.version.clone(),
        profiles,
        rules: ordered_rules,
        local_guidance,
        library,
        local_artifacts,
        bundle_artifacts,
        provenance,
    })
}

pub fn extract_from_bytes(
    reference_bytes: &[u8],
    opts: &ResolveOptions<'_>,
) -> Result<ExtractedDoc, String> {
    let r = load_reference_bytes(reference_bytes)?;
    extract_from_reference(&r, opts)
}

pub fn extract_from_paths(
    reference_path: &Path,
    project_dir: &Path,
    user_config_path: Option<&Path>,
) -> Result<ExtractedDoc, String> {
    let r = load_reference_file(reference_path)?;
    let opts = ResolveOptions {
        project_dir: Some(project_dir),
        user_config_path,
        ..ResolveOptions::default()
    };
    extract_from_reference(&r, &opts)
}

pub fn render_markdown(doc: &ExtractedDoc) -> String {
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

fn rebase_bundle_artifact_links(
    text: &str,
    profile: &str,
    context_rel_prefix: Option<&str>,
) -> String {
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

pub fn extract_mandatory_blocks(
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

pub fn build_context_files(doc: &ExtractedDoc) -> BTreeMap<String, String> {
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

pub fn render_compact_markdown(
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

    let mandatory_total =
        header.len() + sec1.len() + sec2.len() + sec3.len() + sec4.len() + sec6.len();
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

pub fn render_json(doc: &ExtractedDoc) -> Result<String, String> {
    serde_json::to_string_pretty(doc)
        .map(|s| format!("{s}\n"))
        .map_err(|e| e.to_string())
}

pub fn render_compact_json(
    doc: &ExtractedDoc,
    rendered_markdown_bytes: usize,
) -> Result<String, String> {
    let ctx_keys: Vec<String> = build_context_files(doc).into_keys().collect();
    let compact_doc = CompactJsonDoc {
        version: &doc.version,
        profiles: &doc.profiles,
        rules: &doc.rules,
        local_guidance: &doc.local_guidance,
        library: &doc.library,
        local_artifacts: &doc.local_artifacts,
        mode: "compact",
        rendered_bytes: rendered_markdown_bytes,
        context_files: ctx_keys,
    };
    serde_json::to_string_pretty(&compact_doc)
        .map(|s| format!("{s}\n"))
        .map_err(|e| e.to_string())
}

pub fn format_stats(doc: &ExtractedDoc, rendered: &str, mode: &str) -> String {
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
        let doc = extract_from_paths(&root.join("hexis.json"), &root.join("examples/project"), None)
            .expect("extract examples/project");
        assert_eq!(doc.provenance.schema, 4);
        assert_eq!(doc.provenance.version, "0.4.0");
        assert_eq!(doc.provenance.profiles_source, "project");
        let full = render_markdown(&doc);
        assert!(full.contains("local/feature-flags"));
        let compact = render_compact_markdown(&doc, DEFAULT_COMPACT_BUDGET, ".hexis/context")
            .expect("compact fits 24 KiB");
        assert!(compact.len() <= DEFAULT_COMPACT_BUDGET);
        assert!(compact.contains("local/feature-flags"));
        assert!(compact.contains("### 6. On-demand guidance index"));
    }

    #[test]
    fn bytes_and_explicit_layers_match_path_extraction() {
        let root = repo_root();
        let ref_bytes = fs::read(root.join("hexis.json")).unwrap();
        let from_paths =
            extract_from_paths(&root.join("hexis.json"), &root.join("examples/project"), None)
                .unwrap();
        let project_dir = root.join("examples/project");
        let opts = ResolveOptions {
            project_dir: Some(&project_dir),
            ..ResolveOptions::default()
        };
        let from_bytes = extract_from_bytes(&ref_bytes, &opts).unwrap();
        assert_eq!(render_markdown(&from_paths), render_markdown(&from_bytes));
        assert_eq!(build_context_files(&from_paths), build_context_files(&from_bytes));
    }

    #[test]
    fn compact_fails_explicitly_on_tiny_budget() {
        let root = repo_root();
        let doc = extract_from_paths(&root.join("hexis.json"), &root.join("examples/project"), None)
            .unwrap();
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
            let r = load_reference_file(&fixture).expect("load schema 3 fixture");
            assert_eq!(r.schema, 3);
            assert_eq!(r.version, "0.3.2");
        }
    }
}
