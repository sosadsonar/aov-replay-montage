import QtQuick
import "."

// Thin upright lines, one for every value from 0 to 1.
Canvas {
    id: bars
    property var rows: []
    property color colour: Look.tune
    property real pitch: 3
    property bool middle: false
    onRowsChanged: requestPaint()
    onColourChanged: requestPaint()
    onPitchChanged: requestPaint()
    onPaint: {
        const g = getContext("2d"); g.reset(); g.fillStyle = colour
        rows.forEach((v, i) => { const h = Math.max(1, Math.round(Math.min(1, v) * height)); if (v > 0) g.fillRect(Math.round(i * pitch), middle ? Math.round((height - h) / 2) : height - h, 1, h) })
    }
}
