pragma Singleton
import QtQuick

// Colours, words and numbers of the whole window: a film editing room. Around the picture everything keeps still; the one accent marks the current step, the
// thing selected, the needle and the main button. Every colour of the window has its word here, and what the word means comes from colours.json (colours.py):
// a colour written into another file does not follow when somebody chooses another palette.
QtObject {
    property var now: ({})                                  // {word: colour}; Main.qml sets it. Without it the usual palette is worn
    property var words: ({})                                // of the language chosen, from locales/; Main.qml sets it
    property var keys: ({})                                 // {what: its key as it is shown}, see keys.py; Main.qml sets it
    property string pictured: ""                            // art.stamp(): other words when the pictures of the heroes have come; Main.qml sets it
    property int round: 0                                   // the corners of the window; what reaches into one of them has to be as round (tests/test_studio_window.py)
    readonly property color room: now.room ?? "#1b1b1b"     // the ground of the window
    readonly property color panel: now.panel ?? "#242424"   // what lies on it: columns, heads of lists
    readonly property color well: now.well ?? "#141414"     // where a picture will be, and what is let into the ground
    readonly property color film: now.film ?? "#0b0b0b"     // the strip of the film
    readonly property color pop: now.pop ?? "#2b2b2b"       // what opens over everything
    readonly property color hover: now.hover ?? "#2e2e2e"   // under the mouse
    readonly property color press: now.press ?? "#383838"   // pressed
    readonly property color veil: now.veil ?? "#e0141414"   // behind words on a picture
    readonly property color line: now.line ?? "#343434"     // between two parts
    readonly property color soft: now.soft ?? "#2c2c2c"     // hardly a line
    readonly property color edge: now.edge ?? "#505050"     // round something to click
    readonly property color rim: now.rim ?? "#7a7a7a"       // the same under the mouse
    readonly property color text: now.text ?? "#d6d6d6"
    readonly property color bright: now.bright ?? "#f2f2f2" // what matters now, heads
    readonly property color quiet: now.quiet ?? "#9f9f9f"   // what is said beside it
    readonly property color faint: now.faint ?? "#737373"   // cannot be used now
    readonly property color off: now.off ?? "#4d4d4d"       // a drawing that cannot be used
    readonly property color accent: now.accent ?? "#e8a33d"
    readonly property color glow: now.glow ?? "#f3b554"     // the accent under the mouse
    readonly property color deep: now.deep ?? "#a8762c"     // its darker half
    readonly property color dim: now.dim ?? "#26e8a33d"     // a breath of it, behind what is chosen
    readonly property color chosen: now.chosen ?? "#7a5a26" // marked text
    readonly property color ink: now.ink ?? "#17120a"       // on the accent
    readonly property color sleep: now.sleep ?? "#3a3327"   // the main button when it cannot be used
    readonly property color sleep_ink: now.sleep_ink ?? "#8d816d"
    readonly property color good: now.good ?? "#7fb069"
    readonly property color bad: now.bad ?? "#d27162"
    readonly property color warn: now.warn ?? "#e8a33d"
    readonly property color theirs: now.theirs ?? "#858585" // the other side of a match
    readonly property color kill: now.kill ?? "#8f2f2f"
    readonly property color kill_ink: now.kill_ink ?? "#ffffff"
    readonly property color mark: now.mark ?? "#e8a33d"     // the accent on a picture
    readonly property color wave: now.wave ?? "#6a6a6a"     // sound of the game
    readonly property color tune: now.tune ?? "#7d7d7d"     // music
    readonly property color bar: now.bar ?? "#454545"       // what is scrolled
    readonly property color holes: now.holes ?? "#303030"   // of the film
    readonly property color heat_low: now.heat_low ?? "#231e17"   // a fight on the map, from a quiet one to the fiercest
    readonly property color heat_low_ink: now.heat_low_ink ?? "#ddc299"
    readonly property color heat_mid: now.heat_mid ?? "#43331d"
    readonly property color heat_mid_ink: now.heat_mid_ink ?? "#ddc299"
    readonly property color heat_high: now.heat_high ?? "#694d24"
    readonly property color heat_high_ink: now.heat_high_ink ?? "#dac9b0"
    readonly property color heat_top: now.heat_top ?? "#936a2d"
    readonly property color heat_top_ink: now.heat_top_ink ?? "#f9f8f7"
    readonly property var heats: [[heat_low, heat_low_ink], [heat_mid, heat_mid_ink], [heat_high, heat_high_ink], [heat_top, heat_top_ink]]
    function heat(share) { return heats[share < .15 ? 0 : share < .35 ? 1 : share < .65 ? 2 : 3] }                 // [the colour, the one of words on it]
    readonly property int size: 14

    // A text by its key: Look.t("build.open_in", { app: "Unreal" }). A key that is nowhere stands for itself, such as the name somebody gave a shot.
    function t(key, args) { return named(key, key, args) }
    function named(key, other, args) { const s = words[key]; return s === undefined ? String(other) : s.includes("{") ? fill(s, args || {}) : s }
    // Words beside the mouse, with the key that does the same behind them.
    function tip(words, what) { return keys[what] ? words + "  (" + keys[what] + ")" : words }
    function list(some) { return some.join(t("common.comma")) }
    // {name}, and {n, plural, =0 {none} one {# shot} other {# shots}}
    function fill(s, args) {
        let out = ""
        for (let i = 0; i < s.length; i++) {
            if (s[i] !== "{") { out += s[i]; continue }
            const end = close(s, i), [name, kind, ...rest] = s.slice(i + 1, end).split(",").map((v, n) => n < 2 ? v.trim() : v)
            out += kind === "plural" ? fill(branch(rest.join(","), Number(args[name])).replace(/#/g, args[name]), args) : args[name]
            i = end
        }
        return out
    }
    function close(s, i) { for (let deep = 0; i < s.length; i++) if (s[i] === "{") deep++; else if (s[i] === "}" && --deep === 0) return i; return s.length }
    function branch(s, n) {
        const found = {}
        for (let i = s.indexOf("{"), from = 0; i >= 0; i = s.indexOf("{", from)) { const end = close(s, i); found[s.slice(from, i).trim()] = s.slice(i + 1, end); from = end + 1 }
        return found["=" + n] ?? (n === 1 ? found.one : undefined) ?? found.other
    }
    function clock(s) { return Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0") }
    function minutes(s) { return s < 90 ? t("common.seconds", { n: Math.round(s) }) : s < 5400 ? t("common.minutes", { n: Math.round(s / 60) }) : t("common.hours", { n: s < 36000 ? Math.round(s / 1800) / 2 : Math.round(s / 3600) }) }
    function icon(name, colour) { return "image://art/icon/" + name + "/" + String(colour).slice(-6) }
    function art(kind, hero, skin) { return hero ? "image://art/" + kind + "/" + encodeURIComponent(hero) + "/" + skin + "/" + pictured : "" }      // kind: splash or label
    function face(hero) { return hero && hero.name ? "image://art/hero/" + encodeURIComponent(hero.name) + "/" + hero.skin + "/" + pictured : "" }
}
