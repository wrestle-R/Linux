pragma Singleton

import qs
import qs.modules.common
import qs.modules.common.models
import qs.modules.common.functions
import QtQuick
import Qt.labs.folderlistmodel
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id: root

    property string query: ""

    function ensurePrefix(prefix) {
        if ([Config.options.search.prefix.action, Config.options.search.prefix.app, Config.options.search.prefix.clipboard, Config.options.search.prefix.emojis, Config.options.search.prefix.math, Config.options.search.prefix.shellCommand, Config.options.search.prefix.webSearch,].some(i => root.query.startsWith(i))) {
            root.query = prefix + root.query.slice(1);
        } else {
            root.query = prefix + root.query;
        }
    }

    // https://specifications.freedesktop.org/menu/latest/category-registry.html
    property list<string> mainRegisteredCategories: ["AudioVideo", "Development", "Education", "Game", "Graphics", "Network", "Office", "Science", "Settings", "System", "Utility"]
    property list<string> appCategories: DesktopEntries.applications.values.reduce((acc, entry) => {
        for (const category of entry.categories) {
            if (!acc.includes(category) && mainRegisteredCategories.includes(category)) {
                acc.push(category);
            }
        }
        return acc;
    }, []).sort()

    // Load user action scripts from ~/.config/illogical-impulse/actions/
    // Uses FolderListModel to auto-reload when scripts are added/removed
    property var userActionScripts: {
        const actions = [];
        for (let i = 0; i < userActionsFolder.count; i++) {
            const fileName = userActionsFolder.get(i, "fileName");
            const filePath = userActionsFolder.get(i, "filePath");
            if (fileName && filePath) {
                const actionName = fileName.replace(/\.[^/.]+$/, ""); // strip extension
                actions.push({
                    action: actionName,
                    execute: ((path) => (args) => {
                        Quickshell.execDetached([path, ...(args ? args.split(" ") : [])]);
                    })(FileUtils.trimFileProtocol(filePath.toString()))
                });
            }
        }
        return actions;
    }

    FolderListModel {
        id: userActionsFolder
        folder: Qt.resolvedUrl(Directories.userActions)
        showDirs: false
        showHidden: false
        sortField: FolderListModel.Name
    }

    property var searchActions: [
        {
            action: "accentcolor",
            execute: args => {
                Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--noswitch", "--color", ...(args != '' ? [`${args}`] : [])]);
            }
        },
        {
            action: "dark",
            execute: () => {
                Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--mode", "dark", "--noswitch"]);
            }
        },
        {
            action: "konachanwallpaper",
            execute: () => {
                Quickshell.execDetached([Quickshell.shellPath("scripts/colors/random/random_konachan_wall.sh")]);
            }
        },
        {
            action: "light",
            execute: () => {
                Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--mode", "light", "--noswitch"]);
            }
        },
        {
            action: "superpaste",
            execute: args => {
                if (!/^(\d+)/.test(args.trim())) {
                    // Invalid if doesn't start with numbers
                    Quickshell.execDetached(["notify-send", Translation.tr("Superpaste"), Translation.tr("Usage: <tt>%1superpaste NUM_OF_ENTRIES[i]</tt>\nSupply <tt>i</tt> when you want images\nExamples:\n<tt>%1superpaste 4i</tt> for the last 4 images\n<tt>%1superpaste 7</tt> for the last 7 entries").arg(Config.options.search.prefix.action), "-a", "Shell"]);
                    return;
                }
                const syntaxMatch = /^(?:(\d+)(i)?)/.exec(args.trim());
                const count = syntaxMatch[1] ? parseInt(syntaxMatch[1]) : 1;
                const isImage = !!syntaxMatch[2];
                Cliphist.superpaste(count, isImage);
            }
        },
        {
            action: "wallpaper",
            execute: () => {
                Hyprland.dispatch(`hl.dsp.global("quickshell:wallpaperSelectorToggle")`)
            }
        },
        {
            action: "wipeclipboard",
            execute: () => {
                Cliphist.wipe();
            }
        },
    ]

    // Combined built-in and user actions
    property var allActions: searchActions.concat(userActionScripts)

    property string mathResult: ""
    property bool clipboardWorkSafetyActive: {
        const enabled = Config.options.workSafety.enable.clipboard;
        const sensitiveNetwork = (StringUtils.stringListContainsSubstring(Network.networkName.toLowerCase(), Config.options.workSafety.triggerCondition.networkNameKeywords));
        return enabled && sensitiveNetwork;
    }

    function containsUnsafeLink(entry) {
        if (typeof entry !== "string")
            return false;
        const unsafeKeywords = Config.options.workSafety.triggerCondition.linkKeywords;
        return StringUtils.stringListContainsSubstring(entry.toLowerCase(), unsafeKeywords);
    }

    readonly property bool launcherOpen: GlobalStates.overviewOpen || GlobalStates.searchOpen
    property var activeCalculation: null

    function cancelCalculation() {
        nonAppResultsTimer.stop();
        if (activeCalculation) {
            const old = activeCalculation;
            activeCalculation = null;
            old.running = false;
        }
        mathResult = "";
    }

    onLauncherOpenChanged: {
        if (!launcherOpen) {
            cancelCalculation();
            releaseRows.restart();
        } else {
            releaseRows.stop();
            if (query) scheduleCalculation();
        }
    }
    Timer {
        id: releaseRows
        interval: 30000
        onTriggered: root.appRows.clear()
    }
    onQueryChanged: {
        cancelCalculation();
        if (query.startsWith(Config.options.search.prefix.clipboard)) Cliphist.refreshPins();
        else if (launcherOpen && query) scheduleCalculation();
    }

    function scheduleCalculation() {
        const prefix = Config.options.search.prefix;
        if (query.startsWith(prefix.clipboard) || query.startsWith(prefix.emojis)) return;
        const priority = query.startsWith(prefix.math) || /^\d/.test(query);
        if (!priority && !prefix.showDefaultActionsWithoutPrefix) return;
        const delay = Config.options.search.nonAppResultDelay;
        // Keep explicit math and expressions fast. Let plain words settle
        // before running qalc, preserving unprefixed conversions and constants.
        const expression = priority || /[0-9()+*=^%]/.test(query);
        nonAppResultsTimer.interval = expression ? delay : Math.max(delay, 200);
        nonAppResultsTimer.restart();
    }

    Timer {
        id: nonAppResultsTimer
        onTriggered: {
            const prefix = Config.options.search.prefix.math;
            const expr = root.query.startsWith(prefix) ? root.query.slice(prefix.length) : root.query;
            if (!expr.trim() || !root.launcherOpen) return;
            root.activeCalculation = calculator.createObject(root, {expression:expr});
            root.activeCalculation.running = true;
        }
    }

    Component {
        id: calculator
        Process {
            id: job
            required property string expression
            command: ["qalc", "-t", expression]
            stdout: StdioCollector {}
            onExited: code => {
                if (root.activeCalculation === job) {
                    root.activeCalculation = null;
                    if (code === 0) root.mathResult = job.stdout.text.trim().split("\n").pop();
                }
                job.destroy();
            }
        }
    }

    // Update just this row on a reply. Rebuilding results would move the
    // keyboard selection back to the first application.
    LauncherSearchResult {
        id: mathRow
        name: root.mathResult
        verb: Translation.tr("Copy")
        type: Translation.tr("Math result")
        fontType: LauncherSearchResult.FontType.Monospace
        iconName: "calculate"
        iconType: LauncherSearchResult.IconType.Material
        execute: () => { if (root.mathResult) Quickshell.clipboardText = root.mathResult; }
    }

    function launchDesktopEntry(entry, parentEntry = entry) {
        if (!parentEntry.runInTerminal) return entry.execute();
        // Parse the configured terminal only. Desktop entries already provide argv.
        Quickshell.execDetached({
            workingDirectory: parentEntry.workingDirectory,
            command: ["python3", "-c",
                "import os, shlex, sys; args = shlex.split(sys.argv[1]); os.execvp(args[0], args + ['-e'] + sys.argv[2:])",
                Config.options.apps.terminal, ...entry.command]
        });
    }

    // Emoji rows are created on demand, just like clipboard history.
    function emojiResult(entry) {
        const emoji = entry.match(/^\s*(\S+)/)?.[1] || "";
        return {
            rawValue: entry,
            name: entry.replace(/^\s*\S+\s+/, ""),
            iconName: emoji,
            iconType: LauncherSearchResult.IconType.Text,
            verb: Translation.tr("Copy"),
            type: Translation.tr("Emoji"),
            execute: () => { Quickshell.clipboardText = emoji; }
        };
    }

    function resultAt(array, index) {
        const entry = array[index];
        if (typeof entry !== "string") return entry;
        if (root.query.startsWith(Config.options.search.prefix.emojis))
            return root.emojiResult(entry);
        const session = Cliphist.picker;
        const mightBlurImage = Cliphist.entryIsImage(entry) && root.clipboardWorkSafetyActive;
        let shouldBlurImage = mightBlurImage;
        if (mightBlurImage) {
            shouldBlurImage = shouldBlurImage && (root.containsUnsafeLink(array[index - 1]) || root.containsUnsafeLink(array[index + 1]));
        }
        const type = `#${entry.match(/^\s*(\S+)/)?.[1] || ""}`;
        return {
            rawValue: entry,
            name: StringUtils.cleanCliphistEntry(entry),
            verb: Translation.tr("Paste"),
            type: type,
            execute: () => {
                Cliphist.paste(entry, session);
            },
            actions: [{
                    name: Translation.tr("Pin"),
                    iconName: "keep",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => {
                        const pinned = Cliphist.pinForEntry(entry);
                        if (pinned) Cliphist.unpin(pinned.id);
                        else Cliphist.pin(entry);
                    }
                }, {
                    name: Translation.tr("Copy"),
                    iconName: "content_copy",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => {
                        Cliphist.copy(entry);
                    }
                }, {
                    name: Translation.tr("Delete"),
                    iconName: "delete",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => {
                        Cliphist.deleteEntry(entry);
                    }
                }],
            blurImage: shouldBlurImage
        };
    }

    // Cache only requested rows. Discard the cache on desktop list changes.
    // Property bindings keep names, icons, translations and actions current.
    property var appRows: new Map()
    Connections {
        target: AppSearch
        function onListChanged() { root.appRows = new Map(); }
    }
    function resultForApp(entry) {
        let row = appRows.get(entry.id);
        if (!row || row.desktop !== entry) {
            row = appResultComp.createObject(null, { desktop: entry, id: entry.id });
            appRows.set(entry.id, row);
        }
        return row;
    }
    Component {
        id: appResultComp
        LauncherSearchResult {
            id: row
            required property DesktopEntry desktop
            type: Translation.tr("App")
            name: desktop?.name ?? ""
            iconName: desktop?.icon ?? ""
            iconType: LauncherSearchResult.IconType.System
            verb: Translation.tr("Open")
            execute: () => { if (row.desktop) root.launchDesktopEntry(row.desktop); }
            comment: desktop?.comment ?? ""
            runInTerminal: desktop?.runInTerminal ?? false
            genericName: desktop?.genericName ?? ""
            keywords: desktop?.keywords ?? []
            actions: (desktop?.actions ?? []).map(action => ({
                name: action.name, iconName: action.icon,
                iconType: LauncherSearchResult.IconType.System,
                execute: () => { if (row.desktop) root.launchDesktopEntry(action, row.desktop); }
            }))
        }
    }

    property var results: {
        // Search results are handled here
        ////////////////// Skip? //////////////////
        if (root.query == "")
            return [];

        ///////////// Special cases ///////////////
        if (root.query.startsWith(Config.options.search.prefix.clipboard)) {
            // Clipboard
            const searchString = StringUtils.cleanPrefix(root.query, Config.options.search.prefix.clipboard);
            const session = Cliphist.picker;
            const pinnedResults = Cliphist.queryPins(searchString).map(pin => ({
                    rawValue: "pin:" + pin.id,
                    name: pin.preview,
                    verb: Translation.tr("Paste"),
                    type: Translation.tr("Pinned"),
                    execute: () => Cliphist.paste("pin:" + pin.id, session),
                    actions: [{
                        name: Translation.tr("Unpin"),
                        iconName: "keep_off",
                        iconType: LauncherSearchResult.IconType.Material,
                        execute: () => Cliphist.unpin(pin.id)
                    }, {
                        name: Translation.tr("Copy"),
                        iconName: "content_copy",
                        iconType: LauncherSearchResult.IconType.Material,
                        execute: () => Cliphist.copy("pin:" + pin.id)
                    }]
                }));
            const matches = Cliphist.fuzzyQuery(searchString);
            const history = Cliphist.pinnedEntries.length ? matches.filter(entry => !Cliphist.pinForEntry(entry)) : matches;
            // Keep the full history searchable. Build actions only when a delegate needs them.
            return pinnedResults.concat(history);
        } else if (root.query.startsWith(Config.options.search.prefix.emojis)) {
            // Clipboard
            const searchString = StringUtils.cleanPrefix(root.query, Config.options.search.prefix.emojis);
            const matches = Emojis.fuzzyQuery(searchString);
            // Waffle groups results by type before asking for individual rows.
            return Config.options.panelFamily === "ii" ? matches : matches.map(root.emojiResult);
        }

        ////////////////// Init ///////////////////
        const appResultObjects = AppSearch.fuzzyQuery(
            StringUtils.cleanPrefix(root.query, Config.options.search.prefix.app)
        ).map(entry => root.resultForApp(entry));
        const prefixes = Config.options.search.prefix;
        const defaults = prefixes.showDefaultActionsWithoutPrefix;
        const commandResultObject = (defaults || root.query.startsWith(prefixes.shellCommand)) && resultComp.createObject(null, {
            name: StringUtils.cleanPrefix(root.query, Config.options.search.prefix.shellCommand).replace("file://", ""),
            verb: Translation.tr("Run"),
            type: Translation.tr("Command"),
            fontType: LauncherSearchResult.FontType.Monospace,
            iconName: 'terminal',
            iconType: LauncherSearchResult.IconType.Material,
            execute: () => {
                let cleanedCommand = root.query.replace("file://", "");
                cleanedCommand = StringUtils.cleanPrefix(cleanedCommand, Config.options.search.prefix.shellCommand);
                if (cleanedCommand.startsWith(Config.options.search.prefix.shellCommand)) {
                    cleanedCommand = cleanedCommand.slice(Config.options.search.prefix.shellCommand.length);
                }
                Quickshell.execDetached(["bash", "-c", root.query.startsWith('sudo') ? `${Config.options.apps.terminal} fish -C '${cleanedCommand}'` : cleanedCommand]);
            }
        });
        const webSearchResultObject = (defaults || root.query.startsWith(prefixes.webSearch)) && resultComp.createObject(null, {
            name: StringUtils.cleanPrefix(root.query, Config.options.search.prefix.webSearch),
            verb: Translation.tr("Search"),
            type: Translation.tr("Web search"),
            iconName: 'travel_explore',
            iconType: LauncherSearchResult.IconType.Material,
            execute: () => {
                let query = StringUtils.cleanPrefix(root.query, Config.options.search.prefix.webSearch);
                let url = Config.options.search.engineBaseUrl + query;
                for (let site of Config.options.search.excludedSites) {
                    url += ` -site:${site}`;
                }
                Qt.openUrlExternally(url);
            }
        });
        const launcherActionObjects = root.allActions.map(action => {
            const actionString = `${Config.options.search.prefix.action}${action.action}`;
            if (actionString.startsWith(root.query) || root.query.startsWith(actionString)) {
                return resultComp.createObject(null, {
                    name: root.query.startsWith(actionString) ? root.query : actionString,
                    verb: Translation.tr("Run"),
                    type: Translation.tr("Action"),
                    iconName: 'settings_suggest',
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => {
                        action.execute(root.query.split(" ").slice(1).join(" "));
                    }
                });
            }
            return null;
        }).filter(Boolean);

        //////// Prioritized by prefix /////////
        let result = [];
        const startsWithNumber = /^\d/.test(root.query);
        const startsWithMathPrefix = root.query.startsWith(Config.options.search.prefix.math);
        const startsWithShellCommandPrefix = root.query.startsWith(Config.options.search.prefix.shellCommand);
        const startsWithWebSearchPrefix = root.query.startsWith(Config.options.search.prefix.webSearch);
        if (startsWithNumber || startsWithMathPrefix) {
            result.push(mathRow);
        } else if (startsWithShellCommandPrefix) {
            result.push(commandResultObject);
        } else if (startsWithWebSearchPrefix) {
            result.push(webSearchResultObject);
        }

        //////////////// Apps //////////////////
        result = result.concat(appResultObjects);

        ////////// Launcher actions ////////////
        result = result.concat(launcherActionObjects);

        /// Math result, command, web search ///
        if (Config.options.search.prefix.showDefaultActionsWithoutPrefix) {
            if (!startsWithShellCommandPrefix)
                result.push(commandResultObject);
            if (!startsWithNumber && !startsWithMathPrefix)
                result.push(mathRow);
            if (!startsWithWebSearchPrefix)
                result.push(webSearchResultObject);
        }

        return result;
    }

    Component {
        id: resultComp
        LauncherSearchResult {}
    }
}
