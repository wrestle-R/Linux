"""Compare app discovery, seven visible rows and complete search results in isolated shells."""
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
BASELINE = "99a7e15"
REPLAY = """//@ pragma UseQApplication
import QtQuick
import Quickshell
import qs.services
import qs.modules.common
ShellRoot {
    id: root
    property int updates: 0
    Connections {
        target: AppSearch
        function onListChanged() { root.updates++; }
    }
    Component.onCompleted: Config.blockWrites = true
    Timer {
        interval: 700; running: true; repeat: true
        onTriggered: {
            if (AppSearch.list.length < 80) return;
            stop();
            const queries = ["e","ed","edi","edit","edi","ed","e","",">ls","=4","?test",""];
            const cold = [], warm = [];
            function visible(term) {
                LauncherSearch.query = term;
                const rows = LauncherSearch.results;
                for (let i = 0; i < Math.min(7, rows.length); i++) {
                    const row = LauncherSearch.resultAt(rows, i);
                    if (typeof row.name !== "string" || typeof row.execute !== "function") throw Error("Invalid row");
                }
            }
            for (let n = 0; n < 7; n++) {
                let start = Date.now();
                for (let i = 0; i < 5; i++) {
                    LauncherSearch.appRows.clear();
                    visible("e");
                    LauncherSearch.query = "";
                }
                cold.push((Date.now() - start) / 5);
                start = Date.now();
                for (let i = 0; i < 5; i++) for (const term of queries) visible(term);
                warm.push((Date.now() - start) / 5);
            }
            LauncherSearch.appRows.clear();
            visible("e");
            const built = LauncherSearch.appRows.size;
            const output = queries.map(term => {
                LauncherSearch.query = term;
                const rows = LauncherSearch.results;
                return rows.map((_, index) => {
                    const r = LauncherSearch.resultAt(rows, index);
                    return [r.id, r.name, r.type, r.verb, r.iconName, r.actions?.map(a => a.name)];
                });
            });
            console.log("REPLAY", JSON.stringify([root.updates, built, cold, warm, Qt.md5(JSON.stringify(output))]));
            Qt.quit();
        }
    }
}
"""


def replay(home, label):
    shell = home / "ii"
    shutil.copytree(Path.home() / ".config/quickshell/ii", shell)
    dirs = shell / "modules/common/Directories.qml"
    dirs.write_text(dirs.read_text().split("// Cleanup on init")[0] + "}\n")
    for service in ("LauncherSearch", "AppSearch"):
        path = Path("services") / (service + ".qml")
        (shell / path).write_bytes((BASE / "shell" / path).read_bytes() if label == "after" else
                                   subprocess.check_output(["git", "show", f"{BASELINE}:shell/{path}"], cwd=BASE))
    # Tied scores depend on app discovery order, which differs between processes.
    apps = shell / "services/AppSearch.qml"
    apps.write_text(apps.read_text().replace("list: Array.from(byId.values())",
                    "list: Array.from(byId.values()).sort((a,b)=>a.id.localeCompare(b.id))"))
    (shell / "shell.qml").write_text(REPLAY)
    env = dict(os.environ, HOME=str(home), XDG_DATA_DIRS=str(home / "empty"),
               DBUS_SESSION_BUS_ADDRESS=f"unix:path={home}/unused")
    if env.get("WAYLAND_DISPLAY"):
        env["WAYLAND_DISPLAY"] = os.path.join(env["XDG_RUNTIME_DIR"], env["WAYLAND_DISPLAY"])
    for name in ("config", "state", "cache", "data"):
        (home / name).mkdir(mode=0o700)
        env[f"XDG_{name.upper()}_HOME"] = str(home / name)
    (home / "empty").mkdir()
    (home / "runtime").mkdir(mode=0o700)
    env["XDG_RUNTIME_DIR"] = str(home / "runtime")
    desktop = home / "data/applications"
    desktop.mkdir()
    for i in range(80):
        (desktop / f"editor-{i}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Editor {i}\nExec=/usr/bin/true\n"
            "Icon=utilities-terminal\nActions=New;\n\n[Desktop Action New]\nName=New\nExec=/usr/bin/true\n")
    proc = subprocess.run(["qs", "-p", str(shell)], env=env, text=True, capture_output=True, timeout=35)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and "REPLAY " in log and "Error:" not in log, log[-1500:]
    return json.loads(log.split("REPLAY ")[1].splitlines()[0])


if __name__ == "__main__":
    expected = None
    for label in ("before", "after", "after", "before"):
        with tempfile.TemporaryDirectory() as temp:
            updates, built, cold, warm, digest = replay(Path(temp), label)
        expected = expected or digest
        assert digest == expected, (digest, expected)
        print(label, "list changes", updates, "rows built", built, "cold ms", statistics.median(cold),
              "sequence ms", statistics.median(warm), digest, flush=True)
