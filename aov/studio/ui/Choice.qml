import QtQuick
import QtQuick.Controls.Basic
import "."

// One of a few: options [[value, words, count or "", why it is off or ""], ...]
Flow {
    id: choice
    width: whole
    property var options: []
    property var value
    signal pick(var value)
    spacing: 2
    // As wide as all of them in one line, or a Flow that is not told its width would stand them below one another.
    readonly property real whole: { let sum = 0; for (let i = 0; i < all.count; i++) sum += (all.itemAt(i) ? all.itemAt(i).implicitWidth : 0) + spacing; return Math.max(1, sum) }
    Repeater {
        id: all
        model: choice.options
        AbstractButton {
            id: one
            required property var modelData
            readonly property bool on: modelData[0] === choice.value
            readonly property string why: modelData[3] || ""
            enabled: why === ""
            implicitHeight: 26; implicitWidth: words.implicitWidth + 20
            hoverEnabled: true; focusPolicy: Qt.TabFocus
            Accessible.name: modelData[1]; Accessible.checked: on
            onClicked: choice.pick(modelData[0])
            HoverHandler { id: over; cursorShape: one.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
            background: Rectangle { radius: 4; color: "transparent"; border.color: one.on || one.visualFocus ? Look.accent : "transparent" }
            contentItem: Item { Row { id: words; anchors.centerIn: parent; spacing: 5; opacity: one.enabled ? 1 : .6
                Txt { text: one.modelData[1]; color: one.on ? Look.accent : !one.enabled ? Look.faint : one.hovered ? Look.bright : Look.quiet }
                Txt { visible: text !== ""; text: one.modelData[2] === undefined ? "" : one.modelData[2]; small: true; color: one.on ? Look.accent : Look.quiet } } }
            ToolTip.visible: over.hovered && one.why !== ""; ToolTip.text: one.why; ToolTip.delay: 350
        }
    }
}
