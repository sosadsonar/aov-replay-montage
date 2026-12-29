import QtQuick
import QtQuick.Controls.Basic
import "."

// What holds for the whole app, in three pages of the same size. It covers one side only: the mouse over a palette shows it on everything that is still in
// view, a click keeps it.
Popup {
    id: settings
    required property var work
    property int room: 900                                  // how high the window is
    property var all: []
    property string kind: "first"                           // first, dark, light
    property string sought: ""
    readonly property var some: { const s = sought.trim().toLowerCase(); return s ? all.filter((p) => p.name.toLowerCase().includes(s)) : all.filter((p) => kind === "first" ? p.first : p.dark === (kind === "dark")) }
    readonly property var worn: all.find((p) => p.name === work.palette) || null
    readonly property int inside: width - 32
    padding: 0; width: 404; focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onAboutToShow: if (!all.length) all = work.palettes()
    readonly property var pages: ["look", "keys", "app"]
    property string page: "look"
    readonly property int high: Math.max(300, Math.min(560, room - 130))      // of a page
    onClosed: { later.name = ""; later.stop(); work.try_look("", "") }
    function over(name, accent, inside) { if (inside) { later.name = name; later.accent = accent; later.restart() } else if (later.name === name && later.accent === accent) { later.name = ""; later.accent = ""; later.restart() } }
    Timer { id: later; property string name: ""; property string accent: ""; interval: 50; onTriggered: settings.work.try_look(name, accent) }
    background: Rectangle { color: Look.pop; border.color: Look.edge; radius: 8 }

    contentItem: Item {
        implicitHeight: 48 + settings.high
        Tabs { id: heads; x: 16; y: 4; value: settings.page; options: [["look", Look.t("settings.look")], ["keys", Look.t("settings.keys")], ["app", Look.t("settings.app")]]; onPick: (v) => settings.page = v }
        Key { anchors { right: parent.right; rightMargin: 8 } y: 9; icon_: "x"; onClicked: settings.close() }
        Rectangle { y: 44; width: settings.width; height: 1; color: Look.line }
        // The pages stand side by side and slide with the line above them.
        Item {
            y: 45; width: settings.width; height: settings.high + 3; clip: true
            Item {
                objectName: "slide"
                x: -settings.pages.indexOf(settings.page) * settings.width
                Behavior on x { enabled: settings.opened; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                component Page: Item { required property string name; x: settings.pages.indexOf(name) * settings.width; width: settings.width; height: settings.high; enabled: settings.page === name; visible: enabled || slides.running }
                Page { name: "look"
                    Column { y: 14; spacing: 12
                    Rectangle { x: 16; width: settings.inside; height: 30; radius: 4; color: Look.room; border.color: seek.activeFocus ? Look.accent : Look.edge
                        Image { x: 9; y: 8; width: 14; height: 14; source: Look.icon("search", Look.quiet); sourceSize: Qt.size(28, 28) }
                        TextField { id: seek; objectName: "seek"; anchors { fill: parent; leftMargin: 26; rightMargin: 6 } background: null; color: Look.text; font.pixelSize: Look.size; verticalAlignment: Text.AlignVCenter; selectByMouse: true; selectionColor: Look.chosen; selectedTextColor: Look.bright
                            Accessible.name: placeholderText; placeholderText: Look.t("settings.seek", { n: settings.all.length }); placeholderTextColor: Look.quiet; onTextChanged: settings.sought = text } }
                    Choice { visible: settings.sought.trim() === ""; x: 10; value: settings.kind; options: [["first", Look.t("settings.well_known")], ["dark", Look.t("settings.dark")], ["light", Look.t("settings.light")]]; onPick: (v) => settings.kind = v }
                    GridView {
                        id: grid
                        objectName: "palettes"
                        x: 16; width: settings.inside; height: settings.high - 146; cellWidth: width / 2; cellHeight: 76; clip: true; boundsBehavior: Flickable.StopAtBounds
                        model: settings.some.length
                        ScrollBar.vertical: Bar {}
                        delegate: AbstractButton {
                            id: tile
                            required property int index
                            readonly property var p: settings.some[index] || ({ name: "", back: Look.room, fore: Look.text, colours: [], dark: true })
                            readonly property bool on: p.name === settings.work.palette
                            width: grid.cellWidth - 8; height: 68; hoverEnabled: true; focusPolicy: Qt.TabFocus; Accessible.name: p.name; Accessible.checked: on
                            onHoveredChanged: settings.over(p.name, "", hovered)
                            onClicked: settings.work.wear_look(p.name, "")
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            background: Rectangle { radius: 6; color: tile.p.back; border.width: tile.on ? 2 : 1; border.color: tile.on || tile.visualFocus ? Look.accent : tile.hovered ? Look.rim : Look.edge }
                            contentItem: Item {
                                Txt { x: 10; y: 8; width: parent.width - 20; height: 22; text: tile.p.name; small: true; color: tile.p.fore; elide: Text.ElideRight }
                                Row { x: 10; y: 38; spacing: 5; Repeater { model: tile.p.colours; Rectangle { required property string modelData; width: 16; height: 16; radius: 8; color: modelData } } } }
                        }
                        Txt { visible: settings.some.length === 0; width: parent.width; height: 60; small: true; horizontalAlignment: Text.AlignHCenter; text: Look.t("settings.none_found") }
                    }
                    Item { x: 16; width: settings.inside; height: 26
                        Txt { height: 26; text: Look.t("settings.accent") }
                        Row { anchors.right: parent.right; spacing: 6
                            Repeater { model: settings.worn ? ["", "red", "yellow", "green", "cyan", "blue", "magenta"] : []
                                AbstractButton { id: dot; required property string modelData; required property int index; readonly property bool on: settings.work.accent === modelData; width: 26; height: 26; hoverEnabled: true; focusPolicy: Qt.TabFocus
                                    Accessible.name: modelData === "" ? Look.t("settings.accent_own") : modelData; Accessible.checked: on
                                    onHoveredChanged: settings.over(settings.work.palette, modelData, hovered); onClicked: settings.work.wear_look(settings.work.palette, modelData)
                                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                                    ToolTip.visible: hovered && modelData === ""; ToolTip.delay: 350; ToolTip.text: Look.t("settings.accent_own")
                                    contentItem: Item {
                                        Rectangle { anchors.centerIn: parent; width: 26; height: 26; radius: 13; color: "transparent"; border.color: dot.on || dot.visualFocus ? Look.bright : "transparent" }
                                        Rectangle { visible: dot.modelData !== ""; anchors.centerIn: parent; width: 16; height: 16; radius: 8; color: dot.index > 0 && settings.worn ? settings.worn.colours[dot.index - 1] : "transparent" }
                                        Txt { visible: dot.modelData === ""; anchors.centerIn: parent; text: "A"; small: true; color: dot.on ? Look.bright : Look.quiet } } } } } }
                    } }
                Page { name: "keys"
                    Shortcuts { visible: settings.page === "keys"; width: settings.width; keys: settings.work.keys; high: settings.high - 62; onLeave: settings.close() } }
                Page { name: "app"
                    // What stands at the right ends where the line under it ends: a Row leaves out what is hidden; over: how much emptier the last thing in it is than it looks.
                    component Set: Item { property string says; property int over: 0; default property alias inside: seat.data; x: 16; width: settings.inside; height: 44
                        Txt { height: 43; width: parent.width - seat.width - 12; text: parent.says; elide: Text.ElideMiddle } Row { id: seat; objectName: "seat"; anchors { right: parent.right; rightMargin: -parent.over } height: 43 }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.soft } }
                    Column { y: 6
                        Set { says: Look.t("settings.language"); over: 12; Choice { y: 8; value: settings.work.lang; options: settings.work.tongues.map((t) => [t.code, t.name]); onPick: (v) => settings.work.lang = v } }
                        Set { says: Look.t("settings.hovering"); over: 6; Tick { y: 8; on: settings.work.hovering; says: Look.t("settings.hovering"); onClicked: settings.work.hovering = !settings.work.hovering } }
                        Set { says: Look.t("settings.lab", { path: settings.work.lab }); Word { y: 12; text: Look.t("settings.show"); onClicked: settings.work.show_folder("lab") } }
                        Set { says: Look.t("settings.version", { version: settings.work.version }); Word { y: 12; text: Look.t("settings.licence"); onClicked: settings.work.show_licence() } }
                        // The programs it needs. What may not be passed on with the app is fetched here, the large ones have installers of their own.
                        Txt { x: 16; height: 40; head: true; verticalAlignment: Text.AlignBottom; bottomPadding: 6; text: Look.t("settings.tools") }
                        Repeater { model: settings.work.tools
                            Set { id: tool; required property var modelData; readonly property bool here: modelData.path !== ""; readonly property var part: settings.work.getting[modelData.name]
                                says: Look.t("settings.tool_" + modelData.name)
                                Txt { visible: tool.here; y: 12; small: true; text: Look.t("settings.tool_here") }
                                Word { visible: !tool.here; enabled: tool.part === undefined; y: 12
                                    text: tool.part !== undefined ? Look.t("settings.tool_coming", { percent: Math.round(tool.part * 100) }) : Look.t(tool.modelData.get ? "settings.tool_get" : "settings.tool_page"); onClicked: settings.work.get_tool(tool.modelData.name) } } } } }
            }
            Timer { id: slides; interval: 240 }
        }
    }
    onPageChanged: slides.restart()
}
