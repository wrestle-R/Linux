"""Verify the installed drawer can wake after idle and OCR exits without an image."""
from pathlib import Path
import shutil
import subprocess
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    shell = Path(tmp)/'ii'
    shutil.copytree(Path.home()/'.config/quickshell/ii',shell)
    dirs = shell/'modules/common/Directories.qml'
    dirs.write_text(dirs.read_text().split('// Cleanup on init')[0]+'}\n')
    widget = shell/'modules/ii/overview/SearchWidget.qml'
    widget.write_text(widget.read_text().replace('    id: root',
        '    id: root\n    readonly property bool loaded: !!apps.item',1).replace('interval: 60000','interval: 500'))
    worker = shell/'modules/ii/regionSelector/OcrPreload.qml'
    worker.write_text(worker.read_text().replace('onExited: {','onExited: code => { console.log("OCR_EXIT",code);'))
    (shell/'shell.qml').write_text('''//@ pragma UseQApplication
import QtQuick
import Quickshell
import qs
import qs.modules.common
import qs.modules.ii.overview
import qs.modules.ii.regionSelector
ShellRoot {
    Component.onCompleted: {
        Config.blockWrites = true;
        GlobalStates.overviewOpen = true;
        preload.prepare();
    }
    OcrPreload { id: preload; launcher: Quickshell.env("HOME") + "/.config/hypr/custom/scripts/screen-ocr" }
    Item { width: 900; height: 800; SearchWidget { id: search } }
    Timer {
        interval: 1000; running: true; repeat: true
        property int step: 0
        onTriggered: {
            if (++step === 1) {
                if (!search.loaded) throw Error("missing initial drawer");
                GlobalStates.overviewOpen = false;
            } else if (step === 2) {
                if (search.loaded) throw Error("drawer still loaded");
                GlobalStates.overviewOpen = true;
            } else if (step === 3) {
                if (!search.loaded) throw Error("drawer did not return");
                console.log("DRAWER_RESTORED");
            } else if (step === 10) {
                if (preload.armed || preload.submit([])) throw Error("worker still armed");
                Qt.quit();
            }
        }
    }
}''')
    run = subprocess.run(['qs','-p',str(shell)],capture_output=True,text=True,timeout=22)
    logs = run.stdout+run.stderr
    assert 'DRAWER_RESTORED' in logs and 'OCR_EXIT 0' in logs and 'Error:' not in logs,logs[-1800:]
    print('Drawer unloaded and reopened. Idle OCR worker exited cleanly.')
