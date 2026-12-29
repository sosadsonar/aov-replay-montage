import QtQuick
import "."

// How a move runs from its start to its end, and below it where the picture is at equal moments: close dots are slow, wide gaps are fast.
// Curves without four Bezier numbers come as a table from the skill (bench.eases), so that a formula is written down once.
Canvas {
    id: curve
    property string name: "in_out"
    property var bezier: []
    property bool large: false
    property var table: ({})                                // {name: its height at even steps}
    property color ink: Look.text
    property bool dots: true
    property bool tall: false                               // room above and below for what goes past the end
    readonly property var ready: ({ linear: [.25, .25, .75, .75], in: [.32, 0, .67, 0], out: [.33, 1, .68, 1], in_out: [.65, 0, .35, 1], overshoot: [.34, 1.56, .64, 1] })
    readonly property var points: bezier && bezier.length === 4 ? Array.from(bezier) : ready[name] || null
    readonly property var line: points ? null : table[name] || null
    readonly property real low: large ? (tall ? -.45 : -.08) : line ? Math.min(0, ...line) : 0
    readonly property real high: large ? (tall ? 1.65 : 1.08) : line ? Math.max(1, ...line) : 1
    readonly property real side: large ? 14 : 8
    readonly property real floor_: large ? height - 26 : height - (dots ? 14 : 7)
    readonly property real roof: large ? 6 : dots ? 9 : 7
    function px(v) { return side + v * (width - 2 * side) }
    function py(v) { return floor_ - (v - low) / (high - low) * (floor_ - roof) }
    function run(x) {
        if (x <= 0) return 0
        if (x >= 1) return 1
        if (points) {
            const at = (a, b, u) => 3 * a * u * (1 - u) * (1 - u) + 3 * b * u * u * (1 - u) + u * u * u
            let lo = 0, hi = 1
            for (let n = 0; n < 20; n++) { const u = (lo + hi) / 2; if (at(points[0], points[2], u) < x) lo = u; else hi = u }
            return at(points[1], points[3], (lo + hi) / 2)
        }
        if (!line) return x
        const at = x * (line.length - 1), k = Math.min(line.length - 2, Math.floor(at))
        return line[k] + (line[k + 1] - line[k]) * (at - k)
    }
    onPointsChanged: requestPaint()
    onNameChanged: requestPaint()
    onInkChanged: requestPaint()
    onTallChanged: requestPaint()
    onWidthChanged: requestPaint()
    Connections { target: Look; function onNowChanged() { curve.requestPaint() } }
    onPaint: {
        const g = getContext("2d"); g.reset()
        if (large) {
            g.strokeStyle = String(Look.line); g.lineWidth = 1; g.beginPath()
            for (const v of [0, .25, .5, .75, 1]) { g.moveTo(px(v), roof); g.lineTo(px(v), floor_); g.moveTo(0, py(v)); g.lineTo(width, py(v)) }
            g.stroke()
        }
        const n = large ? 96 : 32
        g.strokeStyle = String(ink); g.lineWidth = large ? 2 : 1.5; g.beginPath()
        for (let i = 0; i <= n; i++) i ? g.lineTo(px(i / n), py(run(i / n))) : g.moveTo(px(0), py(run(0)))
        g.stroke()
        if (!dots) return
        g.fillStyle = String(ink)
        const m = large ? 20 : 12
        for (let i = 0; i <= m; i++) { g.beginPath(); g.arc(px(run(i / m)), height - (large ? 9 : 5), large ? 1.6 : 1.1, 0, 7); g.fill() }
    }
}
