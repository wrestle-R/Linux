"""Replay distinct search terms in Qt and verify retention and repeatability."""
from pathlib import Path
import subprocess
import tempfile

base = Path(__file__).resolve().parent
js = Path('shell/modules/common/functions/fuzzysort.js')
for label in ['before','after','after','before']:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = (base/js).read_text() if label=='after' else subprocess.check_output(
            ['git','show','17e83c1:'+str(js)],cwd=base,text=True)
        (root/'match.js').write_text(source+'\nfunction size() { return preparedSearchCache.size }\n')
        (root/'shell.qml').write_text('''import QtQuick
import Quickshell
import "match.js" as Match
ShellRoot {
    Component.onCompleted: {
        const rows = ["Firefox", "Files", "Terminal"].map(x => Match.prepare(x));
        const result = () => Match.go("fi",rows).map(r => r.target).join(",");
        const initial = result();
        for (let i=0; i<10000; ++i) Match.go("new search "+i, rows);
        if (!initial || result() !== initial) throw Error("changed ranking");
        gc();
        console.log("COUNT",Match.size());
    }
    Timer { interval: 5000; running: true; onTriggered: Qt.quit() }
}''')
        with subprocess.Popen(['qs','-p',tmp],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) as proc:
            try:
                for line in proc.stdout:
                    if 'COUNT ' in line:
                        count = int(line.split('COUNT ')[1])
                        mem=Path(f'/proc/{proc.pid}/smaps_rollup').read_text()
                        print(label,count,next(s for s in mem.splitlines() if s.startswith('Pss_Anon:')),flush=True)
                        assert count <= 128 if label=='after' else count >= 10000
                        break
                else: raise RuntimeError('missing cache count')
            finally:
                proc.terminate()
