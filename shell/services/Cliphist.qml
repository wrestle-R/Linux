pragma Singleton
pragma ComponentBehavior: Bound

import qs
import qs.modules.common
import qs.modules.common.functions
import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root
    // property string cliphistBinary: FileUtils.trimFileProtocol(`${Directories.home}/.cargo/bin/stash`)
    property string cliphistBinary: "cliphist"
    property bool sloppySearch: Config.options?.search.sloppy ?? false
    property real scoreThreshold: 0.2
    property var entries: []
    property var picker: null
    property list<var> pinnedEntries: []
    readonly property var pinsById: new Map(pinnedEntries.map(pin => [pin.id, pin]))
    readonly property var pinPreviews: {
        const result = new Set();
        for (const pin of pinnedEntries) {
            for (const source of pin.sources ?? []) {
                const tab = source.indexOf("\t");
                if (tab >= 0) result.add(source.slice(tab + 1));
            }
        }
        return result;
    }
    property var pinQueue: []
    property var pinnedHistory: ({})
    property bool pinMatchPending: false
    onEntriesChanged: if (pinnedEntries.length) pinMatchDelay.restart()
    onPinnedEntriesChanged: pinMatchDelay.restart()

    Timer {
        id: pinMatchDelay
        interval: 40
        onTriggered: {
            if (root.pinnedEntries.length === 0) {
                if (Object.keys(root.pinnedHistory).length) root.pinnedHistory = ({});
                return;
            }
            if (pinMatch.running) {
                root.pinMatchPending = true;
                return;
            }
            // The helper still verifies the full bytes for every candidate.
            // Skip process startup when no preview could match a pinned item.
            const previews = root.pinPreviews;
            const candidates = root.entries.filter(row => {
                const tab = row.indexOf("\t");
                return tab > 0 && previews.has(row.slice(tab + 1));
            });
            if (!candidates.length) {
                if (Object.keys(root.pinnedHistory).length) root.pinnedHistory = ({});
                return;
            }
            pinMatch.entries = candidates.join("\n");
            pinMatch.stdinEnabled = true;
            pinMatch.running = true;
        }
    }

    Process {
        id: pinMatch
        property string entries: ""
        command: ["python3", root.pinsHelper, "match"]
        onStarted: {
            pinMatch.write(pinMatch.entries);
            pinMatch.stdinEnabled = false;
        }
        onExited: {
            if (root.pinMatchPending) {
                root.pinMatchPending = false;
                pinMatchDelay.restart();
            }
        }
        stdout: StdioCollector {
            onStreamFinished: {
                if (!root.pinnedEntries.length || root.pinMatchPending) return;
                try { root.pinnedHistory = JSON.parse(text); } catch (error) {}
            }
        }
    }
    readonly property string pinsHelper: FileUtils.trimFileProtocol(`${Directories.config}/hypr/custom/scripts/clipboard-pins.py`)

    function refreshPins() {
        if (!root.picker || root.picker.pinsRequested) return;
        root.picker.pinsRequested = true;
        if (!pinMutation.running && !pinList.running) pinList.running = true;
    }

    function pinForEntry(entry) {
        const id = entry.startsWith("pin:") ? entry.slice(4) : root.pinnedHistory[entry];
        return id ? root.pinsById.get(id) ?? null : null;
    }

    readonly property var preparedPins: pinnedEntries.map(pin => ({
        pin: pin,
        name: Fuzzy.prepare([pin.preview, ...(pin.sources ?? []).map(source => source.slice(source.indexOf("\t") + 1))].join(" "))
    }))

    function queryPins(search) {
        const query = search.trim();
        if (query === "") return root.pinnedEntries;
        return Fuzzy.go(query, preparedPins, {all: true, key: "name"}).map(result => result.obj.pin);
    }

    // A picker refresh usually returns the same pins. Avoid invalidating the
    // models and scheduling a fresh match against the whole history in that case.
    property string lastPinReply: ""
    function acceptPins(text) {
        if (!text || text === lastPinReply) return;
        try {
            const pins = JSON.parse(text);
            if (!Array.isArray(pins)) return;
            pinnedEntries = pins;
            lastPinReply = text;
        } catch (error) {}
    }

    function pin(entry) {
        root.pinQueue = root.pinQueue.concat([{action: "pin", identifier: entry.split("\t")[0], entry: entry}]);
        root.processPinQueue();
    }

    function unpin(identifier) {
        root.pinQueue = root.pinQueue.concat([{action: "unpin", identifier: identifier, entry: ""}]);
        root.processPinQueue();
    }

    function processPinQueue() {
        if (pinMutation.running || pinList.running || root.pinQueue.length === 0) return;
        const operation = root.pinQueue[0];
        root.pinQueue = root.pinQueue.slice(1);
        pinMutation.entry = operation.entry;
        pinMutation.command = ["python3", root.pinsHelper, operation.action, operation.identifier];
        pinMutation.stdinEnabled = true;
        pinMutation.running = true;
    }

    Process {
        id: pinList
        command: ["python3", root.pinsHelper, "list"]
        onExited: Qt.callLater(() => root.processPinQueue())
        stdout: StdioCollector {
            onStreamFinished: {
                root.acceptPins(text);
            }
        }
    }

    Process {
        id: pinMutation
        property string entry: ""
        onExited: exitCode => {
            if (exitCode !== 0) console.warn("Clipboard pin operation failed");
            Qt.callLater(() => root.processPinQueue());
        }
        onStarted: {
            pinMutation.write(pinMutation.entry);
            pinMutation.stdinEnabled = false;
        }
        stdout: StdioCollector {
            onStreamFinished: {
                root.acceptPins(text);
            }
        }
    }
    // Each picker owns a distinct capture. A cancelled process can finish after
    // another picker opens, so never reuse its collector or its destination.
    function closePicker(owner) {
        const session = root.picker;
        if (!session || session.owner !== owner) return;
        root.picker = null;
        session.destroy();
    }

    function beginPicker(owner, ready = null) {
        if (root.picker?.owner === owner && root.picker.done && !ready) return;
        if (root.picker) root.closePicker(root.picker.owner);
        if (GlobalStates.screenLocked) return;
        root.picker = capture.createObject(root, {owner, ready});
        root.picker.running = true;
        // Only a direct clipboard open needs pins before the first search.
        if (ready) root.refreshPins();
    }

    Connections {
        target: GlobalStates
        function onScreenLockedChanged() {
            if (GlobalStates.screenLocked && root.picker) root.closePicker(root.picker.owner);
        }
    }

    Component {
        id: capture
        Process {
            id: session
            required property var owner
            required property var ready
            property var destination: null
            property bool done: false
            property bool pinsRequested: false
            command: ["hyprctl", "-j", "activewindow"]
            stdout: StdioCollector { id: reply }
            onExited: code => finish(code === 0 ? reply.text : "")
            property Timer timeout: Timer {
                interval: 2000
                running: true
                onTriggered: session.finish("")
            }
            function finish(text) {
                if (done || root.picker !== session) return;
                done = true;
                timeout.stop();
                try {
                    const win = JSON.parse(text);
                    if (win?.mapped === true && /^0x[0-9a-f]+$/i.test(win.address) &&
                        Number.isInteger(win.pid) && win.pid > 0 && win.stableId != null)
                        destination = {address: win.address, pid: win.pid, stableId: win.stableId};
                } catch (error) {} // Missing destination leaves a manual copy.
                if (ready) ready();
            }
        }
    }

    // A copy only replaces the source list. Defer fuzzy indexing until
    // somebody searches and discard the old index as soon as entries change.
    Timer {
        id: releaseIndex
        interval: 30000
        onTriggered: root.historyIndex(true)
    }
    readonly property var historyIndex: {
        const rows = root.entries;
        let prepared;
        return (release = false) => {
            if (release) {
                prepared = undefined;
                return;
            }
            releaseIndex.restart();
            if (!prepared) prepared = rows.map(entry => ({
                name: Fuzzy.prepare(entry.replace(/^\s*\S+\s+/, "")), entry
            }));
            return prepared;
        };
    }

    function fuzzyQuery(search: string): var {
        if (search.trim() === "") {
            return entries;
        }
        if (root.sloppySearch) {
            const results = entries.slice(0, 100).map(str => ({
                entry: str,
                score: Levendist.computeTextMatchScore(str.toLowerCase(), search.toLowerCase())
            })).filter(item => item.score > root.scoreThreshold)
                .sort((a, b) => b.score - a.score)
            return results
                .map(item => item.entry)
        }

        return Fuzzy.go(search, root.historyIndex(), {
            all: true,
            key: "name"
        }).map(r => {
            return r.obj.entry
        });
    }

    function entryIsImage(entry) {
        return !!(/^\d+\t\[\[.*binary data.*\d+x\d+.*\]\]$/.test(entry))
    }

    function refresh() {
        if (readProc.running) {
            readProc.pending = true;
            return;
        }
        readProc.running = true;
    }

    property string copiedId: ""
    property string failedCopyId: ""
    property string queuedCopy: ""
    Process {
        id: copyJob
        property string entryId
        onExited: code => {
            if (root.queuedCopy) {
                const latest = root.queuedCopy;
                root.queuedCopy = "";
                root.copy(latest);
                return;
            }
            if (code === 0) {
                root.copiedId = entryId;
                resetCopy.restart();
            } else {
                root.failedCopyId = entryId;
                resetCopy.restart();
                Quickshell.execDetached(["notify-send", "Clipboard", "Could not copy the item."]);
            }
        }
    }
    Timer { id: resetCopy; interval: 1100; onTriggered: { root.copiedId = ""; root.failedCopyId = ""; } }
    function copy(entry) {
        resetCopy.stop();
        copiedId = "";
        failedCopyId = "";
        if (copyJob.running) { queuedCopy = entry; return; }
        const id = entry.split("\t")[0];
        copyJob.entryId = id;
        if (entry.startsWith("pin:"))
            copyJob.command = ["python3", root.pinsHelper, "copy", entry.slice(4)];
        else if (root.cliphistBinary.includes("cliphist"))
            copyJob.command = ["bash", "-o", "pipefail", "-c", 'printf %s "$1" | "$2" decode | wl-copy', "copy", id, root.cliphistBinary];
        else
            copyJob.command = ["bash", "-o", "pipefail", "-c", '"$1" decode "$2" | wl-copy', "copy", root.cliphistBinary, id];
        copyJob.running = true;
    }

    function paste(entry, session) {
        pasteEntries([entry], session);
    }

    function pasteEntries(rows, session) {
        if (!rows.length) return;
        if (!session || session !== root.picker || GlobalStates.screenLocked) return;
        const target = session.destination;
        root.closePicker(session.owner);
        if (Config.options.panelFamily === "waffle") GlobalStates.searchOpen = false;
        else GlobalStates.overviewOpen = false;
        Quickshell.execDetached([
            "python3",
            FileUtils.trimFileProtocol(`${Directories.config}/hypr/custom/scripts/clipboard-paste.py`),
            rows[0].split("\t")[0],
            JSON.stringify(target),
            ...rows.slice(1).map(row => row.split("\t")[0])
        ]);
    }

    function superpaste(count, isImage = false) {
        // Find entries
        const targetEntries = [];
        for (const entry of entries) {
            if (targetEntries.length >= count) break;
            if (!isImage || entryIsImage(entry)) targetEntries.push(entry);
        }
        root.pasteEntries(targetEntries.reverse(), root.picker);
    }

    Process {
        id: deleteProc
        property string entry: ""
        command: ["bash", "-c", `echo '${StringUtils.shellSingleQuoteEscape(deleteProc.entry)}' | ${root.cliphistBinary} delete`]
        function deleteEntry(entry) {
            deleteProc.entry = entry;
            deleteProc.running = true;
            deleteProc.entry = "";
        }
        onExited: (exitCode, exitStatus) => {
            root.refresh();
        }
    }

    function deleteEntry(entry) {
        deleteProc.deleteEntry(entry);
    }

    readonly property bool clearingHistory: wipeProc.running
    signal historyCleared()

    Process {
        id: wipeProc
        command: [root.cliphistBinary, "wipe"]
        onExited: (exitCode, exitStatus) => {
            if (exitCode === 0) {
                root.refresh();
                root.historyCleared();
            } else {
                Quickshell.execDetached(["notify-send", "-a", "Clipboard", "Clipboard", "Could not clear clipboard history. Try again."]);
            }
        }
    }

    function wipe() {
        if (!wipeProc.running) wipeProc.running = true;
    }

    Connections {
        target: Quickshell
        function onClipboardTextChanged() {
            delayedUpdateTimer.restart()
        }
    }

    Timer {
        id: delayedUpdateTimer
        interval: Config.options.hacks.arbitraryRaceConditionDelay
        repeat: false
        onTriggered: {
            root.refresh()
        }
    }

    Process {
        id: readProc
        property bool pending: false
        command: [root.cliphistBinary, "list"]
        stdout: StdioCollector { id: listing }
        onExited: (code, status) => {
            if (code === 0) {
                const next = listing.text.split("\n");
                if (next[next.length - 1] === "") next.pop();
                if (next.length !== root.entries.length || next.some((line, i) => line !== root.entries[i]))
                    root.entries = next;
            } else {
                console.error("[Cliphist] Failed to refresh", code, status);
            }
            if (pending) {
                pending = false;
                Qt.callLater(root.refresh);
            }
        }
    }

    IpcHandler {
        target: "cliphistService"

        function update(): void {
            // The watcher has finished storing the selection.
            delayedUpdateTimer.stop();
            root.refresh()
        }
    }
}
