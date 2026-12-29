import QtQuick
import QtMultimedia
import Studio
import "."

// One picture of a shot. While it moves the pictures come from ahead.py, which makes them ready before their turn; the one it stops at is read in full.
Item {
    id: roll
    property string source: ""                              // the picture to be seen
    property bool moving: false
    property bool shown: false                              // whether the screen has a picture of this shot
    property string last: ""
    property string held: ""                                // what stands still; it does not follow while the others move, or each would be read for nothing
    function settle() { if (!moving) held = source }
    onSourceChanged: settle()
    Component.onCompleted: settle()
    function load(names, first) { ahead.load(names, first) }
    function show(name) {
        if (name === last && shown) return true
        if (!ahead.show(name)) return false
        last = name; shown = true
        return true
    }
    onMovingChanged: { if (moving) shown = false; settle() }
    Image { id: still; anchors.fill: parent; source: roll.held; fillMode: Image.PreserveAspectFit; asynchronous: true; cache: false; retainWhileLoading: true; sourceSize.width: Math.min(1920, roll.width * 1.2) }
    VideoOutput { id: output; anchors.fill: parent; visible: roll.shown && (roll.moving || still.status === Image.Loading); Component.onCompleted: ahead.attach(output) }
    Ahead { id: ahead }
}
