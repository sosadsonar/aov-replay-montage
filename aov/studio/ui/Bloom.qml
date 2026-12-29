import QtQuick
import "."

// From the fights to their shots and back: the shots grow out of the circles of the chosen fights, and shrink into them again.
// What grows is cut out by "mask" (see Main.qml) and lies over the rings, so that of many circles only the common edge is seen.
Item {
    id: bloom
    property var rings: []                                  // [{ x, y, r }], where they start
    property real grown: 0                                  // 0: the circles as they are, 1: they cover everything
    property bool runs: false
    property bool out: true                                 // growing, or shrinking
    readonly property Item mask: cut
    signal done()
    // The mask is there before the first picture; only then what has to be made for the new screen is made, and then it moves.
    function start(some, outwards) { move.stop(); rings = some; out = outwards; grown = outwards ? 0 : 1; runs = true; soon.restart() }
    function stop() { soon.stop(); move.stop(); if (runs) { runs = false; done() } }
    function far(ring) { return Math.hypot(Math.max(ring.x, width - ring.x), Math.max(ring.y, height - ring.y)) + 4 }
    function size(ring, ahead) { return 2 * (ring.r + (far(ring) - ring.r) * Math.min(1, grown * ahead)) }
    Timer { id: soon; interval: 30; onTriggered: move.start() }
    NumberAnimation { id: move; target: bloom; property: "grown"; to: bloom.out ? 1 : 0; duration: bloom.out ? 680 : 520; easing.type: bloom.out ? Easing.InOutCubic : Easing.InOutQuad; onFinished: bloom.stop() }

    component Round: Rectangle { property var ring; property real ahead: 1; property real more: 0; width: bloom.size(ring, ahead) + 2 * more; height: width; radius: width / 2; x: ring.x - width / 2; y: ring.y - width / 2 }
    Item { id: cut; anchors.fill: parent; visible: false; layer.enabled: bloom.runs
        Repeater { model: bloom.runs ? bloom.rings : []; Round { required property var modelData; ring: modelData; color: "#000000" } } }
    Item { parent: bloom.parent; anchors.fill: parent; z: 3                                                                    // the circle itself opens
        Repeater { model: bloom.runs ? bloom.rings : []; Round { required property var modelData; ring: modelData; color: Look.accent; opacity: Math.max(0, 1 - bloom.grown * 7) } } }
    // Two more run ahead of the edge, but not of dozens of circles: that would be a net, not a ring.
    Repeater {
        model: bloom.runs ? bloom.rings : []
        Item {
            id: one
            required property var modelData
            Repeater { model: bloom.rings.length > 8 ? [[1, 4]] : [[1, 4], [1.22, 2], [1.5, 1]]
                Round { required property var modelData; ring: one.modelData; ahead: modelData[0]; more: modelData[0] === 1 ? 3 : 0; color: "transparent"; border.width: modelData[1]; border.color: Look.accent; opacity: (1 - bloom.grown) / modelData[0] } }
        }
    }
}
