import QtQuick
import QtQuick.Controls.Basic
import "."

// A small menu: rows [[words, what it does, off], ...]
Popup {
    id: pop
    property var rows: []
    padding: 4
    background: Rectangle { color: Look.pop; border.color: Look.edge; radius: 6 }
    contentItem: Column {
        Repeater { model: pop.rows
            AbstractButton { id: one; required property var modelData; width: Math.max(200, label.implicitWidth + 24); height: 28; enabled: !modelData[2]; hoverEnabled: true
                onClicked: { pop.close(); modelData[1]() }
                background: Rectangle { radius: 4; color: one.hovered ? Look.press : "transparent" }
                contentItem: Txt { id: label; leftPadding: 8; text: one.modelData[0]; color: one.enabled ? Look.text : Look.faint } } }
    }
}
