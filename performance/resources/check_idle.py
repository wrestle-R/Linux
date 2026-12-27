"""Replay the same synthetic searches and measure settled Quickshell PSS."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

base = Path(__file__).resolve().parent
for version in ['before', 'after', 'after', 'before']:
    with tempfile.TemporaryDirectory() as tmp:
        shell = Path(tmp)/'ii'
        shutil.copytree(Path.home()/'.config/quickshell/ii', shell)
        for f in (base/'shell').rglob('*'):
            if not f.is_file(): continue
            dst = shell/f.relative_to(base/'shell')
            if version == 'before':
                dst.write_bytes(subprocess.check_output(['git','show',('17e83c1:' if f.suffix == '.js' else 'd4790dd:')+str(f.relative_to(base))],cwd=base))
            else:
                shutil.copy2(f, dst)
        for service in ('Cliphist', 'Emojis', 'LauncherSearch'):
            f = shell/'services'/(service+'.qml')
            f.write_text(f.read_text().replace('interval: 30000', 'interval: 500'))
        f = shell/'modules/common/Directories.qml'
        f.write_text(f.read_text().split('// Cleanup on init')[0]+'}\n')
        (shell/'shell.qml').write_text('''//@ pragma UseQApplication
import QtQuick
import Quickshell
import qs
import qs.services
import qs.modules.common
ShellRoot {
    Component.onCompleted: {
        Config.blockWrites = true;
        Emojis.load();
        GlobalStates.overviewOpen = true;
        Cliphist.entries = Array.from({length: 750}, (_, i) => i+"\\t"+("sample row "+i+" ").repeat(12));
        LauncherSearch.query = "e";
    }
    Timer {
        interval: 800; running: true
        onTriggered: {
            if (!Emojis.fuzzyQuery("face").length || Cliphist.fuzzyQuery("sample").length !== 750) throw Error("index");
            console.log("warm",LauncherSearch.appRows.size,ResourceUsage.memoryTotal,SystemInfo.windowingSystem);
            LauncherSearch.query = "";
            GlobalStates.overviewOpen = false;
            settle.start();
        }
    }
    Timer {
        id: settle; interval: 1100
        onTriggered: {
            gc();
            console.log("settled",LauncherSearch.appRows.size);
        }
    }
    Timer {
        interval: 3100; running: true
        onTriggered: {
            if (!Emojis.fuzzyQuery("face").length || Cliphist.fuzzyQuery("sample").length !== 750) throw Error("rebuild");
            console.log("rebuilt");
            Qt.quit();
        }
    }
}''')
        with subprocess.Popen(['qs','-p',str(shell)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) as proc:
            time.sleep(2.65)
            mem=Path(f'/proc/{proc.pid}/smaps_rollup').read_text()
            logs=proc.communicate(timeout=6)[0]
            assert 'settled' in logs and 'rebuilt' in logs and 'Error:' not in logs, logs[-1800:]
            if version=='after': assert 'settled 0' in logs,logs[-1000:]
            print(version,next(line for line in mem.splitlines() if line.startswith('Pss:')),
                  [line for line in logs.splitlines() if 'warm ' in line or 'settled ' in line],flush=True)
