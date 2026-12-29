import QtQuick
import QtQuick.Controls.Basic
import "."

// A button. go: the one main button of a screen; icon: a drawing, whose words come as a tip.
Button {
    id: key
    property bool go: false
    property string icon_: ""
    property string tip: ""
    property bool on: false
    readonly property bool bare: icon_ !== "" && text === ""
    readonly property color ink: !enabled ? (go ? Look.sleep_ink : bare ? Look.off : Look.faint) : go ? Look.ink : on ? Look.accent : Look.text
    implicitWidth: bare ? 28 : row.implicitWidth + 28
    implicitHeight: bare ? 28 : 30
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: text || tip
    HoverHandler { cursorShape: key.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 7
            Image { visible: key.icon_ !== ""; source: visible ? Look.icon(key.icon_, key.ink) : ""; sourceSize: Qt.size(32, 32); width: 16; height: 16; anchors.verticalCenter: parent.verticalCenter }
            Txt { visible: key.text !== ""; text: key.text; color: key.ink; font.weight: key.go ? Font.DemiBold : Font.Normal; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    background: Rectangle {
        radius: 4
        color: key.go ? (!key.enabled ? Look.sleep : key.hovered ? Look.glow : Look.accent) : !key.enabled ? "transparent" : key.down ? Look.press : key.hovered ? (key.bare ? Look.hover : Look.hover) : "transparent"
        border.width: key.bare || key.go ? 0 : 1
        border.color: !key.enabled ? Look.line : key.on ? Look.accent : key.hovered ? Look.rim : Look.edge
        Rectangle { visible: key.visualFocus; anchors { fill: parent; margins: -3 } color: "transparent"; border.color: Look.accent; radius: 6 }
    }
    ToolTip { visible: key.tip !== "" && key.hovered; delay: 350; padding: 0; contentItem: Txt { text: key.tip; small: true; color: Look.text; leftPadding: 9; rightPadding: 9; topPadding: 4; bottomPadding: 4 }
        background: Rectangle { color: Look.pop; border.color: Look.edge; radius: 6 } }
}
