import QtQuick
import "."

// A piece of text in the size and colour of the window.
Text {
    property bool head: false
    property bool small: false
    color: head ? Look.bright : small ? Look.quiet : Look.text
    font.pixelSize: head ? 15 : small ? 13 : Look.size
    font.weight: head ? Font.DemiBold : Font.Normal
    font.features: ({ "tnum": 1 })
    textFormat: Text.PlainText
    verticalAlignment: Text.AlignVCenter
}
