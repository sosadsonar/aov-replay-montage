import QtQuick

// Something on the timeline that is pulled or clicked. d: how far it was pulled, in points of the lane.
MouseArea {
    id: grab
    property Item lane
    property real d: 0
    property bool moved: false
    property real x0: 0
    signal pulled(real d)
    signal dropped(real d)
    signal picked(bool more)
    preventStealing: true; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
    onPressed: (e) => { x0 = mapToItem(lane, e.x, 0).x; d = 0; moved = false }
    onPositionChanged: (e) => { if (!pressed) return; const now = mapToItem(lane, e.x, 0).x - x0; if (!moved && Math.abs(now) < 3) return; moved = true; d = now; pulled(now) }
    onReleased: (e) => { if (moved) dropped(d); else picked(!!(e.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))); d = 0; moved = false }
    onCanceled: { d = 0; moved = false }
}
