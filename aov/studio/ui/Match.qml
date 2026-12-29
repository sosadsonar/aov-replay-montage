import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "."

// The first screen: matches to choose from, videos instead of a match, or a project to open again.
Item {
    id: screen
    readonly property var work: window.work
    readonly property var now: work.matches.find((m) => m.match === work.match) || null
    readonly property string state_: now ? now.state : ""

    FileDialog { id: abc; nameFilters: ["Replay (*.abc)"]; onAccepted: screen.work.take(selectedFile) }
    FileDialog { id: videos; fileMode: FileDialog.OpenFiles; nameFilters: ["Video (*.mp4 *.mov *.mkv *.webm)"]; onAccepted: screen.work.videos(selectedFiles) }
    FileDialog { id: project; currentFolder: screen.work.films_folder; nameFilters: [Look.t("match.project") + " (*.aovm *.json)"]; onAccepted: screen.work.open(selectedFile) }
    Shortcut { sequences: screen.work.keys.plain.open; enabled: screen.visible; onActivated: project.open() }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
            Item {
                Layout.fillWidth: true; Layout.fillHeight: true
                Image { anchors { fill: parent; margins: 16 } fillMode: Image.PreserveAspectCrop; asynchronous: true; opacity: .7; source: screen.work.map }
                Image { id: splash; anchors { fill: parent; margins: 16 } fillMode: Image.PreserveAspectCrop; visible: implicitWidth > 1
                    source: screen.now ? Look.art("splash", screen.now.hero, screen.now.skin) : ""; sourceSize: Qt.size(1400, 1400) }
                // A skin nobody has a picture of: the hero as everybody knows them, and a word about it.
                Image { id: first; readonly property bool needed: !!screen.now && screen.now.skin !== "0" && splash.status === Image.Ready && !splash.visible
                    anchors { fill: parent; margins: 16 } fillMode: Image.PreserveAspectCrop; visible: needed && implicitWidth > 1; source: needed ? Look.art("splash", screen.now.hero, "0") : ""; sourceSize: Qt.size(1400, 1400)
                    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: lacks.height + 20; color: Look.veil
                        Txt { id: lacks; x: 14; y: 10; width: parent.width - 28; wrapMode: Text.Wrap; text: Look.t("match.no_splash") } } }
                Image { anchors { left: splash.left; bottom: splash.bottom; margins: 14 } height: 64; fillMode: Image.PreserveAspectFit; visible: splash.visible && implicitWidth > 1
                    source: screen.now ? Look.art("label", screen.now.hero, screen.now.skin) : ""; sourceSize: Qt.size(256, 256) }
            }
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Look.line }
            Rectangle {
                Layout.preferredWidth: 452; Layout.fillHeight: true; color: Look.panel; bottomRightRadius: Look.round
                ColumnLayout {
                    anchors { fill: parent; topMargin: 15; bottomMargin: 15; leftMargin: 16; rightMargin: 16 }
                    spacing: 11
                    RowLayout {
                        Txt { head: true; text: Look.t("match.replays"); Layout.fillWidth: true }
                        Txt { small: true; text: ({ yes: Look.t("match.phone_connected"), look: Look.t("match.looking_for_a_phone"), ask: Look.t("match.allow_on_the_phone"),
                                                       blind: Look.t("match.phone_not_readable") })[screen.work.phone_state] || Look.t("match.no_phone") }
                    }
                    Choice {
                        objectName: "phones"
                        Layout.fillWidth: true; visible: screen.work.phone_list.length > 1; enabled: !screen.work.fetching && !screen.work.preparing
                        value: screen.work.phone_used; options: screen.work.phone_list.map((p) => [p.serial, p.name]); onPick: (v) => screen.work.use_phone(v)
                    }
                    RowLayout {
                        id: cable
                        readonly property int fresh: screen.work.phone_new
                        readonly property bool looks: screen.work.peeking || (fresh < 0 && screen.work.phone_state === "yes")
                        visible: screen.work.phone_state === "yes" || screen.work.phone_state === "blind"; spacing: 10
                        Txt { Layout.fillWidth: true; elide: Text.ElideRight; color: cable.fresh > 0 ? Look.bright : Look.quiet
                            text: screen.work.fetching ? Look.t("match.copying") : cable.looks ? Look.t("match.looking_for_new_replays") : cable.fresh > 0 ? Look.t("match.new_on_the_phone", { n: cable.fresh })
                                : cable.fresh === 0 ? Look.t("match.nothing_new_on_the") : "" }
                        Key { visible: cable.fresh > 0; enabled: !screen.work.fetching; text: Look.t("match.copy_to_this_pc"); onClicked: screen.work.fetch() }
                        Key { visible: cable.fresh <= 0; enabled: !cable.looks && !screen.work.fetching; text: Look.t("match.check_again"); onClicked: screen.work.again() }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Look.line }
                    ListView {
                        id: list
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.topMargin: -11; clip: true
                        model: screen.work.matches.length; reuseItems: true; boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: Bar {}
                        readonly property int at: screen.work.matches.findIndex((m) => m.match === screen.work.match)
                        onAtChanged: Qt.callLater(() => positionViewAtIndex(at, ListView.Contain))
                        delegate: AbstractButton {
                            id: row
                            required property int index
                            readonly property var one: screen.work.matches[index] || ({ bouts: [], hero: "", length: 0, start: 0, state: "", share: 0 })
                            readonly property bool on: one.match === screen.work.match
                            readonly property color ink: one.state === "ready" ? Look.text : Look.quiet
                            width: list.width - 9; height: 43; hoverEnabled: true; focusPolicy: Qt.TabFocus
                            Accessible.name: one.hero + " " + Look.clock(one.length)
                            onClicked: screen.work.select(one.match)
                            onDoubleClicked: if (one.state === "ready") screen.work.enter()
                            background: Rectangle { color: row.hovered ? Look.pop : "transparent"; border.color: row.on || row.visualFocus ? Look.accent : "transparent"
                                Rectangle { visible: !row.on; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.soft } }
                            contentItem: RowLayout {
                                spacing: 10
                                Image { Layout.leftMargin: 10; Layout.preferredWidth: 28; Layout.preferredHeight: 28; source: Look.face({ name: row.one.hero, skin: row.one.skin }); sourceSize: Qt.size(56, 56); opacity: row.one.state === "ready" ? 1 : .55 }
                                Txt { Layout.preferredWidth: 78; text: row.one.hero; color: row.one.state === "ready" ? Look.bright : Look.text; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                Txt { Layout.preferredWidth: 36; text: Look.clock(row.one.length); color: row.ink }
                                Item {
                                    Layout.fillWidth: true; Layout.preferredHeight: 20
                                    Txt { visible: row.one.state !== "ready" && row.one.state !== "work"; anchors.fill: parent; small: true; text: new Date(row.one.start * 1000).toLocaleString(Qt.locale(), "dd/MM hh:mm") }
                                    Duel { anchors.fill: parent; visible: row.one.state === "ready"; rows: row.one.bouts; length: row.one.length }
                                    Rectangle { visible: row.one.state === "work"; y: 9; width: parent.width; height: 2; color: Look.line; Rectangle { height: 2; width: parent.width * row.one.share; color: Look.accent } }
                                }
                                Txt { Layout.rightMargin: 10; color: row.ink; font.pixelSize: 13
                                    text: row.one.state === "ready" ? (row.one.fights < 0 ? "…" : Look.t("common.fights", { n: row.one.fights }))
                                        : row.one.state === "work" ? (row.one.waits ? Look.t("match.waiting") : Look.t("match.analysing", { percent: Math.round(row.one.share * 100) }))
                                        : row.one.state === "new" ? Look.t("match.not_analysed") : row.one.state === "phone" ? Look.t("match.on_the_phone") : row.one.state === "bare" ? Look.t("match.game_files_missing") : Look.t("match.not_supported_yet") }
                            }
                        }
                        Txt { visible: list.count === 0; anchors.centerIn: parent; small: true; width: 330; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter
                            text: Look.t("match.no_replays_yet_connect") }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; Layout.topMargin: -11; color: Look.line }
                    // Without the files of the game a replay cannot be played, however it came here.
                    Txt { objectName: "bare"; visible: screen.work.missing.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; verticalAlignment: Text.AlignTop; color: Look.accent
                        text: Look.t(screen.work.needs_phone ? "match.needs_phone" : "match.needs_preparing", { files: screen.work.missing.join(", ") }) }
                    Key { visible: screen.work.missing.length > 0; Layout.fillWidth: true; go: true; enabled: !screen.work.preparing && (!screen.work.needs_phone || screen.work.phone_state === "yes")
                        text: screen.work.preparing ? Look.t("match.game_files_coming", { step: screen.work.preparing_step }) : Look.t(screen.work.needs_phone ? "match.get_game_files" : "match.prepare_game_files"); onClicked: screen.work.fetch_game() }
                    Txt { visible: text !== ""; Layout.fillWidth: true; small: true; wrapMode: Text.Wrap; verticalAlignment: Text.AlignTop
                        text: ({ work: screen.now && screen.now.left > 0 ? Look.t("match.left", { time: Look.minutes(screen.now.left) }) : Look.t("match.it_runs_in_the"),
                                 new: Look.t("match.analysing_takes_about_as"),
                                 old: Look.t("match.recorded_with_another_build"),
                                 phone: Look.t("match.still_on_the_phone") })[screen.state_] || "" }
                    Key { Layout.fillWidth: true; go: true; visible: ["ready", "old"].includes(screen.state_) || screen.state_ === "" && screen.work.missing.length === 0; enabled: screen.state_ === "ready" && screen.now.fights > 0; text: Look.t("match.choose_a_fight"); onClicked: screen.work.enter() }
                    Key { Layout.fillWidth: true; go: true; visible: screen.state_ === "new"; text: Look.t("match.analyse_this_match"); onClicked: screen.work.analyse() }
                    Key { Layout.fillWidth: true; go: true; visible: screen.state_ === "phone"; enabled: !screen.work.fetching; text: Look.t("match.copy_from_the_phone"); onClicked: screen.work.fetch() }
                    Key { Layout.fillWidth: true; visible: screen.state_ === "work"; text: Look.t("match.stop"); onClicked: screen.work.cancel("read", screen.work.match) }
                    Rectangle { Layout.fillWidth: true; Layout.leftMargin: -16; Layout.rightMargin: -16; Layout.topMargin: 4; Layout.preferredHeight: 1; color: Look.line }
                    // Everything that comes from this computer, side by side; all of it can be dropped onto the screen as well.
                    Txt { head: true; Layout.topMargin: 4; text: Look.t("match.open_from_this_pc") }
                    RowLayout {
                        spacing: 8
                        Key { Layout.fillWidth: true; Layout.preferredWidth: 1; icon_: "folder-open"; text: Look.t("match.project"); onClicked: project.open() }
                        Key { Layout.fillWidth: true; Layout.preferredWidth: 1; icon_: "sword"; text: Look.t("match.replay_file"); onClicked: abc.open() }
                        Key { Layout.fillWidth: true; Layout.preferredWidth: 1; icon_: "play"; text: Look.t("match.video"); enabled: !screen.work.adding; onClicked: videos.open() }
                    }
                    Column {
                        Layout.fillWidth: true; visible: screen.work.films.length > 0
                        Txt { height: 24; small: true; text: Look.t("match.recent") }
                        // As many as there is room for, and half a line that says there are more.
                        ListView {
                            id: lately
                            objectName: "lately"
                            readonly property int room: Math.max(3, Math.min(7, Math.floor((screen.height - 690) / 30)))
                            width: parent.width; height: count > room ? (room + .5) * 30 : count * 30; clip: true; boundsBehavior: Flickable.StopAtBounds
                            model: screen.work.films
                            ScrollBar.vertical: Bar {}
                            delegate: AbstractButton {
                                id: late
                                required property var modelData
                                width: lately.width; height: 30; hoverEnabled: true; focusPolicy: Qt.TabFocus
                                Accessible.name: modelData.title
                                onClicked: screen.work.open_file(modelData.file)
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                background: Rectangle { color: late.hovered ? Look.pop : "transparent"; border.color: late.visualFocus ? Look.accent : "transparent"; Rectangle { width: parent.width; height: 1; color: Look.soft } }
                                contentItem: RowLayout {
                                    Txt { Layout.leftMargin: 10; Layout.fillWidth: true; text: late.modelData.title; elide: Text.ElideRight; color: late.hovered ? Look.bright : Look.text }
                                    Txt { Layout.rightMargin: 10; small: true; text: Look.t("common.summary", { n: late.modelData.shots, seconds: late.modelData.seconds.toFixed(1) }) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    DropArea { id: drop; anchors.fill: parent; keys: ["text/uri-list"]; onDropped: (e) => screen.work.dropped(e.urls) }
    Rectangle { anchors.fill: parent; visible: drop.containsDrag; color: Look.veil; border { color: Look.accent; width: 2 }
        Txt { anchors.centerIn: parent; head: true; text: Look.t("match.let_go_to_open") } }
}
