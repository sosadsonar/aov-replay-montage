import QtQuick
import "."

// The kills of a match in little: along the time, those of the own side upwards and those of the other downwards. rows: [[when, ours, theirs], ...]
Canvas {
    id: duel
    property var rows: []
    property real length: 1
    property color colour: Look.text
    property color other: Look.theirs
    onRowsChanged: requestPaint()
    onLengthChanged: requestPaint()
    onWidthChanged: requestPaint()
    onColourChanged: requestPaint()
    onOtherChanged: requestPaint()
    onPaint: {
        const g = getContext("2d"), pitch = 4, up = [], down = []
        g.reset()
        for (const [when, ours, theirs] of rows) { const i = Math.floor(Math.min(when / length, .999) * width / pitch); up[i] = (up[i] || 0) + ours; down[i] = (down[i] || 0) + theirs }
        const top = Math.max(1, ...up.filter((v) => v)), low = Math.max(1, ...down.filter((v) => v)), one = Math.min(4, (height - 1) / (top + low)), middle = Math.round(top * one)
        g.fillStyle = String(Look.edge); g.fillRect(0, middle, width, 1)
        g.fillStyle = colour; up.forEach((v, i) => { if (v) g.fillRect(i * pitch, middle - Math.round(v * one), 3, Math.round(v * one)) })
        g.fillStyle = other; down.forEach((v, i) => { if (v) g.fillRect(i * pitch, middle + 1, 3, Math.round(v * one)) })
    }
}
