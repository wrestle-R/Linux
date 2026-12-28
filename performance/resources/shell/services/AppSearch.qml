pragma Singleton

import qs.modules.common
import qs.modules.common.functions
import Quickshell
import QtQml

/**
 * - Eases fuzzy searching for applications by name
 * - Guesses icon name for window class name
 */
Singleton {
    id: root
    property bool sloppySearch: Config.options?.search.sloppy ?? false
    property real scoreThreshold: 0.2
    property var substitutions: ({
        "code-url-handler": "visual-studio-code",
        "Code": "visual-studio-code",
        "gnome-tweaks": "org.gnome.tweaks",
        "pavucontrol-qt": "pavucontrol",
        "wps": "wps-office2019-kprometheus",
        "wpsoffice": "wps-office2019-kprometheus",
        "footclient": "foot",
    })
    property var regexSubstitutions: [
        {
            "regex": /^steam_app_(\d+)$/,
            "replace": "steam_icon_$1"
        },
        {
            "regex": /Minecraft.*/,
            "replace": "minecraft"
        },
        {
            "regex": /.*polkit.*/,
            "replace": "system-lock-screen"
        },
        {
            "regex": /gcr.prompter/,
            "replace": "system-lock-screen"
        }
    ]

    // Discovery can emit one change per app in the same event loop turn.
    // Index the finished batch once, keeping the first entry for each ID.
    property var byId: new Map()
    Component.onCompleted: rebuildCatalog()
    Connections {
        target: DesktopEntries.applications
        function onValuesChanged() { Qt.callLater(root.rebuildCatalog); }
    }
    function rebuildCatalog() {
        const apps = new Map();
        for (const app of DesktopEntries.applications.values) {
            if (!apps.has(app.id)) apps.set(app.id, app);
        }
        root.byId = apps;
    }
    readonly property list<DesktopEntry> list: Array.from(byId.values())

    readonly property var preppedNames: list.map(a => ({
        name: Fuzzy.prepare(`${a.name} `),
        entry: a
    }))

    readonly property var preppedIcons: list.map(a => ({
        name: Fuzzy.prepare(`${a.icon} `),
        entry: a
    }))

    function fuzzyQuery(search: string): var { // Idk why list<DesktopEntry> doesn't work
        if (root.sloppySearch) {
            const needle = search.toLowerCase();
            const results = list.map(obj => ({
                entry: obj,
                score: Levendist.computeScore(obj.name.toLowerCase(), needle)
            })).filter(item => item.score > root.scoreThreshold)
                .sort((a, b) => b.score - a.score)
            return results
                .map(item => item.entry)
        }

        return Fuzzy.go(search, preppedNames, {
            all: true,
            key: "name"
        }).map(r => {
            return r.obj.entry
        });
    }

    function iconExists(iconName) {
        if (!iconName || iconName.length == 0) return false;
        return (Quickshell.iconPath(iconName, true).length > 0) 
            && !iconName.includes("image-missing");
    }

    function getReverseDomainNameAppName(str) {
        return str.split('.').slice(-1)[0]
    }

    function getKebabNormalizedAppName(str) {
        return str.toLowerCase().replace(/\s+/g, "-");
    }

    function getUndescoreToKebabAppName(str) {
        return str.toLowerCase().replace(/_/g, "-");
    }

    // Repeated window titles and audio streams often resolve to the same app.
    // Invalidate on desktop-entry changes, and retry filesystem guesses later.
    readonly property var iconGuesses: new Map()
    onPreppedNamesChanged: iconGuesses?.clear()
    onPreppedIconsChanged: iconGuesses?.clear()
    onSloppySearchChanged: iconGuesses?.clear()
    onScoreThresholdChanged: iconGuesses?.clear()
    onSubstitutionsChanged: iconGuesses?.clear()
    onRegexSubstitutionsChanged: iconGuesses?.clear()

    function guessIcon(str) {
        if (!str || str.length == 0) return Quickshell.shellPath("assets/image-states/unknown-app.svg");

        // Quickshell's desktop entry lookup
        const entry = DesktopEntries.byId(str);
        if (entry && iconExists(entry.icon)) return entry.icon;

        // Normal substitutions
        if (substitutions[str]) return substitutions[str];
        if (substitutions[str.toLowerCase()]) return substitutions[str.toLowerCase()];

        // Regex substitutions
        for (let i = 0; i < regexSubstitutions.length; i++) {
            const substitution = regexSubstitutions[i];
            const replacedName = str.replace(
                substitution.regex,
                substitution.replace,
            );
            if (replacedName != str) return replacedName;
        }

        const now = Date.now();
        const cached = iconGuesses.get(str);
        if (cached && cached.until > now) return cached.icon;
        const icon = resolveIcon(str);
        if (iconGuesses.size >= 128) iconGuesses.delete(iconGuesses.keys().next().value);
        iconGuesses.set(str, {icon, until: now + 15000});
        return icon;
    }

    function resolveIcon(str) {
        // Icon exists -> return as is
        if (iconExists(str)) return str;


        // Simple guesses
        const lowercased = str.toLowerCase();
        if (iconExists(lowercased)) return lowercased;

        const reverseDomainNameAppName = getReverseDomainNameAppName(str);
        if (iconExists(reverseDomainNameAppName)) return reverseDomainNameAppName;

        const lowercasedDomainNameAppName = reverseDomainNameAppName.toLowerCase();
        if (iconExists(lowercasedDomainNameAppName)) return lowercasedDomainNameAppName;

        const kebabNormalizedGuess = getKebabNormalizedAppName(str);
        if (iconExists(kebabNormalizedGuess)) return kebabNormalizedGuess;

        const undescoreToKebabGuess = getUndescoreToKebabAppName(str);
        if (iconExists(undescoreToKebabGuess)) return undescoreToKebabGuess;

        // Search in desktop entries
        const iconSearchResults = Fuzzy.go(str, preppedIcons, {all: true, key: "name"});
        if (iconSearchResults.length > 0) {
            const guess = iconSearchResults[0].obj.entry.icon
            if (iconExists(guess)) return guess;
        }

        const nameSearchResults = root.fuzzyQuery(str);
        if (nameSearchResults.length > 0) {
            const guess = nameSearchResults[0].icon
            if (iconExists(guess)) return guess;
        }

        // Quickshell's desktop entry lookup
        const heuristicEntry = DesktopEntries.heuristicLookup(str);
        if (heuristicEntry && iconExists(heuristicEntry.icon)) return heuristicEntry.icon;

        // Give up
        return Quickshell.shellPath("assets/image-states/unknown-app.svg");
    }
}
