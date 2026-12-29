import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import "."

// The render: every shot as a piece of film that turns from light pictures to finished ones, and the shot that is looked at.
FocusScope {
    id: screen
    readonly property var work: window.work
    readonly property var shots: work.renders
    readonly property string name: window.takes.current
    readonly property int here: Math.max(0, shots.findIndex((s) => s.name === name))
    readonly property var shot: shots[here] || null
    readonly property var waiting: shots.filter((s) => s.state !== "final" && s.state !== "own")
    readonly property bool busy: work.rendering
    property var ticked: []                                 // names; none: everything in the line above the list counts for all
    onShotsChanged: { const there = ticked.filter((n) => shots.some((s) => s.name === n)); if (there.length !== ticked.length) ticked = there }
    readonly property var meant: ticked.length ? shots.filter((s) => ticked.includes(s.name)) : shots
    readonly property var todo: meant.filter((s) => ["none", "part", "old"].includes(s.state))
    readonly property real price: todo.reduce((sum, s) => sum + s.cost, 0)
    readonly property int common: meant.length && meant.every((s) => s.chosen === meant[0].chosen) ? meant[0].chosen : -1      // -1: they differ, so none of the choices is marked
    // As in the list of the fights: Ctrl adds or takes one away, Shift everything from the one looked at; a plain click only looks.
    function click(which, keys) {
        const names = shots.map((s) => s.name)
        if (keys & Qt.ShiftModifier) { const [i, j] = [here, names.indexOf(which)].sort((x, y) => x - y); ticked = names.filter((n, k) => ticked.includes(n) || k >= i && k <= j) }
        else if (keys & Qt.ControlModifier) ticked = names.filter((n) => ticked.includes(n) !== (n === which))
        window.takes.see(which); forceActiveFocus()
    }
    readonly property bool opening: !!shot && work.handing.includes(shot.name)
    readonly property var speeds: [30, 60, 120].map((v) => [v, String(v)])      // pictures a second that can be chosen
    readonly property var apps: ({ unreal: "Unreal", blender: "Blender" })
    FileDialog { id: video; nameFilters: ["Video (*.mp4 *.mov *.mkv *.webm *.avi)"]; onAccepted: screen.work.take_back(screen.shot.name, selectedFile) }
    FolderDialog { id: folder; onAccepted: screen.work.take_back(screen.shot.name, selectedFolder) }
    property real side: 420
    property bool full: false
    readonly property real widest: Math.max(420, width - 380)
    readonly property bool big: side > 640
    readonly property real shape: window.takes.upright ? 9 / 16 : 16 / 9

    function says(s) {
        return { none: Look.t("build.not_rendered"), part: Look.t("build.partly", { done: s.done, count: s.count }), old: Look.t("build.changed_render_again"),
                 "no scene": Look.t("common.no_3d_yet"), queue: Look.t("build.waiting"), ready: Look.t("build.getting_the_shot_ready"), render: s.done + "/" + s.count, final: Look.t("build.done"), own: Look.t("common.your_version") }[s.state] || s.state
    }
    function step(d) { window.takes.see(shots[(here + d + shots.length) % shots.length].name) }
    function whole(on) { full = on; window.visibility = on ? Window.FullScreen : Window.Windowed }
    Keys.onPressed: (e) => {
        const what = work.keys.means(e.key, e.modifiers)
        if (e.key === Qt.Key_Escape && full) whole(false)
        else if (what === "play") { if (!e.isAutoRepeat) reel.toggle() }
        else if (what === "full") { if (!e.isAutoRepeat) whole(!full) }
        else if (what === "earlier" || what === "later") step(what === "earlier" ? -1 : 1)
        else if (full && (what === "back" || what === "forward")) step(what === "back" ? -1 : 1)
        else return
        e.accepted = true
    }

    Item {
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; right: care.left }
        Txt { id: title; x: 16; y: 12; height: 28; head: true; text: Look.t("common.render") }
        Txt { anchors { left: title.right; leftMargin: 14; right: parent.right; rightMargin: 16 } y: 12; height: 28; small: true; elide: Text.ElideRight
            text: screen.busy ? Look.t("build.progress", { done: screen.shots.length - screen.waiting.length, count: screen.shots.length, time: Look.minutes(screen.work.render_left) }) + " " + Look.t("build.goes_on_later")
                : screen.shots.length && !screen.waiting.length ? Look.t("build.every_shot_is_rendered")
                : Look.t("build.no_need_to_wait") }
        // What is set and rendered here counts for the ticked shots, or for all of them while none is ticked; the first words of the line say which.
        Rectangle {
            id: tools
            readonly property real free: starts.x - 12 - (whom.x + whom.width + 22)      // between the words and the button; a narrow list has the rates in a line below
            readonly property bool tight: rates.whole > free
            y: 48; width: parent.width; height: tight ? 46 + rates.height + 8 : 46; color: Look.panel; visible: screen.shots.length > 0
            Rectangle { width: parent.width; height: 1; color: Look.line } Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.line }
            Tick { id: every; objectName: "every"; x: 11; y: 9; on: screen.ticked.length === screen.shots.length; some: screen.ticked.length > 0; says: Look.t("build.tick_all")
                onClicked: screen.ticked = on ? [] : screen.shots.map((s) => s.name) }
            Txt { id: whom; objectName: "whom"; anchors.left: every.right; anchors.leftMargin: 6; height: 46; color: screen.ticked.length ? Look.accent : Look.text; text: screen.ticked.length ? Look.t("build.ticked", { n: screen.ticked.length }) : Look.t("build.all_shots", { n: screen.shots.length }) }
            Flow { id: rates
                x: tools.tight ? 16 : whom.x + whom.width + 22; y: tools.tight ? 44 : 10; width: tools.tight ? tools.width - 28 : whole + 1; spacing: 6
                readonly property real whole: ofAll.implicitWidth + 6 + speed.whole + (differ.visible ? 6 + differ.implicitWidth : 0)
                Txt { id: ofAll; height: 26; small: true; text: Look.t("build.rate_of_all") }
                Choice { id: speed; objectName: "rates"; value: screen.common; options: [[0, Look.t("build.rate_auto")], ...screen.speeds]; onPick: (v) => screen.work.set_rate(screen.ticked, v)
                    HoverHandler { id: over }
                    ToolTip.visible: over.hovered; ToolTip.delay: 600; ToolTip.text: Look.t("build.rate_auto_does") }
                Txt { id: differ; visible: screen.common === -1 && screen.meant.length > 0; height: 26; small: true; text: Look.t("build.rates_differ") } }
            Key { id: starts; objectName: "render"; anchors { right: parent.right; rightMargin: 12 } y: 8; go: !screen.busy && screen.todo.length > 0; enabled: screen.busy || screen.todo.length > 0
                text: screen.busy ? Look.t("build.stop_rendering") : !screen.todo.length ? Look.t("build.done") : screen.ticked.length ? Look.t("build.render_ticked", { n: screen.todo.length, time: Look.minutes(screen.price) }) : Look.t("build.render_all", { time: Look.minutes(screen.price) })
                onClicked: { if (screen.busy) screen.work.stop_render(); else screen.work.render(screen.todo.map((s) => s.name)) } }
        }
        ListView {
            id: list
            objectName: "list"
            anchors { fill: parent; topMargin: 54 + tools.height; bottomMargin: 10; leftMargin: 8; rightMargin: 8 }
            clip: true; boundsBehavior: Flickable.StopAtBounds; model: screen.shots.length; spacing: 2
            readonly property real tall: Math.max(50, Math.min(112, height / Math.max(1, count) - 36))
            readonly property int cells: Math.max(4, Math.min(16, Math.round((width - 16) / (tall * 1.7 * Math.max(.5, screen.shape / 1.78)))))
            ScrollBar.vertical: Bar {}
            delegate: AbstractButton {
                id: row
                required property int index
                readonly property var s: screen.shots[index]
                readonly property bool on: index === screen.here
                width: list.width; height: list.tall + 34; focusPolicy: Qt.TabFocus; hoverEnabled: true
                Accessible.name: Look.t(s.says)
                onClicked: screen.click(s.name, 0)                       // by the keyboard
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle { color: "transparent"; border.color: row.on || row.visualFocus ? Look.accent : "transparent" }
                contentItem: Item {
                    id: words_
                    readonly property real room: standing.x - 12        // how far the words at the left may go: the state is always whole, what has no room beside it is left out
                    MouseArea { anchors.fill: parent; onClicked: (e) => screen.click(row.s.name, e.modifiers) }
                    Tick { id: tick; x: 2; y: -1; on: screen.ticked.includes(row.s.name); says: Look.t(row.s.says); onClicked: screen.click(row.s.name, Qt.ControlModifier) }
                    Txt { id: called; anchors.left: tick.right; anchors.leftMargin: 4; width: Math.min(implicitWidth, words_.room - x); elide: Text.ElideRight; height: 26; text: row.s.n + " " + Look.t(row.s.says); color: row.on ? Look.accent : row.hovered ? Look.bright : Look.text }
                    Txt { id: lasts; visible: x + implicitWidth <= words_.room; anchors { left: called.right; leftMargin: 12 } height: 26; small: true; text: Look.t("common.seconds", { n: row.s.long.toFixed(1) }) }
                    Txt { id: rate; visible: lasts.visible && x + implicitWidth <= words_.room; anchors { left: lasts.right; leftMargin: 12 } height: 26; small: true; color: row.s.chosen ? Look.bright : Look.quiet
                        readonly property string full: row.s.chosen ? Look.t("build.rate_chosen", { fps: row.s.wants }) : Look.t("build.rate_by_itself", { fps: row.s.wants })
                        text: list.width >= 480 && x + fullWide.advanceWidth + 2 <= words_.room ? full : Look.t("build.rate_short", { fps: row.s.wants }) }
                    TextMetrics { id: fullWide; font: rate.font; text: rate.full }
                    Txt { id: standing; anchors { right: parent.right; rightMargin: 8 } height: 26; small: true; text: screen.says(row.s); color: ["render", "ready", "old"].includes(row.s.state) ? Look.accent : Look.quiet }
                    Strip {
                        x: 8; y: 26; width: parent.width - 16; height: list.tall
                        needle: row.s.state === "render" ? row.s.done / row.s.count : -1
                        cells: Array.from({ length: list.cells }, (_, i) => { const n = Math.floor((i + .5) / list.cells * row.s.count); return { src: reel.pictureOf(row.s, n), dim: n >= row.s.done } })
                    }
                }
            }
        }
        Txt { anchors.centerIn: parent; visible: !screen.shots.length; small: true; text: screen.work.laying === "scene" ? Look.t("common.building_the_3d_scene") : Look.t("build.looking_for_rendered_shots") }
    }

    Rectangle {
        id: care
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: Math.min(screen.side, screen.widest); color: Look.panel; bottomRightRadius: Look.round
        Rectangle { width: 1; height: parent.height; color: grip.containsMouse || grip.pressed ? Look.accent : Look.line }
        MouseArea { id: grip; x: -4; z: 5; width: 9; height: parent.height; hoverEnabled: true; cursorShape: Qt.SizeHorCursor; preventStealing: true
            onPositionChanged: (e) => { if (pressed) screen.side = Math.min(screen.widest, Math.max(340, screen.width - mapToItem(screen, e.x, 0).x)) }
            onDoubleClicked: screen.side = screen.big ? 420 : screen.widest
            ToolTip.visible: containsMouse && !pressed; ToolTip.delay: 600; ToolTip.text: Look.t("build.drag_to_resize_double") }
        Flickable {
            anchors { fill: parent; bottomMargin: 54 } contentHeight: words.height + 24; clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            Column {
                id: words
                x: 16; y: 12; width: parent.width - 32; spacing: 12
                Item { width: parent.width; height: 28
                    Txt { width: Math.min(implicitWidth, stands.x - 12); elide: Text.ElideRight; height: 28; head: true; text: screen.shot ? Look.t(screen.shot.says) : "" }
                    Txt { id: stands; anchors.right: parent.right; height: 28; small: true; text: screen.shot ? screen.says(screen.shot) : "" } }
                Item { id: seat; width: parent.width; height: Math.min(screen.height - 260, width / screen.shape) + 38 }
                Rectangle { x: -16; width: care.width; height: 1; color: Look.line }
                Txt { head: true; height: 26; text: Look.t("build.change_it_in_3d") }
                Txt { visible: text !== ""; width: parent.width; wrapMode: Text.WordWrap; small: true
                    text: screen.opening ? Look.t("build.opening_the_first_time") : screen.shot && screen.shot.hands.length ? Look.t("build.copy_there") : "" }
                Row { width: parent.width; spacing: 8
                    Repeater { model: ["unreal", "blender"]; Key { required property string modelData; width: (words.width - 8) / 2; enabled: !!screen.shot && screen.shot.there && !screen.opening; text: Look.t("build.open_in", { app: screen.apps[modelData] }); tip: Look.t("build.opens_a_copy"); onClicked: screen.work.hand(screen.shot.name, modelData) } } }
                Row { visible: !!screen.shot && (screen.shot.hands.length > 0 || screen.shot.mine); width: parent.width; spacing: 8
                    Key { width: (words.width - 8) / 2; enabled: !screen.opening; text: Look.t("common.choose_a_video"); onClicked: video.open() }
                    Key { width: (words.width - 8) / 2; enabled: !screen.opening; text: Look.t("build.choose_a_folder"); onClicked: folder.open() } }
                Flow { visible: !!screen.shot && screen.shot.mine; width: parent.width; spacing: 10
                    Txt { height: 28; small: true; text: Look.t("build.the_film_uses") }
                    Choice { value: !!screen.shot && screen.shot.own_; options: [[false, Look.t("common.apps_version")], [true, Look.t("common.your_version")]]; onPick: (v) => screen.work.use_own(screen.shot.name, v) } }
                Key { visible: !!screen.shot && screen.shot.own_; width: parent.width; on: reel.both; text: Look.t("build.compare_the_two"); onClicked: reel.both = !reel.both }
                Txt { visible: !!screen.shot && screen.shot.own_; width: parent.width; wrapMode: Text.WordWrap; small: true; text: Look.t("build.your_version_has_no") }
                Rectangle { x: -16; width: care.width; height: 1; color: Look.line }
                Key { visible: !!screen.shot; width: parent.width; text: Look.t("common.change_the_camera"); onClicked: screen.work.go("shots") }
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 53; color: Look.panel; bottomRightRadius: Look.round
            Rectangle { width: parent.width; height: 1; color: Look.line }
            Key { anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } go: !screen.busy && screen.shots.length > 0 && !screen.waiting.length; text: Look.t("build.go_to_timeline"); onClicked: screen.work.go("edit") }
        }
    }

    // The same reel stands in the column, or over the whole screen.
    Rectangle { id: theatre; anchors.fill: parent; z: 20; visible: screen.full; color: Look.film; bottomLeftRadius: Look.round; bottomRightRadius: Look.round; MouseArea { anchors.fill: parent }
        Row { x: 12; y: 6; height: 36; spacing: 8; z: 2
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "chevron-left"; tip: Look.t("build.previous_shot"); onClicked: screen.step(-1) }
            Txt { height: 36; head: true; text: screen.shot ? screen.shot.n + " " + Look.t(screen.shot.says) : "" }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "chevron-right"; tip: Look.t("build.next_shot"); onClicked: screen.step(1) }
            Txt { height: 36; small: true; text: screen.shot ? screen.says(screen.shot) : "" } }
        Item { id: stage; anchors { fill: parent; topMargin: 46; leftMargin: 12; rightMargin: 12; bottomMargin: 8 } }
    }
    Reel {
        id: reel
        parent: screen.full ? stage : seat
        anchors.fill: parent; shot: screen.shot; shape: screen.shape
        Key { anchors.verticalCenter: parent.verticalCenter; visible: !screen.full; icon_: screen.big ? "panel-right-open" : "panel-right-close"; tip: screen.big ? Look.t("build.narrower") : Look.t("build.wider"); onClicked: screen.side = screen.big ? 420 : screen.widest }
        Key { anchors.verticalCenter: parent.verticalCenter; icon_: screen.full ? "minimize" : "maximize"; tip: Look.tip(screen.full ? Look.t("build.leave_full_screen") : Look.t("build.full_screen"), "full"); onClicked: screen.whole(!screen.full) }
    }
}
