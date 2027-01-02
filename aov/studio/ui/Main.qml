import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import "."

// The window: the row of steps, the languages, and the screen of the step.
ApplicationWindow {
    id: window
    required property var work
    required property var bench
    required property var takes
    required property bool bare                            // no frame from outside: the row of steps is its title bar, see app.py
    required property var terms                            // names.json: techniques, their values, eases
    readonly property var names: ({ match: Look.t("main.match"), fight: Look.t("main.fight"), shots: Look.t("main.shots"), build: Look.t("common.render"),
                                   edit: Look.t("main.timeline") })
    readonly property var screens: ({ match: "Match.qml", fight: "Fights.qml", shots: "Shots.qml", build: "Build.qml", edit: "Edit.qml" })
    width: 1440; height: 860; minimumWidth: 1100 + 2 * rim; minimumHeight: 680 + 2 * rim
    visible: true
    title: work.title ? work.title + " - AoV Montage" : "AoV Montage"
    readonly property bool sheet: bare && Qt.platform.os === "windows"      // Windows cuts the corners and draws the shadow, see frame.py
    flags: sheet ? Qt.Window | Qt.FramelessWindowHint : Qt.Window
    color: bare && !sheet ? "transparent" : Look.room      // where it has its own buttons it has its own round corners too
    property int rim: 0                                    // room left around it for its shadow, see frame.py
    font.family: Look.words["@meta"]?.font ?? "Montage Sans"
    font.pixelSize: Look.size
    // Of the short words beside the mouse and of marked text. Set here: a palette given to the application in Python does not reach the controls.
    palette { toolTipBase: Look.pop; toolTipText: Look.text; dark: Look.edge; highlight: Look.chosen; highlightedText: Look.bright }
    Binding { target: Look; property: "words"; value: window.work.words }
    Binding { target: Look; property: "keys"; value: window.work.keys.first }
    Binding { target: Look; property: "pictured"; value: window.work.pictured }
    Binding { target: Look; property: "now"; value: window.work.colours }
    Binding { target: Look; property: "round"; value: window.bare && !window.sheet && !window.large ? 12 : 0 }

    readonly property bool large: visibility === Window.Maximized || visibility === Window.FullScreen
    function widen() { if (large) showNormal(); else showMaximized() }
    // It lies above the desktop, higher when one works in it. Filling the screen it has neither corners nor shadow.
    RectangularShadow {
        anchors.fill: floor; visible: window.rim > 0; radius: floor.radius; color: "#000000"; opacity: window.active ? .55 : .35
        blur: window.active ? 30 : 16; offset.y: window.active ? 6 : 2
        Behavior on blur { NumberAnimation { duration: 160 } }
        Behavior on offset.y { NumberAnimation { duration: 160 } }
        Behavior on opacity { NumberAnimation { duration: 160 } }
    }
    Rectangle { id: floor; objectName: "floor"; anchors { fill: parent; margins: window.rim } color: Look.room; radius: Look.round }
    // Its edges: a line, and what is pulled to make the window larger or smaller; most of that lies outside the line.
    Item {
        id: edges
        readonly property int out: Math.min(8, window.rim)
        parent: window.contentItem.parent; anchors { fill: parent; margins: window.rim - out } z: 1000; visible: window.bare && !window.large
        Rectangle { visible: !window.sheet; anchors { fill: parent; margins: edges.out } color: "transparent"; border.color: Look.line; radius: Look.round }
        Repeater {
            model: [Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge, Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge, Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge]
            MouseArea {
                required property int modelData
                required property int index
                readonly property int thick: (index < 4 ? edges.out ? 3 : 5 : 10) + edges.out
                x: modelData & Qt.RightEdge ? parent.width - thick : 0; y: modelData & Qt.BottomEdge ? parent.height - thick : 0
                width: modelData & (Qt.LeftEdge | Qt.RightEdge) ? thick : parent.width; height: modelData & (Qt.TopEdge | Qt.BottomEdge) ? thick : parent.height
                cursorShape: [Qt.SizeHorCursor, Qt.SizeHorCursor, Qt.SizeVerCursor, Qt.SizeVerCursor, Qt.SizeFDiagCursor, Qt.SizeFDiagCursor, Qt.SizeBDiagCursor, Qt.SizeBDiagCursor][index]
                onPressed: window.startSystemResize(modelData)
            }
        }
    }

    Item {
        id: inside
        anchors.fill: floor
        Rectangle {
            id: bar
            width: parent.width; height: 41; color: Look.room; topLeftRadius: Look.round; topRightRadius: Look.round
            DragHandler { enabled: window.bare; target: null; onActiveChanged: if (active) window.startSystemMove() }
            TapHandler { enabled: window.bare; onDoubleTapped: window.widen() }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.line }
            Txt { x: 16; height: 40; text: "AoV Montage"; color: Look.bright; font.weight: Font.DemiBold }
            Row {
                id: steps
                property Item here: null                       // the step one is at
                anchors.horizontalCenter: parent.horizontalCenter
                Repeater {
                    model: window.work.mode === "video" ? ["match", "edit"] : ["match", "fight", "shots", "build", "edit"]
                    AbstractButton {
                        id: step
                        required property string modelData
                        readonly property bool on: modelData === window.work.step
                        onOnChanged: if (on) steps.here = step
                        Component.onCompleted: if (on) steps.here = step
                        enabled: window.work.steps.includes(modelData)
                        width: name.implicitWidth + 30; height: 40; hoverEnabled: true; focusPolicy: Qt.TabFocus
                        Accessible.name: window.names[modelData]
                        onClicked: window.work.go(modelData)
                        HoverHandler { cursorShape: step.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
                        contentItem: Item { Txt { id: name; anchors.centerIn: parent; text: window.names[step.modelData]; color: step.on ? Look.accent : !step.enabled ? Look.faint : step.hovered ? Look.bright : Look.quiet } }
                        background: Item { Rectangle { visible: step.visualFocus && !step.on; anchors.bottom: parent.bottom; width: parent.width; height: 2; color: Look.accent } }
                    }
                }
            }
            // The line under the step one is at slides to the next one.
            Rectangle {
                id: under
                objectName: "under"
                property bool placed: false                    // the first time it is simply there
                visible: !!steps.here; anchors.bottom: parent.bottom; height: 2; color: Look.accent
                x: steps.x + (steps.here ? steps.here.x : 0); width: steps.here ? steps.here.width : 0
                Behavior on x { enabled: under.placed; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                Behavior on width { enabled: under.placed; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                Timer { running: under.visible; interval: 300; onTriggered: under.placed = true }
            }
            Row {
                anchors { right: parent.right; rightMargin: window.bare ? 6 : 12 }
                height: 40; spacing: 4
                Key { objectName: "gear"; anchors.verticalCenter: parent.verticalCenter; icon_: "settings"; on: settings.opened; tip: settings.opened ? "" : Look.t("settings.title"); onClicked: settings.opened ? settings.close() : settings.open() }
                Item { visible: window.bare; width: 14; height: 40; Rectangle { x: 7; y: 13; width: 1; height: 14; color: Look.line } }
                Repeater {
                    model: window.bare ? ["minus", window.large ? "copy" : "square", "x"] : []
                    Key { required property string modelData; required property int index; anchors.verticalCenter: parent.verticalCenter; icon_: modelData; focusPolicy: Qt.NoFocus
                        tip: Look.t(["window.minimise", window.large ? "window.restore" : "window.maximise", "window.close"][index]); onClicked: index === 0 ? window.showMinimized() : index === 1 ? window.widen() : window.close() }
                }
            }
        }
        Item {
            id: body
            anchors { fill: parent; topMargin: bar.height }
            Settings { room: inside.height; id: settings; objectName: "settings"; work: window.work; x: body.width - width - 8; y: 6 }
            // Every screen stays as it was left; it is made when it is needed first.
            Repeater {
                id: pages
                model: ["match", "fight", "shots", "build", "edit"]
                Loader {
                    id: page
                    required property string modelData
                    readonly property bool on: window.work.step === modelData
                    property bool was: false
                    onOnChanged: if (on) { was = true; Qt.callLater(() => item && item.forceActiveFocus()) }
                    Component.onCompleted: was = on
                    anchors.fill: parent; visible: on || bloom.runs && (modelData === "fight" || modelData === "shots"); active: was; source: was ? window.screens[modelData] : ""
                    z: modelData === "shots" ? 2 : 0
                    Rectangle { z: -1; anchors.fill: parent; visible: bloom.runs && page.modelData === "shots"; color: Look.room; bottomLeftRadius: Look.round; bottomRightRadius: Look.round }      // or the fights show through its gaps
                    layer.enabled: bloom.runs && modelData === "shots"
                    layer.effect: MultiEffect { maskEnabled: true; maskSource: bloom.mask; maskThresholdMin: .5; maskSpreadAtMin: 1 }
                }
            }
            Bloom { id: bloom; objectName: "bloom"; z: 1; anchors.fill: parent; onRunsChanged: window.takes.wait(runs); onDone: { const page = pages.itemAt(window.work.step === "shots" ? 2 : 1); if (page && page.on && page.item) page.item.forceActiveFocus() } }
            // What went wrong, in one line, until it is clicked away.
            Rectangle {
                z: 4; visible: window.work.text !== ""
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 18 }
                width: Math.min(words.implicitWidth + 58, parent.width - 80); height: 38; radius: 6; color: Look.pop; border.color: Look.accent
                Txt { id: words; anchors { fill: parent; leftMargin: 14; rightMargin: 40 } text: ({ "no-abch": Look.t("main.the_abch_file_beside"), "no-abc": Look.t("main.the_abc_file_beside"), "no-project": Look.t("main.not_a_project"), newer: Look.t("main.made_with_a_newer"), "no-file": Look.t("main.cannot_open_this"),
                                    "no-memory": Look.t("build.memory_ran_out"), "little-memory": Look.t("build.little_memory") })[window.work.text] || (window.work.text.startsWith("shots.") ? Look.t(window.work.text) : window.work.text); elide: Text.ElideRight }
                Key { anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter } icon_: "x"; onClicked: window.work.tell("") }
            }
        }
    }
    property string last: ""
    Component.onCompleted: last = work.step
    Connections {
        target: window.work
        function onSteered() {
            const from = window.last, to = window.work.step
            window.last = to
            if (from === to) return
            const fights = pages.itemAt(1), rings = (from === "fight" && to === "shots" || from === "shots" && to === "fight") && fights && fights.item ? fights.item.rings() : []
            if (rings.length) bloom.start(rings, to === "shots"); else bloom.stop()
        }
    }
    Connections { target: window.bench; function onSaid() { if (window.bench.text !== "") window.work.tell(window.bench.text) } }
}
