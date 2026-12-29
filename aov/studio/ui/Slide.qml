import QtQuick
import QtQuick.Controls.Basic
import "."

// A number that is pulled. good: the advised range, which the brackets on the line hold.
Item {
    id: slide
    property string label: ""
    property real value: 0
    property real from: 0
    property real to: 1
    property real step: .01
    property int digits: 0
    property string unit: ""
    property var good: null
    property string note: ""
    property string back: ""
    property int labels: 88
    signal pulled(real value)
    signal reset()
    readonly property bool outside: good !== null && (value < good[0] - 1e-6 || value > good[1] + 1e-6)
    readonly property bool more: back !== "" || (outside && note !== "")
    function at(v) { return (Math.min(to, Math.max(from, v)) - from) / (to - from) * line.width }
    implicitHeight: more ? 46 : 26
    opacity: enabled ? 1 : .45
    Txt { width: slide.labels; height: 26; text: slide.label; elide: Text.ElideRight }
    Slider {
        id: line
        x: slide.labels + 10; width: slide.width - slide.labels - 74; height: 26; padding: 0
        from: slide.from; to: slide.to; stepSize: slide.step; value: slide.value
        Accessible.name: slide.label; hoverEnabled: true
        onMoved: { slide.pulled(value); value = Qt.binding(() => slide.value) }
        WheelHandler { onWheel: (e) => slide.pulled(Math.min(slide.to, Math.max(slide.from, slide.value + (e.angleDelta.y > 0 ? 1 : -1) * slide.step))) }
        background: Item {
            Rectangle { y: 12; width: parent.width; height: 1; color: Look.edge }
            Rectangle { y: 12; width: slide.at(slide.value); height: 1; color: Look.quiet }
            Repeater { model: slide.good ? 2 : 0
                Item { required property int index; x: slide.at(slide.good[index]) - (index ? 4 : 0); y: 7
                    Rectangle { x: parent.index ? 3 : 0; width: 1; height: 12; color: Look.quiet } Rectangle { width: 4; height: 1; color: Look.quiet } Rectangle { y: 11; width: 4; height: 1; color: Look.quiet } } }
        }
        handle: Rectangle { x: slide.at(slide.value) - 5; y: 8; width: 10; height: 10; radius: 4; color: line.pressed || line.hovered ? Look.glow : Look.accent; Rectangle { visible: line.visualFocus; anchors { fill: parent; margins: -3 } color: "transparent"; border.color: Look.accent; radius: 6 } }
    }
    Txt { anchors.right: parent.right; width: 56; height: 26; horizontalAlignment: Text.AlignRight; color: Look.bright; text: slide.value.toFixed(slide.digits) + slide.unit }
    Row {
        visible: slide.more; x: slide.labels + 10; y: 26; spacing: 10
        Txt { visible: slide.outside; text: slide.note; small: true; color: Look.accent }
        Word { visible: slide.back !== ""; text: slide.back; onClicked: slide.reset() }
    }
}
