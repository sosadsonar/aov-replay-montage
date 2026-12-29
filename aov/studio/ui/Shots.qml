import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Studio
import "."

// The cameras of all shots. The picture can be pulled round by hand; at the right one chooses by pictures and in plain words, in three parts. Below lies the whole
// fight with what happens in it, to choose shots from, and under it the film made of them, with one needle.
FocusScope {
    id: screen
    objectName: "shots"
    readonly property var takes: window.takes
    readonly property var now: takes.now
    readonly property var shots: takes.shots
    readonly property var one: shots.find((s) => s.name === takes.current) || null
    readonly property int end: Math.min(takes.point, now.rows.length - 1)
    readonly property int last: now.rows.length - 1
    readonly property var row: now.rows[Math.max(0, end)] || ({ yaw: 0, pitch: 0, distance: 10, fov: 40, lift: 1, w: 0 })
    readonly property real long: now.span[1] - now.span[0]
    readonly property real shape: takes.on_path || !takes.upright ? 16 / 9 : 9 / 16
    readonly property bool drafting: window.work.drafting.includes(takes.current)
    property string real: ""
    property bool wants: false                              // a real picture was asked for and is being rendered
    property var thumbs: ({})                               // card -> its small picture, taken with the heroes of the shot
    property var album: ({})                                // every picture taken, by what it depends on; a shot looked at again needs no new ones
    property var fresh: ({})                                // cards whose picture is of the shot as it is now
    property var todo: []                                   // [card, what its picture depends on]

    property var patterns: []                               // the moves for this shot; the panel waits while the film plays, or every cut would hold it up
    readonly property bool playing: takes.playing
    function renew() { if (!playing) patterns = takes.templates() }
    onPlayingChanged: renew()
    property var hold: null                                 // the time line stands still while an end is pulled
    property var pulls: null                                // the strip while an end is pulled in it: {name, widths}

    function secs(v) { return Look.t("common.seconds", { n: v.toFixed(1) }) }
    function metres(v) { return v.toFixed(1) + " m" }
    readonly property string verdict: {
        if (!now.tunable) return ""
        if (now.lost) return Look.t("shots.kill_outside", { who: now.lost.by, whom: now.lost.who })
        const bad = takes.bad
        if (bad.length) {
            const when = bad[1] < .34 ? "start" : bad[1] < .67 ? "middle" : "end"
            return bad[0] === "near" ? Look.t("shots.blocked_" + when)
                 : bad[0] === "hid" ? Look.t("shots.covered_" + when, { who: bad[2] })
                 : bad[0] === "front" ? Look.t("shots.behind_" + when, { who: bad[2] })
                                     : Look.t("shots.leaves_" + when, { who: bad[2] })
        }
        if (now.twice.length) return ""
        return Look.t("shots.clear_view_the_hero")
    }
    readonly property string notes: now.twice.length ? Look.t("shots.twice", { what: Look.list(now.twice.map((v) => Look.t("shots.twice_one", { n: v.n, time: secs(v.long) }))) }) : ""

    readonly property string film: window.work.title
    onFilmChanged: wants = false                            // the picture was asked for in another film
    // Pull in the picture: the camera goes round, or the head turns through whose eyes one looks.
    function swing(dx, dy) { slow.dx += dx; slow.dy += dy; if (!slow.running) slow.start() }
    Timer { id: slow; property real dx: 0; property real dy: 0; interval: 16; onTriggered: { const eyes = !!screen.now.eyes; screen.takes.swing(-dx * (eyes ? .12 : .3), dy * (eyes ? .1 : .2), 1); dx = 0; dy = 0 } }
    property string tab: "angle"                            // angle, move, fine
    readonly property var twins: takes.alike
    readonly property bool wide: width > 1380
    function shoot() { if (takes.range.length && takes.take() !== "") { tab = "angle"; grid = false } }
    function step_(n) { const k = shots.findIndex((s) => s.name === takes.current) + n; if (k >= 0 && k < shots.length) takes.visit(shots[k].name, 0) }
    function called(s) { return s && s.who.length ? Look.t("shots.called", { who: Look.list(s.who.map((h) => h.name)), angle: Look.t(s.says).toLowerCase() }) : s ? Look.t(s.says) : "" }
    // The small pictures are taken one after another by a camera behind the big picture: only of cards that are in view, only when nothing moves,
    // and with a rest between two, so that the window answers meanwhile.
    readonly property bool still: takes.is_ready && !takes.playing && takes.tasting === "" && !hand.pressed && !reach.pressed
    property var faces: []                                  // the cards that are there now
    property bool grid: false                               // all ready-made angles at once, in the place of the picture
    function fill() {
        if (!visible || !still) return
        const now_ = {}, get = [], shown = Object.assign({}, thumbs)
        for (const card of faces) {
            if (!card.visible || card.what === "" || (grid && !card.large)) continue
            const y = card.large ? 0 : card.mapToItem(tune, 0, 0).y
            if (!card.large && (y < -card.height || y > tune.height)) continue
            const what = takes.picture_of(card.what)
            if (what === "") continue
            const kept = album[what + "+"] || (card.large ? undefined : album[what])
            if (kept) { shown[card.what] = String(kept.url); now_[card.what] = true } else if (!get.some((one) => one[0] === card.what)) get.push([card.what, what + (card.large ? "+" : "")])
        }
        thumbs = shown; fresh = now_; todo = get
        if (get.length) rest.restart(); else lens.visible = false
    }
    function snap() {
        if (!todo.length || !still) { lens.visible = false; if (todo.length) soon.restart(); return }
        const [card, what] = todo[0], cold = !lens.visible, shot = takes.current          // a view that was hidden shows its first picture from where its camera was before
        lens.visible = true
        takes.frame_angle(lens.eye, card)
        lens.grabToImage((got) => {
            if (cold || !screen.still || shot !== takes.current) return rest.restart()
            if (Object.keys(album).length > 400) album = {}
            album[what] = got
            thumbs = Object.assign({}, thumbs, { [card]: String(got.url) }); fresh = Object.assign({}, fresh, { [card]: true })
            todo = todo.filter((one) => one[0] !== card); rest.restart() }, Qt.size(lens.width, lens.height))
    }
    onGridChanged: { takes.taste(""); if (grid) { takes.stop(); takes.compare(false); takes.look_for_angles() } soon.restart() }
    Timer { id: rest; interval: 30; onTriggered: screen.snap() }
    Timer { id: soon; interval: 300; onTriggered: screen.still ? screen.fill() : restart() }
    Timer { id: calm; interval: 350; onTriggered: { if (screen.takes.playing) restart(); else screen.takes.look_for_angles() } }
    Connections { target: screen.takes
        function onChanged() { screen.real = ""; screen.todo = []; screen.renew(); calm.restart(); soon.restart() }
        function onLoaded() { screen.renew(); calm.restart(); soon.restart() }
        function onViewed(name) { if (!soon.running) soon.start() } }
    onSeenChanged: fresh = ({})
    component Face: Item { id: face; property string what: ""; property bool large: false; anchors { fill: parent; margins: parent.border?.width ?? 0 }
        Component.onCompleted: { screen.faces.push(face); soon.restart() }
        Component.onDestruction: screen.faces = screen.faces.filter((f) => f !== face)
        Image { id: photo; anchors.fill: parent; visible: source != ""; source: screen.takes.is_ready || screen.takes.busy ? screen.thumbs[face.what] || "" : ""; opacity: screen.fresh[face.what] || screen.takes.playing ? 1 : .5; fillMode: screen.takes.upright ? Image.PreserveAspectFit : Image.PreserveAspectCrop } }
    function over(name, inside) { if (!window.work.hovering && inside) return; if (inside) { wait.name = name; wait.restart() } else if (wait.name === name) { wait.name = ""; wait.stop(); takes.taste("") } }
    TapHandler { id: hand; acceptedButtons: Qt.AllButtons; gesturePolicy: TapHandler.DragThreshold }
    readonly property string seen: takes.current + now.theme
    onVisibleChanged: if (visible) { calm.restart(); soon.restart() }
    Connections { target: window.work; function onFilmed() { if (screen.wants && !screen.drafting) { screen.wants = false; screen.real = screen.takes.real() } } }
    Keys.onPressed: (e) => {
        const what = window.work.keys.means(e.key, e.modifiers), many = e.modifiers & Qt.ShiftModifier ? 10 : 1
        if (e.key === Qt.Key_Escape && (takes.on_path || grid || takes.range.length)) { if (grid) grid = false; else if (takes.on_path) takes.show_path(false); else takes.mark(0, 0) }
        else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && takes.range.length) shoot()
        else if (what === "back" || what === "forward") takes.frame(what === "back" ? -many : many)
        else if (what === "undo" || what === "redo") takes.step(what === "undo")
        else if (what === "start" || what === "end") takes.seek(what === "start" ? 0 : 1)
        else if (what === "earlier" || what === "later") step_(what === "earlier" ? -1 : 1)
        else if (what === "delete") { if (takes.on_path) takes.drop(); else takes.drop_shot() }
        else if (["play", "split", "grid", "loop", "from", "to"].includes(what)) {               // once, however long the key is held
            if (e.isAutoRepeat) ;
            else if (what === "play") takes.toggle()
            else if (what === "split") takes.split_here()
            else if (what === "grid") grid = !grid && takes.is_ready && !takes.on_path
            else if (what === "loop") takes.loop = !takes.loop
            else takes.mark_here(what === "from" ? 0 : 1)
        }
        else return
        e.accepted = true
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
            // --- the picture
            Item {
                id: box
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 12
                Scene { id: lens; world: ground; sky: field.sky; near: field.near; far: field.far; visible: false; anchors.centerIn: parent; height: screen.grid ? 270 : 120; width: Math.round(height * (screen.takes.upright ? 9 / 16 : 16 / 9)) }
                Rectangle {
                    id: picture
                    height: Math.floor(Math.min(box.height, box.width / screen.shape)); width: Math.floor(height * screen.shape)
                    anchors.centerIn: parent; color: Look.well; clip: true
                    World { id: ground }
                    Scene { id: field; objectName: "scene"; world: ground; anchors.fill: parent; visible: screen.takes.is_ready; opacity: screen.takes.comparing || screen.grid ? 0 : 1 }
                    Row {
                        anchors.fill: parent; spacing: 3; visible: screen.takes.comparing && screen.takes.is_ready
                        Repeater { id: lenses; model: 3
                            Scene { required property int index; world: ground; sky: field.sky; near: field.near; far: field.far; width: (picture.width - 6) / 3; height: picture.height
                                Key { anchors { bottom: parent.bottom; bottomMargin: 10; horizontalCenter: parent.horizontalCenter }
                                    text: "FOV " + [30, Math.round(screen.row.fov), 75][index] + "°"; background: Rectangle { radius: 4; color: Look.veil; border.color: parent.hovered ? Look.accent : Look.edge }
                                    onClicked: { const v = [30, screen.row.fov, 75][index]; screen.takes.compare(false); screen.takes.whole("fov", v) } } } }
                    }
                    CameraPath { id: over; anchors.fill: parent; takes: screen.takes; big: true; ends: [Look.t("shots.start"), Look.t("shots.end")]; visible: screen.takes.on_path && screen.takes.is_ready }
                    MouseArea {
                        anchors.fill: parent; enabled: over?.visible ?? false; hoverEnabled: true
                        property string what: ""
                        cursorShape: !enabled ? Qt.ArrowCursor : what ? Qt.SizeAllCursor : pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        onPressed: (e) => { screen.forceActiveFocus(); screen.takes.press(e.x, e.y, !!(e.modifiers & Qt.ShiftModifier)) }
                        onPositionChanged: (e) => { if (pressed) screen.takes.drag(e.x, e.y, !!(e.modifiers & Qt.ShiftModifier)); else what = screen.takes.under(e.x, e.y) }
                        onReleased: screen.takes.release()
                        onCanceled: screen.takes.release()
                        onDoubleClicked: (e) => screen.takes.twice(e.x, e.y)
                        onWheel: (e) => screen.takes.wheel(e.angleDelta.y)
                    }
                    // By hand: pull to go round, the wheel for nearer and farther, a click plays.
                    MouseArea {
                        id: reach
                        objectName: "reach"
                        anchors.fill: parent; enabled: screen.takes.is_ready && screen.now.tunable && !screen.takes.on_path && !screen.takes.comparing && !screen.grid && screen.real === ""; hoverEnabled: true; preventStealing: true
                        property real x0: 0
                        property real y0: 0
                        property bool moved: false
                        cursorShape: !enabled ? Qt.ArrowCursor : moved ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        onPressed: (e) => { screen.forceActiveFocus(); x0 = e.x; y0 = e.y; moved = false }
                        onPositionChanged: (e) => { if (!pressed || !moved && Math.abs(e.x - x0) + Math.abs(e.y - y0) < 4) return; if (!moved) { moved = true; screen.takes.hold(true) } screen.swing(e.x - x0, e.y - y0); x0 = e.x; y0 = e.y }
                        onReleased: { if (moved) Qt.callLater(screen.takes.hold, false); else screen.takes.toggle(); moved = false }
                        onCanceled: { if (moved) screen.takes.hold(false); moved = false }
                        onWheel: (e) => screen.takes.swing(0, 0, e.angleDelta.y > 0 ? .94 : 1 / .94)
                        ToolTip.visible: containsMouse && !pressed && !screen.takes.playing; ToolTip.delay: 1100; ToolTip.text: Look.t(screen.now.eyes ? "shots.pull_the_head" : "shots.pull_the_picture") }
                    // All ready-made angles at once; the one under the mouse plays.
                    Grid { id: nine; visible: screen.grid && screen.takes.is_ready; anchors.fill: parent; columns: 3; spacing: 3
                        Repeater { model: screen.grid ? screen.takes.angles() : []
                            AbstractButton { id: tile; required property var modelData; readonly property string what: "angle:" + modelData.name; readonly property bool on: screen.now.angle === modelData.name; readonly property bool tried: screen.takes.tasting === what
                                width: (nine.width - 6) / 3; height: (nine.height - 6) / 3; hoverEnabled: true; focusPolicy: Qt.TabFocus; Accessible.name: Look.t(modelData.says)
                                onHoveredChanged: { if (hovered) { probe.parent = tile.contentItem; probe.z = 1 } screen.over(what, hovered) }
                                onClicked: { screen.grid = false; screen.takes.style(modelData.name) }
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                contentItem: Rectangle { color: Look.well; clip: true
                                    Face { what: tile.what; large: true }
                                    Rectangle { z: 2; anchors.fill: parent; color: "transparent"; border.width: 2; border.color: tile.on || tile.hovered || tile.visualFocus ? Look.accent : "transparent" }
                                    Rectangle { z: 2; x: 8; y: parent.height - 32; width: called_.implicitWidth + 16; height: 24; radius: 4; color: Look.veil; Txt { id: called_; anchors.centerIn: parent; small: true; text: Look.t(tile.modelData.says); color: tile.on ? Look.accent : Look.bright } } } } } }
                    Item { visible: false; Scene { id: probe; world: ground; sky: field.sky; near: field.near; far: field.far; anchors.fill: parent; visible: screen.grid && screen.takes.tasting !== "" } }
                    Image { anchors.fill: parent; visible: screen.real !== "" && !screen.takes.on_path && !screen.grid && status === Image.Ready; source: screen.real; asynchronous: true; fillMode: Image.PreserveAspectCrop }
                    Rectangle { visible: tag.text !== "" && !screen.grid; x: 8; y: 8; width: tag.implicitWidth + 16; height: 24; radius: 4; color: Look.veil
                        Txt { id: tag; anchors.centerIn: parent; small: true; color: Look.text; text: screen.takes.choosing ? Look.t("shots.choosing") : screen.real !== "" && !screen.takes.on_path ? Look.t("shots.real_still_from_unreal") : screen.drafting ? Look.t("shots.rendering_real_stills_a") : window.work.scenes ? Look.t("common.building_the_3d_scene") : screen.called(screen.one) } }
                    Rectangle { visible: screen.takes.tasting !== "" && !screen.grid; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 14 } width: trying.implicitWidth + 32; height: 30; radius: 15; color: Look.veil; border.color: Look.accent
                        Txt { id: trying; anchors.centerIn: parent; color: Look.bright; text: { const [kind, name] = screen.takes.tasting.split(":"); return name ? Look.t("shots.trying", { name: Look.t((kind === "angle" ? "angle." : "move.") + name) }) : "" } } }
                    // While a move is tried: how the camera stands and goes, from above and from the side.
                    Column { visible: screen.takes.tasting !== "" && !screen.grid && picture.width > 380 && !!screen.takes.setup.now; anchors { left: parent.left; bottom: parent.bottom; margins: 12 } spacing: 6
                        readonly property var at: screen.takes.setup.now || ({ far: 0, high: 0, mm: 35, down: 0, roll: 0, sharp: 0 })
                        Rectangle { width: stands.implicitWidth + 16; height: 24; radius: 4; color: Look.veil; Txt { id: stands; anchors.centerIn: parent; small: true; color: Look.bright; text: Math.round(parent.parent.at.mm) + " mm · " + Look.t("shots.stands_at", { far: parent.parent.at.far.toFixed(1), high: parent.parent.at.high.toFixed(1) }) + (Math.abs(parent.parent.at.roll) > .5 ? " · " + Look.t("shots.rolled", { n: Math.round(parent.parent.at.roll) }) : "") + (parent.parent.at.sharp > 0 ? " · " + Look.t("shots.sharp_at", { far: parent.parent.at.sharp.toFixed(1) }) : "") } }
                        Row { spacing: 6; Repeater { model: 2
                            Rectangle { required property int index; width: Math.min(168, picture.width * .2); height: Math.round(width * .72); radius: 4; clip: true; color: Look.well; border.color: "#80000000"
                                CameraSetup { anchors { fill: parent; margins: 1 } takes: screen.takes; side: parent.index === 1; unit: 1.3; title: Look.t(parent.index ? "shots.from_the_side" : "shots.from_above") } } } } }
                    // In the corner: the map from above, or the picture of the camera while its path is worked on.
                    Rectangle {
                        id: corner
                        readonly property real side: Math.min(190, Math.max(120, picture.width * .2))
                        visible: screen.takes.is_ready && !screen.takes.comparing && !screen.grid && picture.width > 380 && screen.takes.tasting === ""
                        anchors { right: parent.right; bottom: parent.bottom; margins: 12 }
                        width: screen.takes.on_path ? twin.width + 2 : side; height: screen.takes.on_path ? twin.height + 2 : side; radius: 6; color: Look.well; border.color: over_.containsMouse ? Look.bright : "#80000000"
                        CameraPlan { anchors { fill: parent; margins: 1 } takes: screen.takes; visible: !screen.takes.on_path }
                        Scene { id: twin; world: ground; sky: field.sky; near: field.near; far: field.far; visible: screen.takes.on_path && screen.takes.is_ready; x: 1; y: 1
                            readonly property int wide: Math.min(320, Math.round(picture.width * .32))      // neither side is counted from the other, or they would wait for each other
                            height: screen.takes.upright ? 260 : Math.round(wide * 9 / 16); width: screen.takes.upright ? 146 : wide; onWidthChanged: Qt.callLater(screen.resize) }
                        MouseArea { id: over_; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: screen.takes.show_path(!screen.takes.on_path)
                            ToolTip.visible: containsMouse; ToolTip.delay: 400; ToolTip.text: screen.takes.on_path ? Look.t("shots.back_through_camera") : Look.t("shots.map_from_above") }
                    }
                    Key { visible: screen.takes.on_path && screen.takes.is_ready; anchors { right: parent.right; top: parent.top; margins: 10 } go: true; text: Look.t("shots.done"); onClicked: screen.takes.show_path(false) }
                    Column { visible: !screen.takes.is_ready; anchors.centerIn: parent; spacing: 10; width: parent.width - 80
                        Txt { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: Look.quiet
                            text: !screen.one ? "" : !screen.one.tunable ? Look.t("shots.this_shot_is_not")
                                : !screen.one.there ? (window.work.scenes ? Look.t("shots.building_the_3d_scene") + (window.work.scenes_left > 1 ? "\n" + Look.t("shots.scenes_left", { n: window.work.scenes_left, time: Look.minutes(window.work.scenes_left * window.work.scene_seconds) }) : "") : Look.t("shots.no_3d_scene_of"))
                                : Look.t("shots.loading_the_3d_scene") }
                        Key { visible: !!screen.one && screen.one.tunable && !screen.one.there && !window.work.scenes; anchors.horizontalCenter: parent.horizontalCenter; text: Look.t("shots.build_the_3d_scene"); onClicked: window.work.prepare_now() }
                    }
                    onWidthChanged: Qt.callLater(screen.resize)
                    onHeightChanged: Qt.callLater(screen.resize)
                }
            }
            // --- the column
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Look.line }
            Rectangle {
                Layout.preferredWidth: 348; Layout.fillHeight: true; color: Look.panel
                ColumnLayout {
                    anchors.fill: parent; spacing: 0
                    Item { Layout.fillWidth: true; Layout.preferredHeight: 42
                        Tabs { visible: !screen.takes.on_path; x: 16; height: 42; value: screen.tab; options: [["angle", Look.t("shots.tab_angle")], ["move", Look.t("shots.tab_move")], ["fine", Look.t("shots.tab_fine")]]
                            onPick: (v) => { screen.tab = v; tune.contentY = 0; soon.restart() } }
                        Txt { visible: screen.takes.on_path; x: 16; height: 42; head: true; text: Look.t("shots.camera_path") }
                        Word { anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } text: Look.t("shots.reset"); enabled: !screen.now.same; onClicked: screen.takes.reset() }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.line } }
                    Flickable {
                        id: tune
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; contentHeight: rows.height; boundsBehavior: Flickable.StopAtBounds
                        onContentYChanged: soon.restart()
                        ScrollBar.vertical: Bar {}
                        Column {
                            id: rows
                            width: 348; topPadding: 14; bottomPadding: 16; spacing: 11
                            readonly property int inside: 316
                            enabled: screen.now.tunable; opacity: enabled ? 1 : .5
                            Timer { id: wait; property string name: ""; interval: 130; onTriggered: screen.takes.taste(name) }
                            component Head: Txt { x: 16; head: true; font.pixelSize: 14; height: 20 }
                            component Card: AbstractButton { id: card
                                property string what: ""
                                property string says: ""
                                property string tip: ""
                                property bool on: false
                                property bool off: false
                                property bool setup: false
                                property bool side: false
                                width: 153; height: 108; hoverEnabled: true; focusPolicy: Qt.TabFocus; Accessible.name: says; Accessible.checked: on; opacity: off ? .45 : 1
                                onHoveredChanged: screen.over(what, hovered)
                                HoverHandler { cursorShape: card.off ? Qt.ArrowCursor : Qt.PointingHandCursor }
                                ToolTip.visible: hovered && tip !== ""; ToolTip.delay: 700; ToolTip.text: tip
                                contentItem: Item {
                                    Rectangle { width: 153; height: 86; radius: 4; color: Look.well; border.color: card.on || card.visualFocus ? Look.accent : card.hovered ? Look.quiet : Look.line; border.width: card.on ? 2 : 1
                                        Face { what: card.what }
                                        Rectangle { visible: card.setup && !!screen.thumbs[card.what] && screen.takes.is_ready; anchors { right: parent.right; bottom: parent.bottom; margins: 3 } width: 52; height: 40; radius: 3; color: "transparent"; clip: true
                                            CameraSetup { anchors.fill: parent; takes: screen.takes; card: card.setup ? card.what : ""; side: card.side; unit: .72 } } }
                                    Txt { y: 87; width: 153; height: 20; small: true; elide: Text.ElideRight; text: card.says; color: card.on ? Look.accent : card.hovered ? Look.bright : Look.quiet } } }
                            // --- from where: whom one looks at, then the ready-made angles
                            Row { visible: !screen.takes.on_path && screen.tab === "angle" && screen.takes.crowd.length > 1; x: 16; spacing: 5
                                Repeater { model: screen.takes.crowd.slice(0, 8)
                                    AbstractButton { id: head_; required property var modelData; width: 35; height: 35; hoverEnabled: true; focusPolicy: Qt.TabFocus; Accessible.name: modelData.name; Accessible.checked: modelData.on; onClicked: screen.takes.look_at(modelData.name)
                                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                                        ToolTip.visible: hovered; ToolTip.delay: 300; ToolTip.text: Look.t(modelData.on ? "shots.looked_at" : "shots.look_at", { who: modelData.name })
                                        contentItem: Rectangle { radius: 4; color: Look.well; border.width: head_.modelData.on ? 2 : 1; border.color: head_.modelData.on || head_.visualFocus ? Look.accent : head_.hovered ? Look.quiet : Look.line
                                            Image { anchors { fill: parent; margins: 2 } source: Look.face(head_.modelData); sourceSize: Qt.size(70, 70); opacity: head_.modelData.on || head_.hovered ? 1 : head_.modelData.near ? .75 : .35 } } } } }
                            Repeater { model: [["shots.near", ["shoulder", "face", "side", "close"]], ["shots.both", ["versus", "orbit"]], ["shots.from_high", ["top", "wide", "dive"]]]
                                Column { id: part; required property var modelData; visible: !screen.takes.on_path && screen.tab === "angle"; spacing: 7
                                    Head { text: Look.t(part.modelData[0]) }
                                    Grid { x: 16; columns: 2; columnSpacing: 10; rowSpacing: 6
                                        Repeater { model: part.modelData[1]
                                            Card { required property string modelData; what: "angle:" + modelData; says: Look.t("angle." + modelData); on: screen.now.angle === modelData; onClicked: screen.takes.style(modelData) } } } } }
                            // --- how it goes
                            Item { visible: !screen.takes.on_path && screen.tab === "move"; x: 16; width: rows.inside; height: 20
                                Txt { width: parent.width - draws.width - 10; height: 20; small: true; elide: Text.ElideRight; text: Look.t("move." + screen.now.move); color: Look.accent }
                                Word { id: draws; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: Look.t(screen.now.move === "own" ? "shots.edit_the_path" : "shots.draw_the_path"); onClicked: screen.takes.show_path(true) } }
                            Slide { visible: !screen.takes.on_path && screen.tab === "move" && !["still", "own", "tripod", "pov"].includes(screen.now.move); x: 16; width: rows.inside; label: Look.t("shots.how_much"); unit: "%"; from: 5; to: 100; step: 1; value: screen.now.amount * 100; onPulled: (v) => screen.takes.much(v / 100) }
                            Word { visible: !screen.takes.on_path && screen.tab === "move" && typeof screen.now.flip === "boolean"; x: 16; text: Look.t("shots.flip"); onClicked: screen.takes.flip(!screen.now.flip) }
                            Txt { visible: !screen.takes.on_path && screen.tab === "move" && screen.now.move === "own"; x: 16; width: rows.inside; small: true; wrapMode: Text.Wrap; text: Look.t("shots.own_path") }
                            Repeater { model: ["best", "near", "round", "follow", "special"]
                                Column { id: sort; required property string modelData; readonly property var some: screen.patterns.filter((p) => p.group === modelData); visible: !screen.takes.on_path && screen.tab === "move" && some.length > 0; spacing: 7
                                    Head { text: Look.t("shots.moves_" + sort.modelData) }
                                    Grid { x: 16; columns: 2; columnSpacing: 10; rowSpacing: 6
                                        Repeater { model: sort.some.length
                                            Card { required property int index; readonly property var p: sort.some[index] || ({ name: "still", why: "", off: false, side: false }); what: "move:" + p.name; says: Look.t("move." + p.name); on: screen.now.move === p.name; off: p.off; setup: true; side: p.side
                                                tip: Look.t("moving." + p.name) + (p.why !== "" ? " " + Look.t("shots.move_" + p.why) : ""); onClicked: if (!p.off) screen.takes.move(p.name) } } } } }
                            // --- the path, point by point
                            Txt { visible: screen.takes.on_path; x: 16; width: rows.inside; small: true; wrapMode: Text.Wrap; text: Look.t("shots.drag_a_point_to") }
                            Item { visible: screen.takes.on_path; x: 16; width: rows.inside; height: 26
                                Choice { x: -6; width: 250; value: screen.end; onPick: (v) => screen.takes.take_end(v)
                                    options: screen.now.rows.map((_, i) => [i, i === 0 ? Look.t("shots.start") : i === screen.last ? Look.t("shots.end") : String(i)]) } }
                            Item { visible: screen.takes.on_path && screen.end > 0 && screen.end < screen.last; x: 16; width: rows.inside; height: 20
                                Txt { small: true; text: Look.t("shots.middle", { n: screen.end, at: (screen.long * screen.row.w).toFixed(2) }) }
                                Word { anchors.right: parent.right; text: Look.t("shots.delete"); onClicked: screen.takes.drop() } }
                            // --- in numbers
                            Column { x: 16; width: rows.inside; spacing: 2; visible: screen.takes.on_path || screen.tab === "fine"
                                id: numbers
                                readonly property var v: screen.takes.on_path || !screen.now.whole.fov ? screen.row : screen.now.whole
                                readonly property var eyes: screen.takes.on_path ? null : screen.now.eyes
                                function put(key, value) { if (screen.takes.on_path) screen.takes.put(key, value); else screen.takes.whole(key, value) }
                                Slide { visible: !!numbers.eyes; width: parent.width; label: Look.t("shots.turn"); unit: "°"; value: numbers.eyes ? numbers.eyes.turn || 0 : 0; from: -120; to: 120; step: 1; onPulled: (v) => screen.takes.head("turn", v) }
                                Slide { visible: !!numbers.eyes; width: parent.width; label: Look.t("shots.nod"); unit: "°"; value: numbers.eyes ? numbers.eyes.nod || 0 : 0; from: -60; to: 60; step: 1; onPulled: (v) => screen.takes.head("nod", v) }
                                Slide { visible: !numbers.eyes; width: parent.width; label: Look.t("shots.distance"); unit: " m"; digits: 1; value: numbers.v.distance; from: 3; to: 36; step: .1; good: [5, 24]; note: Look.t("shots.hero_too_large_or"); onPulled: (v) => numbers.put("distance", v) }
                                Slide { visible: !numbers.eyes; width: parent.width; label: Look.t("shots.height"); unit: "°"; value: numbers.v.pitch; from: 2; to: 85; step: 1; onPulled: (v) => numbers.put("pitch", v) }
                                Slide { visible: !numbers.eyes; width: parent.width; label: Look.t("shots.orbit"); unit: "°"; value: numbers.v.yaw; from: -180; to: 180; step: 1; onPulled: (v) => numbers.put("yaw", v) }
                                Slide { width: parent.width; label: "FOV"; unit: "°"; value: numbers.v.fov; from: 20; to: 95; step: 1; good: numbers.eyes ? null : [32, 60]; note: Look.t("shots.bends_or_flattens_the"); onPulled: (v) => numbers.put("fov", v) }
                                Slide { visible: !numbers.eyes; width: parent.width; label: Look.t("shots.aim_height"); unit: " m"; digits: 1; value: numbers.v.lift; from: 0; to: 4; step: .1; onPulled: (v) => numbers.put("lift", v) }
                            }
                            Txt { visible: !screen.takes.on_path && screen.tab === "fine" && !!screen.takes.setup.first; x: 16; width: rows.inside; small: true; wrapMode: Text.Wrap
                                readonly property var set: screen.takes.setup
                                function said(p) { return Look.t("shots.stands_at", { far: p.far.toFixed(1), high: p.high.toFixed(1) }) + ", " + Math.round(p.mm) + " mm" }
                                text: { if (!set.first) return ""; const a = said(set.first), b = said(set.last); return Look.t(a === b ? "shots.camera_stands" : "shots.camera_goes", { a: a, b: b }) } }
                            Txt { x: 16; width: rows.inside; small: true; wrapMode: Text.Wrap; visible: screen.takes.on_path && screen.takes.walk.walked.length > 0
                                text: { const who = screen.takes.walk.walked, gone = screen.metres(screen.takes.walk.gone)
                                    return Look.t("shots.travels", { far: gone, who: Look.list(who.map((h) => h.name)) }) + " "
                                        + who.map((h) => h.far > .6 ? Look.t("shots.moves", { who: h.name, far: screen.metres(h.far) }) : Look.t("shots.stands", { who: h.name })).join(" ") } }
                            Row { visible: !screen.takes.on_path && screen.tab === "fine"; x: 16; width: rows.inside; spacing: 8
                                Key { width: (rows.inside - 8) / 2; on: screen.takes.comparing; enabled: screen.takes.is_ready && !screen.takes.upright; text: Look.t("shots.compare_3_fovs"); onClicked: screen.takes.compare(!screen.takes.comparing) }
                                Key { width: (rows.inside - 8) / 2; enabled: screen.takes.is_ready && !screen.drafting; text: screen.real !== "" ? Look.t("shots.back_to_light_3d") : Look.t("shots.see_a_real_still")
                                    onClicked: { if (screen.real !== "") { screen.real = ""; return } screen.takes.show_path(false); screen.real = screen.takes.real(); screen.wants = screen.real === "" } } }
                            Column { visible: !screen.takes.on_path && screen.tab === "fine"; spacing: 11
                                Rectangle { width: 348; height: 1; color: Look.line }
                                Txt { x: 16; head: true; text: Look.t("shots.map_theme") }
                                Grid { x: 16; columns: 3; spacing: 8
                                    Repeater { model: [["none", Look.t("shots.original")], ["frost", Look.t("shots.frost")], ["ember", Look.t("shots.ember")], ["night", Look.t("shots.night")], ["bloom", Look.t("shots.bloom")], ["gold", Look.t("shots.gold")]]
                                        AbstractButton { id: theme; required property var modelData; readonly property bool on: screen.now.theme === modelData[0]; width: 100; height: 80; focusPolicy: Qt.TabFocus; hoverEnabled: true; onClicked: screen.takes.set_theme(modelData[0]); HoverHandler { cursorShape: Qt.PointingHandCursor }
                                            contentItem: Column { spacing: 4
                                                Rectangle { width: 100; height: 56; color: "transparent"; border.color: theme.on || theme.visualFocus ? Look.accent : "transparent"; radius: 4; Image { anchors { fill: parent; margins: 1 } source: "image://art/theme/" + theme.modelData[0]; fillMode: Image.PreserveAspectCrop } }
                                                Txt { width: 100; horizontalAlignment: Text.AlignHCenter; small: true; text: theme.modelData[1]; color: theme.on ? Look.accent : theme.hovered ? Look.bright : Look.quiet } } } } }
                                Rectangle { width: 348; height: 1; color: Look.line }
                                Item { x: 16; width: rows.inside; height: 26
                                    Txt { head: true; height: 26; text: Look.t("common.frame") }
                                    Choice { anchors.right: parent.right; value: screen.takes.upright; onPick: (v) => screen.takes.set_upright(v); options: [[false, "16:9"], [true, "9:16"]] } }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Look.line }
                    RowLayout { Layout.margins: 11; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 12
                        Txt { Layout.fillWidth: true; small: true; wrapMode: Text.Wrap; text: window.work.cost > 0 ? Look.t("shots.cost", { time: Look.minutes(window.work.cost) }) : "" }
                        Key { go: true; text: Look.t("shots.build", { n: screen.shots.length }); onClicked: window.work.go("build") } }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Look.line }
        // --- play, compare, choose; what is wrong here; what can be done to the shot
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 44; color: Look.room
            RowLayout { anchors { fill: parent; leftMargin: 12; rightMargin: 12 } spacing: 4
                Key { icon_: "skip-back"; tip: Look.tip(Look.t("shots.shot_before"), "earlier"); enabled: screen.shots.length > 1 && screen.takes.current !== screen.shots[0].name; onClicked: screen.step_(-1) }
                Key { objectName: "play"; icon_: screen.takes.playing ? "pause" : "play"; implicitWidth: 34; implicitHeight: 34; tip: Look.tip(screen.takes.playing ? Look.t("common.pause") : Look.t("shots.play"), "play"); enabled: screen.takes.is_ready; onClicked: screen.takes.toggle()
                    background: Rectangle { radius: 17; color: parent.hovered ? Look.press : Look.pop; border.color: parent.visualFocus ? Look.accent : Look.edge } }
                Key { icon_: "skip-forward"; tip: Look.tip(Look.t("shots.shot_after"), "later"); enabled: screen.shots.length > 1 && screen.takes.current !== screen.shots[screen.shots.length - 1].name; onClicked: screen.step_(1) }
                Key { icon_: "repeat"; on: screen.takes.loop; tip: Look.tip(Look.t("shots.loop"), "loop"); onClicked: screen.takes.loop = !screen.takes.loop }
                Key { objectName: "marks"; icon_: "list-filter"; on: signs.opened; tip: signs.opened ? "" : Look.t("shots.marks_tip"); onClicked: signs.opened ? signs.close() : signs.open()
                    Popup { id: signs; objectName: "signs"; y: -height - 6; width: 336; padding: 14; closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                        background: Rectangle { color: Look.pop; border.color: Look.edge; radius: 8 }
                        component Sign: RowLayout { property alias text: says_.text; property alias marks: seat_.data; width: 308; spacing: 10; Row { id: seat_; visible: children.length > 0; Layout.preferredWidth: 34; Layout.alignment: Qt.AlignVCenter; spacing: 3 } Txt { id: says_; Layout.fillWidth: true; small: true; wrapMode: Text.Wrap } }
                        component Mark: Rectangle { property int big: 10; width: big; height: big; radius: big / 2; anchors.verticalCenter: parent ? parent.verticalCenter : undefined; color: Look.text }
                        component Wish: Item { property string name; property alias text: label_.text; readonly property bool on: !!lane.wish[name]; width: 308; height: 28
                            Txt { id: label_; width: parent.width - 34; height: 28; elide: Text.ElideRight }
                            Tick { objectName: "wish " + parent.name; anchors.right: parent.right; on: parent.on; says: label_.text; onClicked: window.work.show_in_lane(parent.name, !parent.on) } }
                        contentItem: Column { spacing: 8
                            Sign { text: Look.t("shots.marks_rows") }
                            Sign { text: Look.t("shots.marks_size"); marks: [Mark { big: 12 }, Mark { big: 8 }, Mark { big: 4; opacity: .5 }] }
                            Sign { text: Look.t("shots.marks_sides"); marks: [Mark { color: Look.accent }, Mark {}, Mark { color: Look.theirs }] }
                            Rectangle { width: 308; height: 1; color: Look.line }
                            Wish { name: "attacks"; text: Look.t("shots.show_attacks") }
                            Wish { name: "spells"; text: Look.t("shots.show_spells") }
                            Wish { name: "empty"; text: Look.t("shots.show_empty") }
                            Wish { name: "alone"; text: Look.t("shots.show_alone", { who: lane.all_.hero || "" }) } } } }
                Txt { Layout.leftMargin: 6; Layout.rightMargin: 10; Layout.preferredWidth: 104; small: true; color: lane.outside ? Look.accent : Look.quiet
                    readonly property real before: { let sum = 0; for (const s of screen.shots) { if (s.name === screen.takes.current) break; sum += s.long } return sum }
                    text: lane.outside ? Look.t("shots.outside") : (before + screen.long * screen.takes.when).toFixed(1) + " / " + strip.sum.toFixed(1) + " s" }
                Key { objectName: "nine"; icon_: "grid"; text: screen.wide ? Look.t("shots.nine") : ""; on: screen.grid; tip: Look.tip(Look.t("shots.nine_tip"), "grid"); enabled: screen.takes.is_ready && !screen.takes.on_path; onClicked: screen.grid = !screen.grid }
                Key { id: again; objectName: "again"; icon_: "sparkles"; text: Look.t(screen.takes.choosing ? "shots.choosing_short" : "shots.choose_again"); enabled: !screen.takes.choosing && screen.now.tunable; tip: menu.opened ? "" : Look.t("shots.choose_tip"); onClicked: menu.opened ? menu.close() : menu.open()
                    Popup { id: menu; objectName: "chooser"; y: -height - 6; width: 320; padding: 14; closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                        background: Rectangle { color: Look.pop; border.color: Look.edge; radius: 8 }
                        contentItem: Column { spacing: 10
                            Txt { width: parent.width; small: true; wrapMode: Text.Wrap; text: Look.t("shots.choose_how") }
                            Choice { x: -6; value: screen.takes.pace || "usual"; options: [["quick", Look.t("shots.pace_quick")], ["usual", Look.t("shots.pace_usual")], ["calm", Look.t("shots.pace_calm")]]; onPick: (v) => { menu.close(); screen.takes.choose(v, false) } }
                            Key { width: parent.width; icon_: "sparkles"; text: Look.t("shots.another_choice"); onClicked: { menu.close(); screen.takes.choose("", true) } }
                            Txt { width: parent.width; small: true; wrapMode: Text.Wrap; color: Look.faint; text: Look.t("shots.choose_undo", { key: Look.keys.undo }) } } } }
                Txt { Layout.leftMargin: 10; Layout.fillWidth: !act.visible; Layout.maximumWidth: act.visible ? implicitWidth + 1 : Number.POSITIVE_INFINITY; Layout.minimumWidth: 40; Layout.preferredHeight: 20; small: true; elide: Text.ElideRight; color: act.kind !== "" || screen.now.lost ? Look.accent : Look.quiet
                    HoverHandler { id: reads } ToolTip.visible: reads.hovered && truncated; ToolTip.text: text
                    text: act.kind === "old" ? Look.t("shots.old_scene") : act.kind === "alike" ? Look.t("shots.alike", { a: screen.twins[0], b: screen.twins[1] }) : [screen.takes.is_ready ? screen.verdict : "", screen.notes].filter((t) => t).join(" ") }
                Word { id: act
                    readonly property string kind: { if (!screen.takes.is_ready || !screen.one) return ""; screen.now; return screen.takes.bad.length ? "bad" : window.work.old_scene ? "old" : screen.twins.length ? "alike" : "" }
                    visible: kind !== ""; text: Look.t(kind === "bad" ? "shots.find_a_clear_place" : kind === "old" ? "shots.build_anew" : "shots.other_angle")
                    onClicked: { if (kind === "bad") screen.takes.clear(); else if (kind === "old") window.work.build_anew(); else { if (!screen.twins.includes(screen.one.n)) screen.takes.see(screen.shots[screen.twins[1] - 1].name); screen.takes.other_angle() } } }
                Item { visible: act.visible; Layout.fillWidth: true }
                component Do: Key { property string says: ""; text: screen.wide ? says : ""; Accessible.name: says; implicitWidth: text === "" ? 30 : contentItem.children[0].implicitWidth + 18; implicitHeight: 28; background: Rectangle { radius: 4; color: parent.down ? Look.press : parent.hovered && parent.enabled ? Look.hover : "transparent"; border.color: parent.visualFocus ? Look.accent : "transparent" } }
                Do { icon_: "scissors"; says: Look.t("shots.do_split"); tip: Look.tip(Look.t("shots.split_tip"), "split"); enabled: !!screen.takes.able.split; onClicked: screen.takes.split_here() }
                Do { icon_: "timer"; says: Look.t("shots.do_stop"); tip: Look.t("shots.stop_time_tip"); enabled: !!screen.takes.able.stop; onClicked: screen.takes.stop_here() }
                Do { icon_: "crosshair"; says: Look.t("shots.do_match"); tip: Look.t("shots.match_last_tip"); enabled: !!screen.takes.able.match; onClicked: screen.takes.meet_last() }
                Do { icon_: "merge"; says: Look.t("shots.do_join"); tip: Look.t("shots.join_tip"); enabled: !!screen.takes.able.join; onClicked: screen.takes.join_next() }
                Do { icon_: "trash"; says: Look.t("shots.do_drop"); tip: Look.t("shots.drop_shot"); enabled: !!screen.takes.able.drop; onClicked: screen.takes.drop_shot() } } }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Look.line }
        // --- the whole fight: what happens in it, and which part of it each shot shows. Above one looks, below one marks and pulls.
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: lane.low + 26; color: Look.room
            Item {
                id: lane
                objectName: "lane"
                anchors { fill: parent; leftMargin: 16; rightMargin: 16 } enabled: screen.now.tunable; clip: false
                readonly property var all_: screen.takes.lane
                readonly property bool outside: screen.now.tunable && (screen.takes.when < 0 || screen.takes.when > 1)
                readonly property var rail: all_.span
                readonly property real k: width / Math.max(.1, rail[1] - rail[0])
                readonly property real needle: spot(screen.now.span[0] + screen.long * screen.takes.when)
                readonly property var part: screen.takes.range
                // A row for every skill, so that what is done at the same time lies above one another and the marks can all be circles: 1, 2, 3, 0 for basic attacks, 5 for spells.
                readonly property var wish: window.work.in_lane
                readonly property var ranks: [3, 2, 1, ...(wish.attacks ? [0] : []), ...(wish.spells ? [5] : [])]
                readonly property int high: 13                                 // odd, as the circles are, or they would stand half a pixel beside the line of their row
                readonly property int low: 17 + ranks.length * high          // where the shots begin
                readonly property var acts: all_.acts.filter((a) => ranks.includes(a.slot) && (!wish.alone || a.star) && (wish.empty || a.slot === 5 || a.lost > .02))
                function rank(slot) { return 14 + ranks.indexOf(slot) * high }
                function spot(t) { return Math.min(width, Math.max(0, (t - rail[0]) * k)) }
                function time(x) { return rail[0] + x / k }
                // what happens
                Repeater { model: lane.ranks.length
                    Item { required property int index; y: 14 + index * lane.high; width: lane.width; height: lane.high
                        Rectangle { objectName: "rank"; y: (lane.high - 1) / 2; width: parent.width; height: 1; color: Look.soft }
                        Txt { x: -13; width: 10; height: parent.height; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 11; color: Look.quiet; text: lane.ranks[parent.index] === 5 ? "+" : lane.ranks[parent.index] } } }
                // The more health an act took, the larger its circle; one that took none is a dot. The hero of the film wears the accent.
                Repeater { model: lane.acts.length
                    Rectangle { required property int index; readonly property var a: lane.acts[index] || ({ at: 0, slot: 1, lost: 0, ours: true, star: false }); readonly property bool hit: a.lost > .02 || a.slot === 5
                        objectName: "act"; z: a.star ? 1.2 : hit ? a.ours ? 1.1 : 1 : .9
                        width: a.slot === 5 ? 7 : hit ? 1 + 2 * Math.round(2.1 + 2.9 * Math.sqrt(Math.min(1, a.lost))) : 3; height: width; radius: width / 2; opacity: hit ? 1 : .5
                        x: Math.round(lane.spot(a.at)) - (width - 1) / 2; y: lane.rank(a.slot) + (lane.high - height) / 2
                        color: a.star ? Look.accent : a.ours ? Look.text : Look.theirs } }
                Repeater { model: lane.all_.kills.length
                    Item { required property int index; readonly property var a: lane.all_.kills[index] || ({ at: 0, by: "", who: "" }); z: 2; x: Math.round(lane.spot(a.at)); height: lane.low - 3
                        Rectangle { x: -1; width: 2; height: parent.height; color: Look.kill }
                        Rectangle { x: -7; width: 14; height: 14; radius: 3; color: Look.kill
                            Image { anchors.centerIn: parent; width: 10; height: 10; source: Look.icon("sword", Look.kill_ink); sourceSize: Qt.size(20, 20) } } } }
                MouseArea { id: scrub
                    x: -14; width: parent.width + 28; height: lane.low - 4; hoverEnabled: true; preventStealing: true; cursorShape: Qt.PointingHandCursor
                    readonly property real moment: lane.time(mouseX - 14)
                    readonly property var kill: mouseY < 14 ? lane.all_.kills.find((k) => Math.abs(k.at - moment) * lane.k < 9) || null : null
                    readonly property var act_: kill ? null : lane.acts.filter((a) => a.slot === lane.ranks[Math.floor((mouseY - 14) / lane.high)] && Math.abs(a.at - moment) * lane.k < 7).sort((a, b) => Math.abs(a.at - moment) - Math.abs(b.at - moment))[0] || null
                    function says(a) { return a.slot === 5 ? Look.t(a.flash ? "shots.flash" : "shots.spell", { who: a.by }) : a.slot === 0 ? Look.t("shots.attack_hits", { who: a.by, whom: a.whom }) : Look.t(a.whom && a.lost > .02 ? "shots.act_hits" : "shots.act", { who: a.by, n: a.slot, whom: a.whom }) }
                    function follow(e) { screen.takes.go_to(lane.time(e.x - 14)) }
                    onPressed: (e) => { screen.forceActiveFocus(); follow(e) }
                    onPositionChanged: (e) => { if (pressed) follow(e) }
                    ToolTip.visible: containsMouse && !pressed && (!!kill || !!act_); ToolTip.text: kill ? Look.t("common.kills", { who: kill.by, whom: kill.who }) : act_ ? says(act_) : "" }
                // the shots; pulling over free ground, or anywhere with Shift, marks a part for a new one
                Rectangle { y: lane.low; width: parent.width; height: 22; radius: 3; color: Look.well }
                MouseArea { id: ground_
                    objectName: "ground"
                    y: lane.low - 2; width: parent.width; height: 26; hoverEnabled: true; preventStealing: true; cursorShape: Qt.CrossCursor
                    property real t0: 0
                    property bool moved: false
                    onPressed: (e) => { screen.forceActiveFocus(); t0 = lane.time(e.x); moved = false }
                    onPositionChanged: (e) => { if (!pressed) return; if (!moved && Math.abs(lane.time(e.x) - t0) * lane.k < 4) return; moved = true; screen.takes.mark(t0, lane.time(e.x)) }
                    onReleased: (e) => { if (!moved) { screen.takes.mark(0, 0); screen.takes.go_to(lane.time(e.x)) } }
                    ToolTip.visible: containsMouse && !pressed && lane.part.length === 0; ToolTip.delay: 500; ToolTip.text: Look.t("shots.mark_tip", { from: Look.keys.from, to: Look.keys.to }) }
                Repeater { model: lane.all_.shots.length
                    Rectangle { id: block; required property int index; readonly property var s: lane.all_.shots[index] || ({ name: "", n: 0, a: 0, b: 0 }); readonly property bool on: s.name === screen.takes.current
                        visible: !on; x: lane.spot(s.a); y: lane.low; width: Math.max(3, lane.spot(s.b) - x - 1); height: 22; radius: 3; color: point.containsMouse ? Look.press : Look.pop; border.color: point.containsMouse ? Look.rim : Look.edge
                        Txt { visible: parent.width > 16; anchors.centerIn: parent; font.pixelSize: 12; color: Look.quiet; text: block.s.n }
                        MouseArea { id: point; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; preventStealing: true
                            property real t0: 0
                            onPressed: (e) => { screen.forceActiveFocus(); t0 = lane.time(mapToItem(lane, e.x, 0).x); if (!(e.modifiers & Qt.ShiftModifier)) screen.takes.visit(block.s.name, e.x / width) }
                            onPositionChanged: (e) => { if (pressed && e.modifiers & Qt.ShiftModifier) screen.takes.mark(t0, lane.time(mapToItem(lane, e.x, 0).x)) } } } }
                Rectangle { id: held_; visible: screen.now.tunable; x: lane.spot(screen.now.span[0]); width: Math.max(4, lane.spot(screen.now.span[1]) - x); y: lane.low; height: 22; radius: 3; color: Look.sleep; border.color: Look.accent
                    Txt { visible: parent.width > 50; anchors.centerIn: parent; font.pixelSize: 12; color: Look.accent; text: screen.one ? screen.one.n : "" }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onPressed: (e) => { screen.forceActiveFocus(); screen.takes.seek(e.x / width) } onPositionChanged: (e) => { if (pressed) screen.takes.seek(Math.min(1, Math.max(0, e.x / width))) } } }
                Item { id: line; width: parent.width; height: 24; y: lane.low - 21
                    readonly property var rail: screen.hold || lane.rail
                    readonly property real k: lane.k
                    function spot(t) { return lane.spot(t) }
                    Repeater {
                        model: screen.now.rows.length
                        Rectangle {
                            id: grip
                            visible: !inner || screen.takes.on_path
                            required property int index
                            readonly property bool inner: index > 0 && index < screen.last
                            readonly property real w: screen.now.rows[index] ? screen.now.rows[index].w : 0
                            readonly property bool on: screen.end === index
                            x: line.spot(screen.now.span[0] + screen.long * w) - width / 2 + (inner ? 0 : index ? 5 : -5); y: inner ? 23 : 21; width: inner ? 18 : 10; height: inner ? 18 : 22; radius: 4; z: inner ? 2 : 1
                            color: inner ? (on ? Look.accent : Look.room) : pull.containsMouse || pull.pressed ? Look.glow : Look.accent; border.color: inner ? Look.accent : "transparent"
                            Txt { visible: grip.inner; anchors.centerIn: parent; text: grip.index; font.pixelSize: 12; color: grip.on ? Look.ink : Look.accent }
                            Row { visible: !grip.inner; anchors.centerIn: parent; spacing: 2; Repeater { model: 2; Rectangle { width: 1; height: 8; color: Look.ink } } }
                            MouseArea {
                                id: pull
                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.SizeHorCursor; preventStealing: true
                                property real x0: 0
                                property real t0: 0
                                property bool moved: false
                                onPressed: (e) => { x0 = mapToItem(line, e.x, 0).x; t0 = grip.inner ? grip.w : screen.now.span[grip.index ? 1 : 0]; moved = false; screen.hold = line.rail }
                                onPositionChanged: (e) => { if (!pressed) return; const d = mapToItem(line, e.x, 0).x - x0; if (!moved && Math.abs(d) < 3) return; moved = true
                                    if (grip.inner) screen.takes.slide(grip.index, t0 + d / line.k / screen.long); else screen.takes.pull(screen.now.name, grip.index ? 1 : 0, t0 + d / line.k, 5 / line.k) }
                                onReleased: { screen.hold = null; if (!moved) screen.takes.take_end(grip.index) }
                                onDoubleClicked: if (!grip.inner) screen.takes.pull_back(screen.now.name, grip.index ? 1 : 0)
                                ToolTip.visible: containsMouse && !pressed; ToolTip.delay: 600
                                ToolTip.text: grip.inner ? Look.t("shots.middle_point_drag_to") : Look.t(grip.index ? "shots.pull_the_end" : "shots.pull_the_start")
                            }
                        }
                    }
                }
                // the part that was marked
                Rectangle { visible: lane.part.length > 0; z: 3; x: lane.part.length ? lane.spot(lane.part[0]) : 0; width: lane.part.length ? Math.max(2, lane.spot(lane.part[1]) - x) : 0; y: 6; height: lane.low + 18; color: Look.dim; border.color: Look.accent; radius: 3 }
                Row { visible: lane.part.length > 0 && !ground_.pressed; z: 6; spacing: 6; y: Math.round(lane.low / 2); x: lane.part.length ? Math.min(lane.width - width, Math.max(0, (lane.spot(lane.part[0]) + lane.spot(lane.part[1]) - width) / 2)) : 0
                    Key { objectName: "shoot"; go: true; implicitHeight: 28; enabled: lane.part.length > 0 && lane.part[1] - lane.part[0] >= .4; icon_: "plus"; text: lane.part.length ? Look.t("shots.shoot", { time: (lane.part[1] - lane.part[0]).toFixed(1) }) : ""; onClicked: screen.shoot() }
                    Key { implicitHeight: 28; icon_: "x"; tip: Look.t("shots.unmark"); onClicked: screen.takes.mark(0, 0); background: Rectangle { radius: 4; color: parent.hovered ? Look.press : Look.pop; border.color: Look.edge } } }
                Rectangle { visible: screen.now.tunable; z: 5; x: lane.needle - 1; y: 4; width: 2; height: lane.low + 20; color: Look.bright }
                Rectangle { visible: screen.now.tunable; z: 5; x: lane.needle - 5; y: 0; width: 10; height: 8; radius: 2; color: Look.bright }
            } }
        // --- the film made of them, as long as they are
        Rectangle {
            id: strip
            Layout.fillWidth: true; Layout.preferredHeight: 112; color: Look.film; clip: true; bottomLeftRadius: Look.round; bottomRightRadius: Look.round
            readonly property real sum: Math.max(.1, screen.shots.reduce((s, x) => s + x.long, 0))
            readonly property real least: 64
            readonly property real room: width - 32
            readonly property var widths: { if (screen.pulls) return screen.pulls; const n = screen.shots.length, w = screen.shots.map((s) => Math.max(least, s.long / sum * room)), more = w.reduce((a, b) => a + b, 0); return more > room && n * least <= room ? w.map((v) => least + (v - least) * (room - n * least) / Math.max(1, more - n * least)) : w }
            readonly property var starts: { const out = []; let x = 0, t = 0; screen.shots.forEach((s, i) => { out.push([x, t]); x += widths[i] || 0; t += s.long }); return out }
            function spot(t) { for (let i = screen.shots.length - 1; i >= 0; i--) if (starts[i] && t >= starts[i][1] - 1e-6) return starts[i][0] + Math.min(1, (t - starts[i][1]) / Math.max(.01, screen.shots[i].long)) * widths[i]; return 0 }
            // In a long film the shot one is at is always in sight.
            readonly property int at: screen.shots.findIndex((s) => s.name === screen.takes.current)
            onAtChanged: Qt.callLater(reveal)
            onVisibleChanged: if (visible) Qt.callLater(reveal)
            function reveal() {
                if (at < 0 || !starts[at] || reel.moving || screen.pulls) return
                const from = starts[at][0], to = from + widths[at] + 32, most = Math.max(0, reel.contentWidth - reel.width), aim = from - 60 < reel.contentX ? from - 60 : to + 60 > reel.contentX + reel.width ? to + 60 - reel.width : reel.contentX
                glide.stop(); glide.to = Math.max(0, Math.min(most, aim)); if (Math.abs(glide.to - reel.contentX) > 1) glide.start()
            }
            NumberAnimation { id: glide; target: reel; property: "contentX"; duration: 220; easing.type: Easing.OutCubic }
            Flickable {
                id: reel
                objectName: "reel"
                onMovementStarted: glide.stop()
                anchors.fill: parent; contentWidth: all.width + 32; boundsBehavior: Flickable.StopAtBounds; interactive: contentWidth > width + 1
                ScrollBar.horizontal: ScrollBar { height: 6; policy: all.width > strip.room + 1 ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
                Repeater { model: Math.ceil(strip.sum / 2); Txt { required property int index; x: 16 + strip.spot(index * 2) - (index ? width / 2 : 0); y: 2; height: 16; font.pixelSize: 12; color: Look.faint; text: index * 2 + "s" } }
                Row {
                    id: all
                    x: 16; y: 20
                    Repeater {
                        model: screen.shots.length
                        Item {
                            id: cell
                            required property int index
                            readonly property var s: screen.shots[index] || ({ name: "", n: 0, long: 1, says: "", who: [], kills: [], pictures: [], span: [0, 1], clip: "", more: 0, there: false, tunable: false, was: "" })
                            readonly property bool on: s.name === screen.takes.current
                            readonly property bool twin: screen.twins.includes(s.n)
                            width: strip.widths[index] || 64; height: 86
                            Rectangle { anchors { fill: parent; rightMargin: 3 } radius: 4; color: Look.pop; clip: true
                                Row { id: frames; anchors.fill: parent; spacing: 1
                                    readonly property int many: Math.min(3, Math.max(1, Math.round(cell.width / (86 * (screen.takes.upright ? 9 / 16 : 16 / 9)))))
                                    Repeater { model: frames.many
                                        Item { required property int index; width: (cell.width - 3) / frames.many - 1; height: 86; clip: true
                                            Image { anchors.fill: parent; source: cell.s.pictures.length ? cell.s.pictures[frames.many === 1 ? 1 : frames.many === 2 ? index * 2 : index] : ""; fillMode: Image.PreserveAspectCrop; asynchronous: true; retainWhileLoading: true; sourceSize.height: 180 } } } }
                                Txt { visible: !cell.s.there && cell.s.clip !== ""; anchors.centerIn: parent; width: parent.width - 8; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; small: true; font.pixelSize: cell.width > 90 ? 13 : 11; text: Look.t("common.no_3d_yet") }
                                Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 30; gradient: Gradient { GradientStop { position: 0; color: "#00000000" } GradientStop { position: 1; color: "#d0000000" } }
                                    Txt { x: 9; width: parent.width - (much.visible ? much.implicitWidth : 0) - 20; anchors.bottom: parent.bottom; height: 20; elide: Text.ElideRight; font.pixelSize: 12; font.bold: cell.on; color: "#fff"; text: cell.s.n + " " + Look.t(cell.s.says) }
                                    Txt { id: much; anchors { right: parent.right; rightMargin: 9; bottom: parent.bottom } visible: cell.width > 84; height: 20; font.pixelSize: 12; color: "#fff"; opacity: .8; text: cell.s.long.toFixed(1) } }
                                Row { x: 6; y: 5; spacing: 3; visible: cell.width > 60; Repeater { model: cell.width > 100 ? cell.s.who : cell.s.who.slice(0, 1); Image { required property var modelData; width: 20; height: 20; source: Look.face(modelData); sourceSize: Qt.size(40, 40) } } } }
                            Rectangle { anchors { fill: parent; rightMargin: 3 } radius: 4; color: "transparent"; border.width: cell.on ? 2 : 1; border.color: cell.on ? Look.accent : over_cell.containsMouse ? Look.rim : cell.twin ? Look.warn : "transparent" }
                            Rectangle { visible: cell.on && cell.s.tunable && screen.takes.when >= 0 && screen.takes.when <= 1; z: 3; x: Math.max(0, (parent.width - 3) * screen.takes.when - 1); y: -14; width: 2; height: parent.height + 14; color: Look.bright; Rectangle { x: -4; width: 10; height: 8; radius: 2; color: Look.bright } }
                            Repeater { model: cell.s.kills.length
                                Rectangle { required property int index; readonly property var one: cell.s.kills[index] || ({ w: 0, who: "" }); readonly property bool says_: cell.width > 120; x: Math.min(parent.width - width - 4, Math.max(4, (parent.width - 3) * one.w - width / 2)); y: -9; z: 2; height: 16; width: says_ ? fell.implicitWidth + 10 : 6; radius: 3; color: Look.kill
                                    Txt { id: fell; visible: parent.says_; anchors.centerIn: parent; font.pixelSize: 11; color: Look.kill_ink; text: parent.one.who } } }
                            MouseArea { id: over_cell; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; preventStealing: true; hoverEnabled: true
                                ToolTip.visible: containsMouse && !pressed; ToolTip.delay: 600; ToolTip.text: screen.called(cell.s) + (cell.s.was !== cell.s.name && cell.s.was !== cell.s.says ? " · " + Look.t(cell.s.was) : "") + (Math.abs(cell.s.more) > .04 ? " · " + (cell.s.more > 0 ? "+" : "−") + Math.abs(cell.s.more).toFixed(1) + " s" : "")
                                onPressed: (e) => { screen.forceActiveFocus(); screen.takes.visit(cell.s.name, e.x / width) }
                                onPositionChanged: (e) => {                          // on through the shots of the same fight; another one takes a second to load
                                    if (!pressed) return
                                    const at = mapToItem(all, e.x, 5), other = all.childAt(at.x, 5)
                                    if (other && other.s && other.s.clip === cell.s.clip) screen.takes.visit(other.s.name, (at.x - other.x) / other.width)
                                } }
                            Repeater { model: cell.s.tunable && cell.s.there ? 2 : 0
                                MouseArea {
                                    id: edge
                                    required property int index
                                    x: index ? cell.width - 11 : 0; width: 8; height: 86; hoverEnabled: true; cursorShape: Qt.SizeHorCursor; preventStealing: true
                                    property real x0: 0
                                    property real t0: 0
                                    property real scale_: 1
                                    property var before: []
                                    property bool moved: false
                                    Rectangle { visible: edge.containsMouse || edge.pressed; x: edge.index ? 5 : 0; width: 3; height: parent.height; color: Look.accent }
                                    onPressed: (e) => { x0 = mapToItem(strip, e.x, 0).x; t0 = cell.s.span[index]; before = Array.from(strip.widths); scale_ = cell.width / Math.max(.3, cell.s.long); moved = false }
                                    onPositionChanged: (e) => { if (!pressed) return; const d = mapToItem(strip, e.x, 0).x - x0; if (!moved && Math.abs(d) < 3) return; moved = true
                                        const w = Array.from(before), k = cell.index, t = screen.takes.pull(cell.s.name, index, t0 + d / scale_, 5 / scale_); w[k] = before[k] + (t - t0) * scale_ * (index ? 1 : -1); screen.pulls = w }
                                    onReleased: { screen.pulls = null; if (!moved) screen.takes.see(cell.s.name) }
                                    onDoubleClicked: screen.takes.pull_back(cell.s.name, index)
                                    ToolTip.visible: containsMouse && !pressed; ToolTip.delay: 600; ToolTip.text: Look.t(edge.index ? "shots.pull_the_end" : "shots.pull_the_start")
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    function resize() { screen.takes.sizes(picture.width, picture.height, twin.width, twin.height) }
    Component.onCompleted: { renew(); takes.attach(field, ground, twin.eye, [...[0, 1, 2].map((i) => lenses.itemAt(i).eye), probe.eye]); resize() }
}
