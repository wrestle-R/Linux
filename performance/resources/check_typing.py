"""Replay a typing/backspace sequence against both launcher revisions."""
from pathlib import Path
import tempfile, subprocess, shutil, statistics, json
base = Path(__file__).resolve().parent
for label in ('before','after','after','before'):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)/'ii'
        shutil.copytree(Path.home()/'.config/quickshell/ii', root)
        f=root/'modules/common/Directories.qml'
        f.write_text(f.read_text().split('// Cleanup on init')[0]+'}\n')
        for service in ['LauncherSearch','AppSearch']:
            path=Path('services')/(service+'.qml')
            (root/path).write_bytes((base/'shell'/path).read_bytes() if label=='after' else
                subprocess.check_output(['git','show','d0b4ad3:shell/'+str(path)], cwd=base))
        (root/'shell.qml').write_text('''//@ pragma UseQApplication
import QtQuick
import Quickshell
import qs.services
import qs.modules.common
ShellRoot {
    Component.onCompleted: Config.blockWrites = true
    Timer {
        interval: 700; running: true
        onTriggered: {
            const queries = ["e","ed","edi","edit","edi","ed","e","",">ls","=4","?test",""];
            const samples = [];
            let output = [];
            for(let n=0;n<11;n++) {
                const start = Date.now();
                for(let i=0;i<10;i++) for (const term of queries) {
                    LauncherSearch.query = term;
                    const rows = LauncherSearch.results;
                    if(i===0 && n===10) output.push(rows.map(r=>[r.id,r.name,r.type,r.verb]));
                }
                samples.push((Date.now()-start)/10);
            }
            console.log("REPLAY",JSON.stringify([samples,Qt.md5(JSON.stringify(output))]));
            Qt.quit();
        }
    }
}''')
        proc=subprocess.run(['qs','-p',str(root)],text=True,capture_output=True,timeout=35)
        log=proc.stdout+proc.stderr
        assert 'REPLAY ' in log and 'Error:' not in log,log[-1200:]
        times,digest=json.loads(log.split('REPLAY ')[1].splitlines()[0])
        if label=='before': expected=digest
        assert digest == expected, (digest,expected)
        print(label,statistics.median(times),digest,flush=True)
