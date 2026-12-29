import QtQuick
import QtQuick.Controls.Basic
import "."

// A thin scroll bar.
ScrollBar {
    id: bar
    implicitWidth: 9
    contentItem: Rectangle { implicitWidth: 5; radius: 3; color: bar.pressed ? Look.faint : Look.bar; opacity: bar.size < 1 ? 1 : 0 }
}
