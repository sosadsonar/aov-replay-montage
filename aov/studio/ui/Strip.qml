import QtQuick
import "."

// A piece of film, one picture after another: cells [{src, text, wide, dim}]
Rectangle {
    id: strip
    property var cells: []
    property real needle: -1
    property real total: { let sum = 0; for (const c of cells) sum += c.wide || 1; return Math.max(sum, .001) }
    color: Look.film
    Holes { width: parent.width }
    Row {
        id: row
        anchors { fill: parent; topMargin: 8; bottomMargin: 8; leftMargin: 1; rightMargin: 1 }
        spacing: 2
        Repeater {
            model: strip.cells
            Rectangle {
                id: cell
                required property var modelData
                width: Math.max(1, (row.width + 2) * (modelData.wide || 1) / strip.total - 2); height: row.height
                color: Look.well; clip: true
                Image { anchors.fill: parent; source: cell.modelData.src || ""; fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.height: 270; opacity: cell.modelData.dim ? .4 : 1 }
                Txt { visible: !!cell.modelData.text; text: cell.modelData.text || ""; x: 5; anchors.bottom: parent.bottom; anchors.bottomMargin: 2; font.pixelSize: 12; color: "#fff"; style: Text.Outline; styleColor: "#a0000000" }
            }
        }
    }
    Rectangle { visible: strip.needle >= 0; x: strip.needle * strip.width; y: 4; width: 1; height: parent.height - 8; color: Look.accent }
    Holes { width: parent.width; anchors.bottom: parent.bottom }
}
