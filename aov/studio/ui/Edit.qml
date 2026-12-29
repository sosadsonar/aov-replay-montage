import QtQuick
import QtQuick.Controls.Basic
import QtMultimedia
import "."

// The cutting table: the film as it will be, its timeline, and at the right what is picked.
FocusScope {
    id: screen
    readonly property var bench: window.bench
    readonly property var work: window.work
    readonly property real ratio: bench.ratio
    property bool exporting: false                         // the panel at the right shows the way out instead of what is picked
    readonly property var job: work.exporting
    readonly property bool writing: !!job.name
    Connections { target: screen.work; function onOpened() { screen.exporting = false } }
    Keys.onPressed: (e) => {
        const what = work.keys.means(e.key, e.modifiers), many = e.modifiers & Qt.ShiftModifier ? 10 : 1
        if (what === "back" || what === "forward") bench.nudge(what === "back" ? -many : many)
        else if (what === "undo" || what === "redo") bench.step(what === "undo")
        else if (what === "delete") bench.erase(bench.picked)
        else if (what === "closer" || what === "farther") lines.closerBy(what === "closer" ? 1.5 : 1 / 1.5)
        else if (what === "earlier" || what === "later") bench.next_mark(what === "earlier" ? -1 : 1)
        else if (what === "start") bench.go(0)
        else if (what === "end") bench.go(bench.long)
        else if (e.key === Qt.Key_Escape) { if (exporting) exporting = false; else bench.pick("", false) }
        else if (["play", "beat", "marker", "split", "jump", "export"].includes(what)) {         // once, however long the key is held
            if (e.isAutoRepeat) ;
            else if (what === "play") bench.toggle()
            else if (what === "beat") { bench.tap(); pulse.restart() }
            else if (what === "marker") bench.mark()
            else if (what === "split") bench.split()
            else if (what === "jump") bench.jump()
            else if (bench.ready) exporting = !exporting
        }
        else return
        e.accepted = true
    }
    function fine(t) { return Math.floor(t / 60) + ":" + (t % 60).toFixed(2).padStart(5, "0") }

    Item {
        id: viewer
        anchors { left: parent.left; right: care.left; top: parent.top; bottom: bar.top }
        Rectangle {
            id: frame
            readonly property real high: Math.min(parent.height - 20, (parent.width - 24) / screen.ratio)
            anchors.centerIn: parent; width: high * screen.ratio; height: high; color: Look.film
            VideoOutput { id: output; objectName: "screen"; anchors.fill: parent; onVisibleChanged: if (visible) screen.bench.attach(output); Component.onCompleted: screen.bench.attach(output) }
            MouseArea { anchors.fill: parent; onClicked: { screen.forceActiveFocus(); screen.bench.toggle() } }
            Txt { anchors.centerIn: parent; visible: !screen.bench.ready; small: true; text: screen.work.laying === "scene" ? Look.t("common.building_the_3d_scene") : screen.work.laying === "light" ? Look.t("edit.drawing_light_pictures_for") : Look.t("common.opening_the_film") }
        }
        Txt { visible: screen.bench.ready && screen.work.laying !== ""; anchors { right: frame.right; top: frame.top; margins: 8 } height: 22; font.pixelSize: 12; color: "#fff"; style: Text.Outline; styleColor: "#b0000000"
            text: screen.work.laying === "dress" ? Look.t("common.drawing_the_overlay") : Look.t("edit.updating_the_pictures") }
    }
    Item {
        id: bar
        anchors { left: parent.left; right: care.left; bottom: tools.top } height: 42
        Row { x: 12; height: 42; spacing: 2
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "skip-back"; tip: Look.tip(Look.t("common.to_the_start"), "start"); onClicked: screen.bench.go(0) }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "chevron-left"; tip: Look.tip(Look.t("edit.back_one_frame"), "back"); onClicked: screen.bench.nudge(-1) }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: screen.bench.playing ? "pause" : "play"; enabled: screen.bench.ready; tip: Look.tip(screen.bench.playing ? Look.t("common.pause") : Look.t("common.play"), "play"); onClicked: screen.bench.toggle() }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "chevron-right"; tip: Look.tip(Look.t("edit.forward_one_frame"), "forward"); onClicked: screen.bench.nudge(1) }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "repeat"; on: screen.bench.loop; tip: Look.t("edit.loop"); onClicked: screen.bench.loop = !screen.bench.loop } }
        Txt { anchors.horizontalCenter: parent.horizontalCenter; height: 42; textFormat: Text.StyledText; color: Look.bright; text: screen.fine(screen.bench.time) + " <font color='" + Look.quiet + "'>/ " + screen.fine(screen.bench.long) + "</font>" }
        Row { anchors { right: parent.right; rightMargin: 12 } height: 42; spacing: 12
            Pick { id: large; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 142; enabled: screen.bench.ready; textRole: "words"; Accessible.name: Look.t("edit.preview_size")
                model: screen.bench.small.map((s) => ({ share: s[0], words: Look.t(s[0] === 1 ? "edit.full" : s[0] === .5 ? "edit.half" : "edit.quarter") + "  " + s[1] + "×" + s[2] }))
                currentIndex: screen.bench.small.findIndex((s) => s[0] === screen.bench.share_); onActivated: (n) => { screen.bench.share_ = model[n].share; currentIndex = Qt.binding(() => screen.bench.small.findIndex((s) => s[0] === screen.bench.share_)); screen.forceActiveFocus() }
                ToolTip.visible: hovered && !popup.visible; ToolTip.delay: 350; ToolTip.text: Look.t("edit.preview_size_tip") }
            Pick { id: quick; readonly property var speeds: [.25, .5, .75, 1, 1.5, 2, 4]; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 78; Accessible.name: Look.t("edit.playing_speed")
                model: speeds.map((v) => v + "×"); currentIndex: speeds.indexOf(screen.bench.rate); onActivated: (n) => { screen.bench.rate = speeds[n]; currentIndex = Qt.binding(() => speeds.indexOf(screen.bench.rate)); screen.forceActiveFocus() }
                ToolTip.visible: hovered && !popup.visible; ToolTip.delay: 350; ToolTip.text: Look.t("edit.playing_speed") }
            Key { anchors.verticalCenter: parent.verticalCenter; go: !screen.exporting; on: screen.exporting; enabled: screen.bench.ready || screen.writing; tip: Look.tip("", "export").trim(); onClicked: screen.exporting = !screen.exporting
                text: screen.writing ? Look.t("export.running", { percent: Math.floor(100 * (screen.job.n - 1 + Math.max(0, screen.job.share)) / Math.max(1, screen.job.of)) }) : Look.t("common.export") } }
    }
    Rectangle {
        id: care
        anchors { right: parent.right; top: parent.top; bottom: tools.top } width: 336; color: Look.panel
        Rectangle { width: 1; height: parent.height; color: Look.line }
        Flickable { readonly property string picked: screen.bench.picked.join(); onPickedChanged: contentY = 0; anchors.fill: parent; contentHeight: about.height + 12; clip: true; boundsBehavior: Flickable.StopAtBounds; visible: screen.bench.ready && !screen.exporting
            ScrollBar.vertical: Bar {}
            Inspector { id: about; bench: screen.bench; width: 336 } }
        Export { objectName: "out"; anchors.fill: parent; visible: screen.exporting; onLeave: { screen.exporting = false; screen.forceActiveFocus() } }
    }
    Rectangle {
        id: tools
        anchors { left: parent.left; right: parent.right; bottom: lines.top } height: 37; color: Look.room
        Rectangle { width: parent.width; height: 1; color: Look.line } Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.line }
        Row { x: 10; height: 36; spacing: 2
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "undo-2"; enabled: screen.bench.can_undo; tip: Look.tip(Look.t("edit.undo"), "undo"); onClicked: screen.bench.step(true) }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "redo-2"; enabled: screen.bench.can_redo; tip: Look.tip(Look.t("edit.redo"), "redo"); onClicked: screen.bench.step(false) }
            Item { width: 13; height: 36; Rectangle { x: 6; y: 9; width: 1; height: 18; color: Look.line } }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "scissors"; tip: Look.tip(Look.t("edit.cut_at_the_needle"), "split"); onClicked: screen.bench.split() }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "jump"; tip: Look.tip(Look.t("edit.jump_cut"), "jump"); onClicked: screen.bench.jump() }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "map-pin"; tip: Look.tip(Look.t("edit.add_a_marker"), "marker"); onClicked: screen.bench.mark() }
            Key { id: beatKey; anchors.verticalCenter: parent.verticalCenter; icon_: "audio-lines"; tip: Look.tip(Look.t("edit.tap_a_beat"), "beat"); onClicked: { screen.bench.tap(); pulse.restart() }
                Rectangle { id: ring; anchors.fill: parent; radius: 4; color: "transparent"; border.color: Look.accent; opacity: 0; NumberAnimation { id: pulse; target: ring; property: "opacity"; from: 1; to: 0; duration: 220; easing.type: Easing.OutQuad } } }
            Item { width: 13; height: 36; Rectangle { x: 6; y: 9; width: 1; height: 18; color: Look.line } }
            Key { anchors.verticalCenter: parent.verticalCenter; icon_: "magnet"; on: screen.bench.snap; tip: Look.t("edit.snap_to_beats_and"); onClicked: screen.bench.snap = !screen.bench.snap }
            Txt { visible: screen.bench.picked.length > 1; leftPadding: 14; height: 36; small: true; text: Look.t("edit.selected", { n: screen.bench.picked.length }) } }
        Txt { anchors { right: parent.right; rightMargin: 14 } height: 36; small: true; visible: screen.bench.ready && (screen.bench.filled_ < 1 || screen.bench.sound_busy); text: screen.bench.filled_ >= 1 ? Look.t("common.making_the_sound") : Look.t("edit.preparing", { percent: Math.floor(screen.bench.filled_ * 100) }) }
    }
    Timeline { id: lines; bench: screen.bench; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: implicitHeight }
}
