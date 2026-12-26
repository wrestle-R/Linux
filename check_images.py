"""Compare the cost of decorative images and check placeholder lifetimes."""
from pathlib import Path
import subprocess, tempfile, shutil
base=Path(__file__).resolve().parent
for label in ('before','after','after','before'):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)/'ii'
        shutil.copytree(Path.home()/'.config/quickshell/ii',root)
        f=root/'modules/common/Directories.qml'
        f.write_text(f.read_text().split('// Cleanup on init')[0]+'}\n')
        path=Path('modules/common/widgets/StyledImage.qml')
        (root/path).write_bytes((base/'shell'/path).read_bytes() if label=='after' else
            subprocess.check_output(['git','show','d0b4ad3:shell/'+str(path)],cwd=base))
        (root/'shell.qml').write_text('''//@ pragma UseQApplication
import QtQuick
import Quickshell
import qs.modules.common
import qs.modules.common.widgets
ShellRoot {
    Component.onCompleted: Config.blockWrites = true
    Item {
        StyledImage { id: sample; width: 48; height: 48; showPlaceholder: true; placeholderState: "loading" }
        Repeater { id: rows; model: 500; delegate: StyledImage { width: 48; height: 48 } }
    }
    Timer {
        interval: 1000; running: true
        onTriggered: {
            if (rows.count !== 500 || sample.children[0].item?.status === Image.Error) throw Error("image");
            sample.showPlaceholder = false;
            gc();
            console.log("IMAGES_READY",sample.children[0].item ? "retained" : "clear");
        }
    }
    Timer { interval: 3500; running: true; onTriggered: Qt.quit() }
}''')
        with subprocess.Popen(['qs','-p',str(root)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) as proc:
            try:
                for line in proc.stdout:
                    if 'Error:' in line: raise RuntimeError(line)
                    if 'IMAGES_READY' in line:
                        mem=Path(f'/proc/{proc.pid}/smaps_rollup').read_text()
                        assert 'clear' in line
                        print(label,next(s for s in mem.splitlines() if s.startswith('Pss_Anon:')),flush=True)
                        break
                else: raise RuntimeError('missing image marker')
            finally:
                proc.terminate()
