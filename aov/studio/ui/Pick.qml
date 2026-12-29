import QtQuick
import QtQuick.Controls.Basic
import "."

// A box to choose one of many.
ComboBox {
    id: pick
    implicitHeight: 28; implicitWidth: 150
    font.pixelSize: Look.size
    contentItem: Txt { text: pick.displayText; color: pick.enabled ? Look.text : Look.faint; leftPadding: 9; elide: Text.ElideRight }
    indicator: Image { x: pick.width - 22; y: 7; width: 14; height: 14; source: Look.icon("chevron-down", Look.quiet); sourceSize: Qt.size(28, 28) }
    background: Rectangle { color: Look.room; radius: 4; border.color: pick.visualFocus ? Look.accent : pick.hovered ? Look.rim : Look.edge }
    delegate: ItemDelegate {
        id: row
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : 0; height: 28
        highlighted: pick.highlightedIndex === index
        contentItem: Txt { text: pick.textRole ? row.modelData[pick.textRole] : row.modelData; color: pick.currentIndex === row.index ? Look.accent : Look.text; elide: Text.ElideRight }
        background: Rectangle { color: row.highlighted ? Look.press : "transparent" }
    }
    popup: Popup {
        y: pick.height + 4; width: pick.width; padding: 1; implicitHeight: Math.min(contentItem.implicitHeight + 2, 330)
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: pick.popup.visible ? pick.delegateModel : null; currentIndex: pick.highlightedIndex; ScrollBar.vertical: Bar {} }
        background: Rectangle { color: Look.pop; border.color: Look.edge; radius: 6 }
    }
}
