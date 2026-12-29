import QtQuick
import QtQuick.Controls.Basic
import "."

// Pages beside one another: options [[value, words], ...]. The line under the one that is open slides to the next, as under the steps of the window.
Item {
    id: tabs
    property var options: []
    property var value
    signal pick(var value)
    implicitWidth: row.width; implicitHeight: 40
    readonly property int at: tabs.options.findIndex((t) => t[0] === value)
    Row {
        id: row
        height: parent.height; spacing: 22
        Repeater {
            id: all
            model: tabs.options
            AbstractButton {
                id: one
                required property var modelData
                required property int index
                readonly property bool on: index === tabs.at
                width: name.implicitWidth; height: tabs.height; hoverEnabled: true; focusPolicy: Qt.TabFocus
                objectName: "tab_" + modelData[0]
                Accessible.name: modelData[1]; Accessible.checked: on
                onClicked: tabs.pick(modelData[0])
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                contentItem: Item { Txt { id: name; anchors.centerIn: parent; text: one.modelData[1]; font.weight: Font.DemiBold; color: one.on ? Look.bright : one.hovered || one.visualFocus ? Look.text : Look.quiet } }
            }
        }
    }
    Rectangle {
        id: line
        objectName: "tabLine"
        property bool placed: false                         // the first time it is simply there
        readonly property Item over: all.count > 0 && tabs.at >= 0 ? all.itemAt(tabs.at) : null
        anchors.bottom: parent.bottom; height: 2; color: Look.accent; visible: !!over
        x: over ? over.x : 0; width: over ? over.width : 0
        Behavior on x { enabled: line.placed; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: line.placed; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Timer { running: line.visible; interval: 300; onTriggered: line.placed = true }
    }
}
