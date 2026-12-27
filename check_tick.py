"""Compare Task-tick storage in two trusted copies of desktop/src-tauri/src/main.rs.

Run with Python 3 on Linux and the desktop app's Rust crates cached locally.
The replay uses a fresh account database and private sidebar directory per trial.
"""
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile

MANIFEST = """
[package]
name = "tick-replay"
version = "0.1.0"
edition = "2021"

[dependencies]
rusqlite = { version = "=0.37.0", features = ["bundled"] }
serde_json = "=1.0.154"
"""

HEADER = """
use rusqlite::{params, Connection};
use serde_json::{json, Value};
use std::{path::PathBuf, sync::Mutex};
struct Store {
    active: Mutex<Option<String>>,
    db: Mutex<Connection>,
}
type State<'a, T> = &'a T;
"""


def module(name, source):
    # Exercise the command body and real marker code without starting a webview.
    code = [f"mod {name} {{ use super::*;"]
    for start, end in [
        ("fn empty()", "#[tauri::command]"),
        ("fn read_active(", "#[tauri::command]"),
        ("fn save_state(", "trait Notifications"),
        ("fn socket_path()", "fn ipc("),
        ("fn sidebar_changed()", "// Keep one idle connection"),
    ]:
        i = source.index(start)
        part = source[i:source.index(end, i)]
        if start in ("fn save_state(", "fn read_active("):
            part = "pub " + part
        code.append(part)
    return "\n".join(code) + "}\n"


REPLAY = """
fn counter(path: &str, key: &str) -> u64 {
    std::fs::read_to_string(path).unwrap().lines()
        .find_map(|line| line.strip_prefix(key)).unwrap()
        .split_whitespace().next().unwrap().parse().unwrap()
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let old = args[1] == "before";
    let edit = args[2] == "edit";
    let size: usize = args[3].parse().unwrap();
    let rounds = 20000 / size;
    let read = if old { before::read_active } else { after::read_active };
    let write = if old { before::save_state } else { after::save_state };
    let root = std::env::current_dir().unwrap();
    assert_eq!(PathBuf::from(std::env::var_os("XDG_RUNTIME_DIR").unwrap()), root);
    let marker = root.join("tick-and-done.changed");
    let db = Connection::open("tmp.db").unwrap();
    db.execute_batch("PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
        CREATE TABLE accounts(id TEXT PRIMARY KEY,value TEXT NOT NULL);").unwrap();
    let store = Store {active: Mutex::new(Some("sample".into())), db: Mutex::new(db)};
    let items: Vec<_> = (0..size).map(|i| json!({
        "id":format!("t-{i}"),"title":"Example","done":false,
        "position":i,"kind":"todo","notes":"X".repeat(60)
    })).collect();
    let state = json!({"items":items,"outbox":[],"history":[],"confirmedItems":items,"cursor":3});
    drop(items);
    write("sample".into(), state, &store).unwrap();
    assert_eq!(std::fs::read(&marker).unwrap(), b"changed");
    std::fs::remove_file(&marker).unwrap();
    let mut count = 0;
    let start = counter("/proc/self/io", "wchar:");
    for i in 0..rounds {
        // One initial read, then a checkpoint and, in the older UI, a final save.
        drop(read(&store, "sample").unwrap());
        for _ in 0..(if old { 2 } else { 1 }) {
            let mut state = read(&store, "sample").unwrap();
            if edit {
                state["items"][0]["title"] = json!(format!("Edit {i}"));
                state["confirmedItems"][0]["title"] = json!(format!("Edit {i}"));
                state["cursor"] = json!(4+i);
            }
            write("sample".into(), state, &store).unwrap();
            assert_eq!(marker.exists(), old || edit);
            if marker.exists() {
                assert_eq!(std::fs::read(&marker).unwrap(), b"changed");
                std::fs::remove_file(&marker).unwrap();
                count += 1;
            }
        }
    }
    let bytes = counter("/proc/self/io", "wchar:") - start;
    let peak = counter("/proc/self/status", "VmHWM:");
    let mut result = read(&store, "sample").unwrap();
    assert_eq!(result["_version"], count+1);
    assert_eq!(store.db.lock().unwrap().total_changes(), count+1);
    let mut stale = result.clone();
    stale["_version"] = json!(0);
    assert!(write("sample".into(), stale, &store).unwrap_err().contains("Concurrent update"));
    *store.active.lock().unwrap() = Some("another".into());
    assert!(write("sample".into(), result.clone(), &store).unwrap_err().contains("Account changed"));
    assert!(!marker.exists());
    result.as_object_mut().unwrap().remove("_version");
    println!("{}", json!([count,bytes,peak,result]));
}
"""


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def compare(exe, size, mode):
    runs = {"before": [], "after": []}
    for trial in range(7):
        results = []
        for name in (reversed(runs) if trial % 2 else runs):
            with tempfile.TemporaryDirectory() as folder:
                start = cpu()
                output = subprocess.check_output(
                    [exe, name, mode, str(size)], cwd=folder,
                    env=dict(os.environ, XDG_RUNTIME_DIR=str(Path(folder).resolve())),
                )
                elapsed = (cpu() - start) * 1000
                count, written, peak, data = json.loads(output)
                runs[name].append((elapsed, count, written, peak))
                results.append(data)
        assert results[0] == results[1]
    for name, rows in runs.items():
        print(size, mode, name, *(round(statistics.median(col), 2) for col in zip(*rows)), flush=True)


def main(before, after):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "src").mkdir()
        (root / "Cargo.toml").write_text(MANIFEST)
        (root / "src/main.rs").write_text(
            HEADER + module("before", Path(before).read_text())
            + module("after", Path(after).read_text()) + REPLAY
        )
        target = Path(os.environ.get("CARGO_TARGET_DIR", root / "target")).resolve()
        subprocess.run(["cargo", "build", "--release", "--offline", "--target-dir", target],
                       cwd=root, check=True)
        print("items mode version cpu_ms markers wchar peak_RSS_KiB")
        for size in (100, 1000):
            for mode in ("quiet", "edit"):
                compare(target / "release/tick-replay", size, mode)


if __name__ == "__main__":
    main(*sys.argv[1:])
