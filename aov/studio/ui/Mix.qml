import QtQuick
import QtQuick.Controls.Basic
import "."

// Loudness, mute and solo of one layer of sound, in the head of its row.
Row {
    id: mix
    property var bench
    property string kind
    readonly property var now: bench.layers.find((l) => l.name === kind) || ({ loud: 1, mute: false, solo: false })
    anchors { right: parent.right; rightMargin: 8 } height: 26; spacing: 2
    Key { width: 22; height: 22; anchors.verticalCenter: parent.verticalCenter; icon_: mix.now.mute ? "volume-x" : "volume-2"; on: mix.now.mute; tip: Look.t("mix.mute"); onClicked: mix.bench.mute(mix.kind) }
    AbstractButton { id: solo; width: 18; height: 26; hoverEnabled: true; Accessible.name: Look.t("mix.solo"); onClicked: mix.bench.alone(mix.kind); contentItem: Txt { text: "S"; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; color: mix.now.solo ? Look.accent : solo.hovered ? Look.bright : Look.quiet }
        ToolTip.visible: hovered; ToolTip.delay: 350; ToolTip.text: Look.t("mix.hear_only_this_layer") }
    Slider { id: line; width: 44; height: 26; padding: 0; from: 0; to: 1.5; value: mix.now.loud; focusPolicy: Qt.NoFocus; Accessible.name: Look.t("mix.volume")
        onMoved: { mix.bench.loud(mix.kind, value); value = Qt.binding(() => mix.now.loud) }
        background: Item { Rectangle { y: 12; width: parent.width; height: 1; color: Look.edge } Rectangle { y: 12; height: 1; width: line.visualPosition * parent.width; color: Look.quiet } }
        handle: Rectangle { x: line.visualPosition * (line.width - 3); y: 7; width: 3; height: 11; color: line.hovered || line.pressed ? Look.bright : Look.text }
        ToolTip.visible: hovered || pressed; ToolTip.delay: 350; ToolTip.text: Math.round(mix.now.loud * 100) + "%" }
}
