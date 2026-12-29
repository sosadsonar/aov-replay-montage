import QtQuick
import QtQuick.Controls.Basic
import "."

// Words that can be clicked.
AbstractButton {
    id: word
    implicitWidth: label.implicitWidth; implicitHeight: 20
    hoverEnabled: true; focusPolicy: Qt.TabFocus
    HoverHandler { cursorShape: word.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    contentItem: Txt { id: label; text: word.text; small: true; font.underline: word.enabled; color: !word.enabled ? Look.faint : word.hovered || word.visualFocus ? Look.bright : Look.text }
}
