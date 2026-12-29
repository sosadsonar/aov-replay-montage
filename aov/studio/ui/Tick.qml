import QtQuick
import QtQuick.Controls.Basic
import "."

// A box that is ticked or not.
AbstractButton {
    id: tick
    property bool on: false
    property bool some: false
    property string says: ""
    implicitWidth: 28; implicitHeight: 28
    focusPolicy: Qt.TabFocus; hoverEnabled: true
    Accessible.role: Accessible.CheckBox; Accessible.name: says; Accessible.checked: on
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    contentItem: Item {
        Rectangle {
            anchors.centerIn: parent; width: 16; height: 16; radius: 4
            color: tick.on || tick.some ? Look.accent : "transparent"
            border.color: tick.on || tick.some || tick.visualFocus ? Look.accent : tick.hovered ? Look.bright : Look.faint
            Image { visible: tick.on; anchors.centerIn: parent; source: Look.icon("check", Look.ink); sourceSize: Qt.size(24, 24); width: 12; height: 12 }
            Rectangle { visible: tick.some && !tick.on; anchors.centerIn: parent; width: 8; height: 2; color: Look.ink }
        }
    }
}
