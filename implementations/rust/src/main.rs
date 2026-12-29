//! Standalone Hexis LLM instruction extractor CLI (backed by `hexis-core`).

use hexis_core::{
    build_context_files, extract_from_paths, format_stats, render_compact_json,
    render_compact_markdown, render_json, render_markdown, DEFAULT_COMPACT_BUDGET,
};
use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

fn write_context_files(
    context_dir: &Path,
    ctx_files: &BTreeMap<String, String>,
) -> Result<(), String> {
    for (rel, content) in ctx_files {
        let dest = context_dir.join(rel);
        if let Some(parent) = dest.parent() {
            fs::create_dir_all(parent).map_err(|e| format!("{}: {e}", parent.display()))?;
        }
        fs::write(&dest, content).map_err(|e| format!("{}: {e}", dest.display()))?;
    }
    Ok(())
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
                max_bytes = Some(
                    raw.parse::<usize>()
                        .map_err(|_| format!("Invalid --max-bytes: {raw}"))?,
                );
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

    let doc = extract_from_paths(&reference, &project, resolved_user.as_deref())?;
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
            render_compact_json(&doc, markdown.len())?
        } else {
            render_json(&doc)?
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
