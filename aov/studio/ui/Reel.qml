import QtQuick
import QtQuick.Controls.Basic
import "."

// The pictures of one shot, to play and to step through: the rendered ones as far as they are there, light ones for the rest.
Item {
    id: reel
    property var shot: null
    property int at: 0
    property bool playing: false
    property real shape: 16 / 9
    default property alias tools: more.data
    readonly property int count: shot ? shot.count : 1
    readonly property real fps: shot ? shot.fps : 30
    readonly property string source: shot ? pictureOf(shot, at) : ""
    property bool both: false                               // the app's version and the own one, divided by a line
    property real line_: .5

    // The place of picture i: rendered, else the light one of the same moment.
    function pictureOf(s, i) {
        const pad = (n) => String(n).padStart(5, "0")
        if (s.own_) return s.own_folder + "/" + pad(Math.min(i, s.count - 1)) + ".png"
        if (i < s.done && s.ending !== "") return s.folder + "/" + pad(i) + s.ending
        return s.light === "" ? "" : s.light + "/" + pad(Math.min(s.sketched - 1, Math.round(i / s.fps * 30))) + ".jpg?" + s.stamp
    }
    // The app's picture of the same moment, while the own version is shown.
    function appOf(s, i) {
        const t = i / s.fps + s.shift
        return s.real > 0 ? s.folder + "/" + String(Math.min(s.real - 1, Math.round(t * s.raw_fps))).padStart(5, "0") + s.ending : s.light === "" ? "" : s.light + "/" + String(Math.min(s.sketched - 1, Math.round(t * 30))).padStart(5, "0") + ".jpg?" + s.stamp
    }
    function start(name) { playing = false; at = Math.floor(count * .3) }
    readonly property string name: shot ? shot.name : ""
    onNameChanged: start(name)
    readonly property bool halved: both && !!shot && shot.own_
    readonly property bool moving: playing || line.pressed
    // Both versions are asked for picture i; while one of them is not made yet the clock waits, so a shot may start slowly but is always seen.
    function show(i) { const one = first.show(pictureOf(shot, i)); return (!halved || second.show(appOf(shot, i))) && one }
    function load() {
        const all = Array.from({ length: count }, (_, i) => i)
        first.load(all.map((i) => pictureOf(shot, i)), at)
        if (halved) second.load(all.map((i) => appOf(shot, i)), at)
    }
    onMovingChanged: if (moving && shot) load()
    onShotChanged: if (moving && shot) load()               // more of it may be rendered by now
    onHalvedChanged: if (moving && shot) load()
    FrameAnimation { running: reel.moving && reel.visible && !!reel.shot; onTriggered: {
        if (!reel.playing) { reel.show(reel.at); return }
        const next = reel.long + Math.min(frameTime, .1) * reel.fps, i = Math.floor(next) % reel.count
        if (reel.show(i)) { reel.long = next; reel.at = i }
    } }
    property real long: 0
    function toggle() { long = at >= count - 1 ? 0 : at; playing = !playing }

    Rectangle {
        id: box
        width: parent.width; height: parent.height - 38; color: Look.film; clip: true
        Roll { id: first; anchors.fill: parent; source: reel.source; moving: reel.moving }
        Txt { anchors.centerIn: parent; visible: reel.source === ""; small: true; text: Look.t("reel.no_pictures_yet") }
        Item { visible: reel.halved; width: box.width * reel.line_; height: box.height; clip: true
            Rectangle { width: box.width; height: box.height; color: Look.film }
            Roll { id: second; width: box.width; height: box.height; source: reel.halved ? reel.appOf(reel.shot, reel.at) : ""; moving: reel.moving }
            Rectangle { anchors.right: parent.right; width: 2; height: parent.height; color: Look.accent } }
        component Name: Rectangle { property alias text: word.text; width: word.implicitWidth + 16; height: 24; radius: 4; color: Look.veil; visible: reel.halved; anchors { bottom: parent.bottom; margins: 8 } Txt { id: word; anchors.centerIn: parent; small: true; color: Look.bright } }
        Name { anchors.left: parent.left; text: Look.t("common.apps_version") }
        Name { anchors.right: parent.right; text: Look.t("common.your_version") }
        MouseArea { anchors.fill: parent; cursorShape: reel.both ? Qt.SplitHCursor : Qt.ArrowCursor; onPressed: (e) => { if (reel.both) reel.line_ = Math.min(1, Math.max(0, e.x / width)) } onPositionChanged: (e) => { if (reel.both && pressed) reel.line_ = Math.min(1, Math.max(0, e.x / width)) } onClicked: if (!reel.both) reel.toggle() }
    }
    Row {
        id: bar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 32; spacing: 8
        Key { anchors.verticalCenter: parent.verticalCenter; icon_: reel.playing ? "pause" : "play"; tip: reel.playing ? Look.t("common.pause") : Look.t("common.play"); onClicked: reel.toggle() }
        Slider {
            id: line
            width: parent.width - 28 - much.width - more.width - 24; height: 32; padding: 0; from: 0; to: Math.max(1, reel.count - 1); stepSize: 1; value: reel.at; focusPolicy: Qt.NoFocus
            Accessible.name: Look.t("reel.picture")
            onMoved: { reel.playing = false; reel.at = value; value = Qt.binding(() => reel.at) }
            background: Item { Rectangle { y: 15; width: parent.width; height: 1; color: Look.edge } Rectangle { y: 15; height: 1; width: line.visualPosition * parent.width; color: Look.text } }
            handle: Rectangle { x: line.visualPosition * line.width - 1; y: 7; width: 3; height: 17; color: Look.bright }
        }
        Txt { id: much; height: 32; small: true; width: Math.max(implicitWidth, 62); horizontalAlignment: Text.AlignRight; text: (reel.at + 1) + "/" + reel.count }
        Row { id: more; height: 32; spacing: 2 }
    }
}
