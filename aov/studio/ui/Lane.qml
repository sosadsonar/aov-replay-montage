import QtQuick
import "."

// One row of the timeline: its name at the left stays, what lies in it is as wide as the film.
Rectangle {
    id: lane
    property real high: 40
    property string name: ""
    property real slid: 0                                   // how far the timeline is scrolled
    property alias head: tools.data
    default property alias inside: field.data
    property Item field_: field
    signal scrub(real x, bool first)
    width: parent ? parent.width : 0; height: high; color: Look.well
    Item {
        id: field
        x: 174; width: lane.width - 174; height: parent.height
        MouseArea { anchors.fill: parent; z: -1; preventStealing: true; onPressed: (e) => lane.scrub(e.x, true); onPositionChanged: (e) => { if (pressed) lane.scrub(e.x, false) } }
    }
    Rectangle { x: lane.slid; z: 5; width: 174; height: parent.height; color: Look.panel
        Txt { x: 14; width: 74; height: Math.min(28, parent.height); y: Math.min(6, (parent.height - height) / 2); text: lane.name; font.pixelSize: 13; elide: Text.ElideRight }
        Item { id: tools; anchors.fill: parent }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Look.line } }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.line; z: 6 }
}
