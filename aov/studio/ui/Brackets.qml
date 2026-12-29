import QtQuick
import "."

// A pair of square brackets around a stretch of time.
Item {
    id: pair
    property color colour: Look.quiet
    property real thick: 1
    property int lip: 5
    Repeater {
        model: 2
        Item {
            id: one
            required property int index
            x: index ? pair.width - pair.lip : 0; width: pair.lip; height: pair.height
            Rectangle { x: one.index ? pair.lip - width : 0; width: pair.thick; height: parent.height; color: pair.colour }
            Rectangle { width: parent.width; height: pair.thick; color: pair.colour }
            Rectangle { y: parent.height - height; width: parent.width; height: pair.thick; color: pair.colour }
        }
    }
}
