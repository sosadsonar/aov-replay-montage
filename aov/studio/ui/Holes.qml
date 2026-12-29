import QtQuick
import "."

// The holes along the edge of a film.
Item {
    height: 8; clip: true
    Row { Repeater { model: Math.max(0, Math.ceil(parent.parent.width / 11)); Item { width: 11; height: 8; Rectangle { x: 3; y: 2; width: 5; height: 4; radius: .8; color: Look.holes } } } }
}
