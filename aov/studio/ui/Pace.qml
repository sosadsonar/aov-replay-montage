import QtQuick
import "."

// How fast the picture runs through a piece with velocity: the dashed line is even speed.
Canvas {
    id: pace
    property var rows: []
    property bool filled: true
    onRowsChanged: requestPaint()
    onWidthChanged: requestPaint()
    Connections { target: Look; function onNowChanged() { pace.requestPaint() } }
    onPaint: {
        const g = getContext("2d"), top = Math.max(1.2, ...rows), y = (v) => height - 1 - v / top * (height - 4)
        g.reset()
        if (rows.length < 2) return
        g.strokeStyle = String(Look.edge); g.setLineDash([3, 3]); g.beginPath(); g.moveTo(0, y(1)); g.lineTo(width, y(1)); g.stroke(); g.setLineDash([])
        g.beginPath(); rows.forEach((v, i) => { const x = i / (rows.length - 1) * width; if (i) g.lineTo(x, y(v)); else g.moveTo(x, y(v)) })
        g.strokeStyle = String(Look.accent); g.lineWidth = 1.5; g.stroke()
        if (filled) { g.lineTo(width, height); g.lineTo(0, height); g.closePath(); g.globalAlpha = .16; g.fillStyle = String(Look.accent); g.fill() }
    }
}
