import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

// The fights of a match along its time and as a list; one or several are chosen for the film.
Item {
    id: screen
    readonly property var work: window.work
    readonly property var known: work.fights
    property bool calm: false                               // the list of the fights in which nobody fell
    readonly property var fights: known.filter((f) => calm !== f.kills.length > 0)
    readonly property int quiet: known.filter((f) => !f.kills.length).length
    onQuietChanged: if (!quiet) calm = false                // another match, which has none
    function turn(on) { calm = on; many = 0; open = next = 0; if (there.length && !there.includes(work.fight)) work.see(there[0]) }
    property string kind: "all"
    property string hero: ""
    property int many: 0
    property int hover: 0
    readonly property int lit: hover || (there.includes(work.fight) ? work.fight : 0)      // a fight the filter leaves out is not marked
    readonly property var now: fights.find((f) => f.n === work.fight) || null
    readonly property var shown: fights.filter((f) => (kind === "all" || f.kind === kind) && (!many || f.count === many) && (!hero || f.heroes.includes(hero)))
    readonly property var chosen: work.chosen
    readonly property var there: shown.map((f) => f.n)      // numbers, because the lists of Python give a new object every time
    readonly property var kinds: ({ solo: Look.t("fights.solo"), small: Look.t("fights.small"), team: Look.t("fights.teamfight") })
    readonly property string rule: Look.t("fights.as_in_the_game")
    readonly property real sum: known.filter((f) => chosen.includes(f.n)).reduce((s, f) => s + f.end - f.start, 0)
    readonly property int lacking: known.filter((f) => chosen.includes(f.n) && !f.ready).length      // 3D scenes that have to be built first
    readonly property bool every: shown.length > 0 && shown.every((f) => chosen.includes(f.n))
    // The fiercer a fight, the larger its circle: the area goes by it, not the width. Of 1000. All together they cover 9 % of the map at most, or in a match with
    // many kills nothing else would be seen; in one with many fights the small ones are dots, which show their number under the mouse.
    readonly property bool crowded: fights.length > 30
    property real grain: 1.6                                // units of the map to a pixel, roughly: a number needs 24 pixels
    readonly property var wides: {
        const full = fights.map((f) => Math.sqrt(1296 + f.heat * 9300)), dots = fights.map((f) => crowded && f.heat < .16)
        const sum = full.reduce((s, v, i) => s + (dots[i] ? 0 : v * v * .785), 0), k = Math.min(1, Math.sqrt(90000 / Math.max(1, sum)))
        return full.map((v, i) => dots[i] ? 10 * grain : Math.max(24 * grain, v * k))
    }
    // Circles that lie on one another are pushed apart, the small ones further. World -64..64 is the whole picture.
    readonly property var spots: {
        const at = fights.map((f, i) => { const wide = wides[i]; return [...f.place.map((v) => (v + 64) / 128 * 1000), wide / 2, wide * wide] })
        for (let n = 0; n < 90; n++) {
            let still = true
            for (let i = 0; i < at.length; i++) for (let k = i + 1; k < at.length; k++) {
                const a = at[i], b = at[k], x = a[0] - b[0] || .01 * (i + 1), y = a[1] - b[1] || .01, d = Math.hypot(x, y), lack = a[2] + b[2] + (crowded ? 4 : 7) - d
                if (lack <= .5) continue
                const mine = lack * .5 * b[3] / (a[3] + b[3]), its = lack * .5 * a[3] / (a[3] + b[3])
                a[0] += x / d * mine; a[1] += y / d * mine; b[0] -= x / d * its; b[1] -= y / d * its; still = false
            }
            for (const a of at) for (const c of [0, 1]) a[c] = Math.max(a[2] + 8, Math.min(992 - a[2], a[c]))
            if (still) break
        }
        return fights.map((f, i) => ({ f: f, x: at[i][0], y: at[i][1], wide: at[i][2] * 2, dot: crowded && f.heat < .16 }))      // together, so that no circle is drawn before it has its place
    }
    // The circles the Shots screen grows out of, in this screen: those chosen, else the one looked at. See Bloom.qml.
    function rings() {
        const some = spots.filter((s) => there.includes(s.f.n)), mine = some.filter((s) => chosen.includes(s.f.n)), from = field.mapToItem(screen, 0, 0)
        return (mine.length ? mine : some.filter((s) => s.f.n === work.fight)).map((s) => ({ x: from.x + s.x * field.k, y: from.y + s.y * field.k, r: Math.max(12, s.wide * field.k / 2) }))
    }
    readonly property var wide: calm ? [20, 40, 3, 3, 4, 108, 0] : [20, 40, 3, 5, 40, 108, 74]       // of the columns; those from 1 to 9 share what is left
    function column(k, all) { const part = (v) => v > 0 && v < 10, add = (some) => some.reduce((s, v) => s + v, 0); return part(wide[k]) ? Math.max(10, (all - add(wide.filter((v) => !part(v))) - 8 * 6 - 6) * wide[k] / add(wide.filter(part))) : wide[k] }
    function size(f) { return f.people[0] + "v" + f.people[1] }
    // Which fight shows its kills under it: the one the mouse rests on, or the one just clicked on the map or the time line.
    property int open: 0
    property int next: 0
    function rest(n, inside) { if (inside) next = n; else if (next === n) next = 0; pause.restart() }
    Timer { id: pause; interval: 140; onTriggered: if (list.moving) restart(); else screen.open = screen.next }
    function show(n) { open = next = n; list.reveal(there.indexOf(n)) }
    // Ctrl adds or takes one away, Shift everything from the last one looked at; a plain click only looks.
    function click(f, keys) {
        if (keys & Qt.ShiftModifier) { const [i, j] = [shown.findIndex((x) => x.n === work.fight), there.indexOf(f.n)].sort((x, y) => x - y); work.choose(shown.slice(Math.max(0, i), j + 1).map((x) => x.n), true) }
        else if (keys & Qt.ControlModifier) work.choose([f.n], !chosen.includes(f.n))
        work.see(f.n)
    }
    function move(by) { const i = shown.findIndex((f) => f.n === work.fight), f = shown[Math.max(0, Math.min(shown.length - 1, i + by))]; if (f) { work.see(f.n); show(f.n) } }
    focus: true
    Keys.onUpPressed: move(-1)
    Keys.onDownPressed: move(1)
    Keys.onSpacePressed: if (now) work.choose([now.n], !chosen.includes(now.n))
    Component.onCompleted: forceActiveFocus()

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
            Rectangle {
                id: map
                Layout.fillHeight: true; Layout.preferredWidth: Math.min(height, screen.width * .54); color: Look.well
                Item {
                    id: field
                    readonly property real side: Math.min(map.width, map.height)
                    readonly property real k: side / 1000
                    onKChanged: if (k > 0) screen.grain = Math.ceil(10 / k) / 10
                    anchors.centerIn: parent; width: side; height: side
                    Image { anchors.fill: parent; source: screen.work.map; opacity: .82; smooth: true; mipmap: true }
                    Repeater {
                        model: screen.spots.length
                        Rectangle {
                            id: spot
                            required property int index
                            readonly property var at: screen.spots[index] || ({ f: { n: 0, heat: 0 }, x: 0, y: 0, wide: 36, dot: false })
                            readonly property var f: at.f
                            readonly property bool lit: f.n === screen.lit
                            readonly property bool on: screen.chosen.includes(f.n)
                            objectName: "fight " + f.n
                            visible: screen.there.includes(f.n)
                            readonly property var heat: Look.heat(f.heat)
                            readonly property bool dot: at.dot && !on && !lit                  // too small for its number
                            width: dot ? 10 : Math.max(24, 2 * Math.round(at.wide * field.k / 2)); height: width; radius: width / 2; z: lit ? 2 : 1; scale: lit ? 1.08 : 1      // even, or half a pixel is lost to one side
                            x: Math.round(at.x * field.k) - width / 2; y: Math.round(at.y * field.k) - height / 2
                            color: on ? Look.accent : dot ? heat[1] : heat[0]; border.width: lit ? 2 : 1; border.color: lit ? Look.bright : on ? Look.accent : heat[1]
                            Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                            Behavior on color { ColorAnimation { duration: 140 } }
                            Txt { visible: !spot.dot; anchors.centerIn: parent; anchors.alignWhenCentered: false; text: spot.f.n; font.weight: Font.DemiBold; font.pixelSize: Math.max(12, Math.min(26, spot.width * .42)); color: spot.on ? Look.ink : spot.heat[1] }
                            // Round a chosen one stands a ring; it opens when it is chosen, and breathes while its film is begun.
                            Rectangle { objectName: "ring"; z: -1; anchors.centerIn: parent; anchors.alignWhenCentered: false; visible: spot.on; width: parent.width + 10; height: width; radius: width / 2; color: "transparent"; border.width: 2; border.color: Look.accent
                                scale: spot.on ? 1 : .7; Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack } } }
                            Rectangle { id: wave; objectName: "ring"; z: -1; anchors.centerIn: parent; anchors.alignWhenCentered: false; width: parent.width + 10; height: width; radius: width / 2; color: "transparent"; border.width: 2; border.color: Look.accent; opacity: 0
                                ParallelAnimation { id: opens; loops: spot.on && screen.work.beginning ? Animation.Infinite : 1
                                    NumberAnimation { target: wave; property: "scale"; from: 1; to: 1 + 26 / spot.width; duration: 620; easing.type: Easing.OutCubic }
                                    NumberAnimation { target: wave; property: "opacity"; from: .9; to: 0; duration: 620 } }
                                readonly property bool goes: spot.on && screen.visible
                                readonly property bool begins: goes && screen.work.beginning
                                onGoesChanged: if (goes) opens.restart()
                                onBeginsChanged: if (begins) opens.restart() }
                            HoverHandler { margin: spot.at.dot ? 5 : 0; cursorShape: Qt.PointingHandCursor; onHoveredChanged: screen.hover = hovered ? spot.f.n : screen.hover === spot.f.n ? 0 : screen.hover }
                            TapHandler { margin: spot.at.dot ? 5 : 0; onTapped: (e) => { screen.click(spot.f, point.modifiers); screen.show(spot.f.n) } }
                        }
                    }
                }
                // What the sizes say.
                Rectangle { anchors { left: parent.left; bottom: parent.bottom; margins: 12 } width: sizes.width + 20; height: 34; radius: 6; color: Look.veil
                    Row { id: sizes; x: 10; height: parent.height; spacing: 6
                        Txt { small: true; height: parent.height; color: Look.text; text: Look.t("fights.fierceness") }
                        Repeater { model: [.05, .25, .5, 1]; Rectangle { required property real modelData; required property int index; anchors.verticalCenter: parent.verticalCenter; width: 8 + index * 6; height: width; radius: width / 2; color: Look.heat(modelData)[index || !screen.crowded ? 0 : 1]; border.color: Look.heat(modelData)[1] } } } }
            }
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Look.line }
            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true; color: Look.panel
                ColumnLayout {
                    anchors { fill: parent; topMargin: 15; leftMargin: 18; rightMargin: 18; bottomMargin: 14 }
                    spacing: 0
                    RowLayout {
                        Txt { head: true; Layout.fillWidth: true; text: Look.t("fights.choose_the_fights") }
                        Txt { small: true; visible: screen.shown.length !== screen.fights.length; text: screen.shown.length + "/" + screen.fights.length }
                        Choice { value: screen.calm; onPick: (v) => screen.turn(v)
                            options: [[false, Look.t("fights.with_kills"), screen.known.length - screen.quiet], [true, Look.t("fights.nobody_fell"), screen.quiet, screen.quiet ? "" : Look.t("fights.none_in_this_match")]] }
                    }
                    RowLayout {
                        Layout.topMargin: 9; Layout.leftMargin: -1; spacing: 10
                        Choice { Layout.fillWidth: true; value: screen.kind; onPick: (v) => screen.kind = v; options: [["all", Look.t("fights.all")], ["solo", screen.kinds.solo], ["small", screen.kinds.small], ["team", screen.kinds.team]] }
                        Pick { model: [Look.t("fights.any_hero"), ...screen.work.heroes]; onActivated: (n) => screen.hero = n ? screen.work.heroes[n - 1] : ""; currentIndex: screen.hero ? screen.work.heroes.indexOf(screen.hero) + 1 : 0 }
                    }
                    Item { visible: screen.calm; Layout.preferredHeight: 9 }
                    RowLayout {
                        visible: !screen.calm
                        Layout.topMargin: 9; Layout.bottomMargin: 9; spacing: 10
                        Txt { small: true; text: Look.t("fights.multi_kill"); HoverHandler { id: why } ToolTip.visible: why.hovered; ToolTip.text: screen.rule }
                        Choice { Layout.fillWidth: true; value: screen.many; onPick: (v) => screen.many = v === screen.many ? 0 : v
                            options: [2, 3, 4, 5].map((k) => { const count = screen.fights.filter((f) => f.count === k).length; return [k, Look.t("multi." + k), count, count ? "" : Look.t("fights.none_in_this_match")] }) }
                    }
                    RowLayout {
                        spacing: 0; Layout.fillWidth: true; Layout.preferredHeight: 26
                        Tick { on: screen.every; some: screen.shown.some((f) => screen.chosen.includes(f.n)); says: Look.t("fights.choose_every_fight_shown"); enabled: screen.shown.length > 0; onClicked: screen.work.choose(screen.shown.map((f) => f.n), !screen.every) }
                        Row {
                            id: titles
                            Layout.fillWidth: true; spacing: 8
                            readonly property var words: [Look.t("fights.no"), Look.t("fights.time"), ...(screen.calm ? [Look.t("fights.hit_hardest"), Look.t("fights.opponent"), Look.t("fights.lowest")] : [Look.t("fights.killer"), Look.t("fights.victim"), Look.t("fights.score")]), Look.t("fights.type"), screen.calm ? "" : Look.t("fights.multi_kill")]
                            Repeater { model: 7; Txt { required property int index; width: screen.column(index, titles.width - 9); small: true; text: titles.words[index]; horizontalAlignment: index ? Text.AlignLeft : Text.AlignRight } }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Look.edge }
                    Flickable {
                        id: list
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; boundsBehavior: Flickable.StopAtBounds
                        contentHeight: rows.height
                        readonly property real most: Math.max(0, contentHeight - height)
                        onMostChanged: if (contentY > most) contentY = most
                        ScrollBar.vertical: Bar {}
                        function reveal(i) { const row = all.itemAt(i); if (row) contentY = Math.max(0, Math.min(row.y, Math.max(contentY, row.y + row.full - height))) }
                        Column {
                            id: rows
                            width: list.width - 9
                            Repeater {
                                id: all
                                model: screen.shown.length
                                // One fight; all lines are equally high, and the kills come out under it.
                                Rectangle {
                                    id: row
                                    required property int index
                                    readonly property var f: screen.shown[index] || screen.fights[0]
                                    readonly property bool opens: f.more > 0 || f.kills.length > 1
                                    readonly property bool wide: opens && f.n === screen.open
                                    readonly property real full: 36 + (opens ? f.kills.length * 28 + 6 : 0)
                                    property real was: 36
                                    width: rows.width; height: wide ? full : 36; clip: true
                                    color: f.n === screen.lit || wide ? Look.hover : "transparent"; border.color: f.n === screen.work.fight ? Look.edge : "transparent"
                                    Behavior on height { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }
                                    // A fight that closes above the mouse must not pull the one under it away.
                                    onHeightChanged: { const by = height - was; was = height; if (by < 0 && screen.next && index < screen.there.indexOf(screen.next)) list.contentY = Math.max(0, list.contentY + by) }
                                    HoverHandler { onHoveredChanged: { screen.hover = hovered ? row.f.n : screen.hover === row.f.n ? 0 : screen.hover; screen.rest(row.f.n, hovered) } }
                                    TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: (e) => { if (point.position.x > 28) screen.click(row.f, point.modifiers) } }
                                    Tick { y: 4; on: screen.chosen.includes(row.f.n); says: Look.t("fights.choose", { n: row.f.n }); onClicked: { screen.work.choose([row.f.n], !on); screen.work.see(row.f.n) } }
                                    Row {
                                        id: cells
                                        x: 28; height: 36; width: parent.width - 28; spacing: 8
                                        Txt { width: screen.column(0, cells.width); height: parent.height; text: row.f.n; color: Look.quiet; horizontalAlignment: Text.AlignRight }
                                        Txt { width: screen.column(1, cells.width); height: parent.height; text: Look.clock(row.f.at) }
                                        Row { width: screen.column(2, cells.width); height: parent.height; spacing: 6; clip: true
                                            Image { width: 24; height: 24; anchors.verticalCenter: parent.verticalCenter; source: Look.face(row.f.killer); sourceSize: Qt.size(48, 48) }
                                            Txt { width: parent.width - 30; height: parent.height; text: row.f.killer.name || Look.t("fights.no_hero"); color: Look.bright; elide: Text.ElideRight } }
                                        Row { id: fell; width: screen.column(3, cells.width); height: parent.height; spacing: 6; clip: true
                                            readonly property var whom: screen.calm ? (row.f.foe.name ? [row.f.foe] : []) : row.f.fallen
                                            Repeater { model: fell.whom; Image { required property var modelData; width: 24; height: 24; anchors.verticalCenter: parent.verticalCenter; source: Look.face(modelData); sourceSize: Qt.size(48, 48) } }
                                            Txt { visible: fell.whom.length === 1; width: Math.max(0, Math.min(implicitWidth, parent.width - 30 - (others.visible ? others.width + 6 : 0))); height: parent.height; elide: Text.ElideRight
                                                text: fell.whom.length ? fell.whom[0].name : ""; color: Look.bright }
                                            Txt { id: others; visible: row.f.more > 0; height: parent.height; small: true; text: Look.t("fights.more_kills", { n: row.f.more }) } }
                                        Txt { width: screen.column(4, cells.width); height: parent.height; textFormat: Text.StyledText; elide: Text.ElideRight
                                            text: !screen.calm ? "<b>" + row.f.score[0] + "</b> – " + row.f.score[1] : row.f.low.name ? Look.t("fights.left", { who: row.f.low.name, n: row.f.low.left }) : ""
                                            color: screen.calm && row.f.low.left < 25 ? Look.accent : Look.text }
                                        Txt { width: screen.column(5, cells.width); height: parent.height; text: screen.kinds[row.f.kind] + (row.f.kind === "solo" ? "" : " " + screen.size(row.f)); color: Look.quiet; elide: Text.ElideRight }
                                        Txt { width: screen.column(6, cells.width); height: parent.height; text: row.f.count > 1 ? Look.t("multi." + row.f.count) : ""; color: Look.bright; elide: Text.ElideRight }
                                    }
                                    Loader {
                                        y: 36; x: 28; width: cells.width; active: row.height > 36.5
                                        sourceComponent: Column {
                                            Repeater {
                                                model: row.f.kills
                                                Row {
                                                    id: kill
                                                    required property var modelData
                                                    height: 28; spacing: 8
                                                    Item { width: screen.column(0, cells.width); height: 1 }
                                                    Txt { width: screen.column(1, cells.width); height: parent.height; small: true; text: Look.clock(kill.modelData.at) }
                                                    Row { width: screen.column(2, cells.width); height: parent.height; spacing: 6; clip: true
                                                        Item { width: 24; height: parent.height; Image { width: 20; height: 20; x: 2; anchors.verticalCenter: parent.verticalCenter; source: Look.face(kill.modelData.by); sourceSize: Qt.size(40, 40) } }
                                                        Txt { width: parent.width - 30; height: parent.height; text: kill.modelData.by.name || Look.t("fights.no_hero"); elide: Text.ElideRight } }
                                                    Row { width: screen.column(3, cells.width); height: parent.height; spacing: 6; clip: true
                                                        Item { width: 24; height: parent.height; Image { width: 20; height: 20; x: 2; opacity: .7; anchors.verticalCenter: parent.verticalCenter; source: Look.face(kill.modelData.who); sourceSize: Qt.size(40, 40) } }
                                                        Txt { width: parent.width - 30; height: parent.height; text: kill.modelData.who.name; elide: Text.ElideRight } }
                                                    Item { width: screen.column(4, cells.width); height: 1 }
                                                    Item { width: screen.column(5, cells.width); height: 1 }
                                                    Txt { width: screen.column(6, cells.width); height: parent.height; small: true; text: kill.modelData.count > 1 ? Look.t("multi." + Math.min(5, kill.modelData.count)) : ""; elide: Text.ElideRight }
                                                }
                                            }
                                        }
                                    }
                                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.soft }
                                }
                            }
                        }
                        Column { visible: !screen.shown.length; x: (list.width - width) / 2; y: (list.height - height) / 2; spacing: 10
                            Txt { small: true; text: Look.t("fights.no_fight_matches_this") }
                            Key { anchors.horizontalCenter: parent.horizontalCenter; text: Look.t("fights.clear_filter"); onClicked: { screen.kind = "all"; screen.hero = ""; screen.many = 0 } } }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; Layout.bottomMargin: 11; color: Look.edge }
                    RowLayout {
                        spacing: 12
                        Txt { Layout.fillWidth: true; small: true; wrapMode: Text.Wrap
                            text: screen.many ? screen.rule : screen.chosen.length ? Look.t("fights.chosen", { n: screen.chosen.length, seconds: Math.round(screen.sum) }) + (screen.lacking ? " " + Look.t("fights.scenes_cost", { time: Look.minutes(screen.lacking * screen.work.scene_seconds) }) : "") : Look.t("fights.tick_the_fights_you") }
                        Key { go: true; enabled: screen.chosen.length > 0; onClicked: screen.work.begin()
                            text: screen.chosen.length > 1 ? Look.t("fights.place_many", { n: screen.chosen.length }) : Look.t("fights.place_the_cameras") }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Look.line }
        // The course of the match: a column for every fight, a box for every kill. The own side goes up, the other down.
        ColumnLayout {
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.topMargin: 8; Layout.bottomMargin: 8; spacing: 4
            RowLayout {
                spacing: 7
                Txt { small: true; Layout.fillWidth: true; text: Look.t("fights.course") }
                Rectangle { visible: !screen.calm; Layout.preferredWidth: 7; Layout.preferredHeight: 7; color: Look.text }
                Txt { visible: !screen.calm; small: true; text: Look.t("fights.own_kill") }
                Rectangle { visible: !screen.calm; Layout.leftMargin: 14; Layout.preferredWidth: 7; Layout.preferredHeight: 7; color: course.theirs }
                Txt { visible: !screen.calm; small: true; text: Look.t("fights.their_kill") }
                Rectangle { visible: screen.calm; Layout.leftMargin: 14; Layout.preferredWidth: 9; Layout.preferredHeight: 7; color: "transparent"; border.color: course.theirs }
                Txt { visible: screen.calm; small: true; text: Look.t("fights.nobody_fell") }
                Brackets { Layout.leftMargin: 14; Layout.preferredWidth: 14; Layout.preferredHeight: 13; colour: Look.text }
                Txt { small: true; text: Look.t("fights.what_is_filmed") }
            }
            Item {
                id: course
                Layout.fillWidth: true; Layout.preferredHeight: 104
                readonly property color theirs: Look.theirs
                readonly property real k: width / screen.work.length
                readonly property var most: { let up = 1, down = 1; for (const f of screen.fights) { const ours = f.kills.filter((one) => one.ours).length; up = Math.max(up, ours); down = Math.max(down, f.kills.length - ours) } return [up, down] }
                readonly property int box: Math.max(3, Math.min(10, Math.floor(60 / (most[0] + most[1]))))
                readonly property int line: 20 + most[0] * box + Math.max(0, Math.floor((60 - (most[0] + most[1]) * box) / 2))
                // Where the columns stand: as wide as the fight was long, at their time, but never on one another. Those too close share the shift.
                readonly property var columns: {
                    const heaps = [], wide = screen.fights.map((f) => Math.max(6, Math.round((f.last - f.at) * k) + 6)), before = [], out = []
                    let sum = 0
                    screen.fights.forEach((f, n) => { before.push(sum); sum += wide[n] + 3
                        let heap = { sum: f.at * k - 3 - before[n], count: 1 }
                        while (heaps.length && heaps[heaps.length - 1].sum / heaps[heaps.length - 1].count > heap.sum / heap.count) { const last = heaps.pop(); heap = { sum: last.sum + heap.sum, count: last.count + heap.count } }
                        heaps.push(heap) })
                    let n = 0
                    for (const heap of heaps) for (let c = 0; c < heap.count; c++, n++) out.push({ f: screen.fights[n], x: Math.min(width - wide[n], Math.round(heap.sum / heap.count + before[n])), wide: wide[n] })
                    return out                                    // each with its fight, so that no column is drawn for another match
                }
                // A number needs room; the one that is lit always has it.
                readonly property var roomy: { let edge = -99; return columns.map((one) => { const room = one.x - edge > 20; if (room) edge = one.x; return room }) }
                Rectangle { y: course.line; width: parent.width; height: 1; color: Look.edge }
                Repeater {
                    model: Math.floor(screen.work.length / 60) + 1
                    Item {
                        id: minute
                        required property int index
                        x: Math.round(index * 60 * course.k)
                        Rectangle { y: 83; width: 1; height: minute.index % 2 ? 3 : 5; color: Look.edge }
                        Txt { visible: minute.index % 2 === 0 && minute.x < course.width - 56; x: minute.index ? -width / 2 : 0; y: 88; small: true; text: Look.clock(minute.index * 60) }
                    }
                }
                Txt { anchors.right: parent.right; y: 88; small: true; text: Look.clock(screen.work.length) }
                Repeater {
                    model: course.columns.length
                    Item {
                        id: bout
                        objectName: "bout"
                        required property int index
                        readonly property var both: course.columns[index] || ({ f: { n: 0, start: 0, end: 0, people: [0, 0], kind: "solo", kills: [], killer: { name: "" } }, x: 0, wide: 6 })
                        readonly property var f: both.f
                        readonly property bool lit: f.n === screen.lit
                        readonly property bool on: screen.chosen.includes(f.n)
                        readonly property bool off: !screen.there.includes(f.n)                    // the filter leaves it out
                        readonly property var up: both.f.kills.filter((one) => one.ours)
                        readonly property var down: both.f.kills.filter((one) => !one.ours)
                        x: both.x; width: both.wide; height: 82; z: lit ? 2 : 1; opacity: off && !lit && !on ? .3 : 1
                        // Boxes of a multi-kill touch one another, all others stand apart.
                        component Box: Rectangle { property var one; property var beside; width: bout.width; height: course.box - (beside && beside.joined && one.joined ? 0 : 1) }
                        Repeater { model: bout.up; Box { required property var modelData; required property int index; one: modelData; beside: bout.up[index + 1]; y: course.line - index * course.box - height; color: bout.on ? Look.accent : bout.lit ? Look.bright : Look.text } }
                        Repeater { model: bout.down; Box { required property var modelData; required property int index; one: modelData; beside: bout.down[index + 1]; y: course.line + 2 + index * course.box; color: bout.on ? Look.deep : bout.lit ? Look.text : course.theirs } }
                        Rectangle { visible: !bout.f.kills.length; y: course.line - 3; width: parent.width; height: 7; color: Look.room; border.color: bout.on ? Look.accent : bout.lit ? Look.bright : course.theirs }
                        Brackets { visible: bout.on || bout.lit; objectName: "part"
                            // As long as what is filmed, but with the kills in the middle: a clip begins longer before them than it goes on, which looked like a mistake.
                            readonly property int beside: Math.max(5, Math.round(((bout.f.end - bout.f.start) * course.k - bout.width) / 2))
                            x: -beside; width: bout.width + 2 * beside; y: 18; height: 64; colour: bout.on ? Look.accent : Look.bright; thick: bout.lit ? 2 : 1 }
                        Txt { visible: course.roomy[bout.index] || bout.lit; x: (bout.width - width) / 2; height: 17; text: bout.f.n; small: true; color: bout.on ? Look.accent : bout.lit ? Look.bright : Look.quiet
                            Rectangle { visible: bout.lit; z: -1; x: -3; width: parent.width + 6; height: 17; color: Look.room } }
                        HoverHandler { id: near; margin: 1; cursorShape: Qt.PointingHandCursor; onHoveredChanged: screen.hover = hovered ? bout.f.n : screen.hover === bout.f.n ? 0 : screen.hover }
                        ToolTip.visible: near.hovered; ToolTip.delay: 350
                        ToolTip.text: [screen.kinds[bout.f.kind] + " " + screen.size(bout.f), ...bout.f.kills.map((one) => Look.clock(one.at) + "  " + Look.t("common.kills", { who: one.by.name || Look.t("fights.no_hero"), whom: one.who.name })
                            + (one.count > 1 ? "  " + Look.t("multi." + Math.min(5, one.count)) : ""))].join("\n")
                        TapHandler { margin: 1; onTapped: { screen.click(bout.f, point.modifiers); screen.show(bout.f.n) } }
                    }
                }
            }
        }
    }
}
