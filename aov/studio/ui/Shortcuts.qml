import QtQuick
import QtQuick.Controls.Basic
import "."

// Every key of the window by what it does. A click on one waits for another key; what had that one before gets the old one, and says so.
FocusScope {
    id: board
    required property var keys                              // keys.py
    property int high: 400
    property string asking: ""                              // what waits for a key
    property string told: ""
    readonly property int wide: 164                         // of every key, whatever stands on it: "Ctrl+Shift+Z, Ctrl+Y" is the longest at the start
    readonly property var lines: ["all", "shots", "edit", "build"].reduce((all, where) => [...all, { head: where }, ...keys.rows.filter((r) => r.where === where)], [])
    signal leave()
    implicitHeight: page.implicitHeight
    onVisibleChanged: { asking = ""; told = ""; if (visible) forceActiveFocus(); else focus = false }
    function ask(what) { asking = asking === what ? "" : what; told = ""; hear.forceActiveFocus() }
    Item {
        id: hear
        focus: true
        Keys.onShortcutOverride: (e) => { e.accepted = board.asking !== "" }
        Keys.onPressed: (e) => {
            e.accepted = board.asking !== "" || e.key === Qt.Key_Escape
            if (board.asking === "") { if (e.accepted) board.leave(); return }
            if (e.key === Qt.Key_Escape) { board.asking = ""; return }
            const what = board.asking, done = board.keys.put(what, e.key, e.modifiers)
            if (!done.done) return
            board.asking = ""
            board.told = done.lost ? Look.t("settings.key_moved", { what: Look.t("keys." + done.lost), key: board.keys.first[done.lost] }) : ""
        }
    }
    Column {
        id: page
        width: parent.width; topPadding: 4; spacing: 10
        ListView {
            id: list
            objectName: "keyList"
            width: parent.width; height: board.high; clip: true; boundsBehavior: Flickable.StopAtBounds; model: board.lines.length
            ScrollBar.vertical: Bar {}
            delegate: Item {
                id: line
                required property int index
                readonly property var one: board.lines[index] || ({ head: "all" })
                readonly property bool waits: !!one.what && board.asking === one.what
                width: list.width; height: one.head ? 34 : 32
                Txt { visible: !!line.one.head; x: 16; height: parent.height; verticalAlignment: Text.AlignBottom; bottomPadding: 6; small: true; text: line.one.head ? Look.t("settings.keys_" + line.one.head) : "" }
                Txt { visible: !line.one.head; x: 16; width: parent.width - 48 - chip.width; height: 32; elide: Text.ElideRight; text: line.one.what ? Look.t("keys." + line.one.what) : "" }
                AbstractButton {
                    id: chip
                    objectName: line.one.what ? "key_" + line.one.what : ""
                    visible: !line.one.head; anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
                    width: board.wide; height: 26; padding: 0; leftPadding: 8; rightPadding: 8; hoverEnabled: true; focusPolicy: Qt.TabFocus
                    Accessible.name: named.text
                    onClicked: board.ask(line.one.what)
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { radius: 4; color: chip.hovered ? Look.hover : Look.room; border.color: line.waits || chip.visualFocus ? Look.accent : Look.edge }
                    contentItem: Txt { id: named; objectName: "named"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 10; elide: Text.ElideRight; color: line.waits ? Look.accent : Look.text
                        text: line.waits ? Look.t("settings.keys_press") : (line.one.keys || []).join(Look.t("common.comma")) }
                }
            }
        }
        Item { x: 16; width: parent.width - 32; height: 40
            Txt { width: parent.width - (back.visible ? back.width + 16 : 0); wrapMode: Text.WordWrap; small: true; color: board.told ? Look.bright : Look.quiet; text: board.told || Look.t("settings.keys_how") }
            Word { id: back; anchors.right: parent.right; visible: board.keys.own; text: Look.t("settings.keys_reset"); onClicked: { board.asking = ""; board.told = ""; board.keys.reset() } } }
    }
}
