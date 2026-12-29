import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import "."

// The film along its seconds: overlay, picture, cuts and hits, song with its beats, sound of the game, other sounds.
Rectangle {
    id: lines
    property var bench
    property real zoom: 1
    readonly property int head: 174
    readonly property var marks: bench.marks
    readonly property var beats: bench.beats
    readonly property real px: Math.max(40, (width - head - 24) / Math.max(long, 4) * zoom)
    // Pieces as they lie now, also while an edge is pulled: what follows moves along.
    property var trim: null                                 // {id, from, long}
    property var carry: null                                // {id, d, to}
    readonly property var pieces: {
        if (!trim) return bench.pieces
        let at = 0; return bench.pieces.map((p) => { const q = p.id === trim.id ? Object.assign({}, p, { from: trim.from, long: trim.long }) : Object.assign({}, p); q.at = at; at += q.long; return q })
    }
    readonly property real long: bench.long
    readonly property real total: pieces.length ? pieces[pieces.length - 1].at + pieces[pieces.length - 1].long : 0
    readonly property bool still: !trim && !carry
    readonly property var cuts: marks.filter((m) => m.kind === "cut")
    readonly property var hits: marks.filter((m) => m.kind !== "cut")
    readonly property bool closer: px > 200
    color: Look.well; bottomLeftRadius: Look.round; bottomRightRadius: Look.round
    implicitHeight: all.height + 12                         // as much as the corners of the window are round

    function on(key) { return bench.picked.includes(key) }
    function scrub(x, first) { if (first) { bench.pick("", false); forceActiveFocus() } bench.go(Math.max(0, x / px)) }
    function caught(t, own) {                               // the nearest beat or cut, when it is close
        if (!bench.snap) return t
        let best = t, off = 8 / px
        for (const s of [...beats, ...cuts.map((m) => m.at)]) if (Math.abs(s - own) > 1e-3 && Math.abs(s - t) < off) { off = Math.abs(s - t); best = s }
        return best
    }
    function late(n) { return Look.t(n > 0 ? "timeline.late" : "timeline.early", { n: Math.abs(n) }) }
    function follow() { const x = head + bench.time * px; if (zoom > 1 && (x < flick.contentX + head + 20 || x > flick.contentX + flick.width - 60)) flick.contentX = Math.max(0, Math.min(flick.contentWidth - flick.width, x - flick.width / 2)) }
    function closerBy(k) { const mid = bench.time; zoom = Math.min(12, Math.max(1, zoom * k)); flick.contentX = Math.max(0, Math.min(Math.max(0, flick.contentWidth - flick.width), head + mid * px - flick.width / 2)) }
    Connections { target: lines.bench; function onMoved() { lines.follow() } }
    FileDialog { id: song; nameFilters: ["Audio (*.mp3 *.wav *.m4a *.flac *.ogg *.opus *.aac)"]; onAccepted: lines.bench.song(selectedFile) }
    FileDialog { id: sound; nameFilters: song.nameFilters; onAccepted: lines.bench.add_sound(String(selectedFile)) }
    function openSong() { song.open() }

    // Loudness of a layer along the film. It is asked for anew when the sound was made anew.
    component Wave: Bars {
        id: wave
        property string kind
        property int turn: 0
        width: lines.long * lines.px; pitch: Math.max(3, width / 4000); colour: Look.tune
        readonly property int many: Math.max(1, Math.floor(width / pitch))
        function ask() { rows = lines.bench.peaks(kind, many).map((v) => v * 1.1) }
        onManyChanged: ask()
        Component.onCompleted: ask()
        Connections { target: lines.bench; function onSounded() { wave.ask() } function onEdited() { if (lines.bench.song_ === "" && wave.kind === "music") wave.rows = [] } }
    }

    Flickable {
        id: flick
        anchors.fill: parent; contentWidth: Math.max(width, lines.head + lines.total * lines.px + 24); contentHeight: height; interactive: false; clip: true
        ScrollBar.horizontal: ScrollBar { height: 8; policy: flick.contentWidth > flick.width + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff; contentItem: Rectangle { radius: 3; color: Look.bar } }
        WheelHandler { acceptedModifiers: Qt.ControlModifier; onWheel: (e) => lines.closerBy(e.angleDelta.y > 0 ? 1.2 : 1 / 1.2) }
        WheelHandler { acceptedModifiers: Qt.NoModifier; orientation: Qt.Vertical; onWheel: (e) => { flick.contentX = Math.max(0, Math.min(flick.contentWidth - flick.width, flick.contentX - e.angleDelta.y)) } }
        Column {
            id: all
            width: flick.contentWidth
            // --- seconds
            Lane {
                high: 26; slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                head: Row { x: 10; height: 26; spacing: 2
                    Key { width: 24; height: 24; icon_: "zoom-out"; tip: Look.tip(Look.t("timeline.zoom_out"), "farther"); enabled: lines.zoom > 1; onClicked: lines.closerBy(1 / 1.5) }
                    Key { width: 24; height: 24; icon_: "zoom-in"; tip: Look.tip(Look.t("timeline.zoom_in_ctrl_and"), "closer"); enabled: lines.zoom < 12; onClicked: lines.closerBy(1.5) } }
                Repeater {
                    id: ticks
                    readonly property real step: lines.px > 260 ? .25 : lines.px > 120 ? .5 : lines.px > 50 ? 1 : 2
                    model: Math.max(1, Math.floor(lines.total / step) + 1)
                    Item { required property int index; readonly property real t: index * ticks.step; readonly property bool whole: t % 1 === 0; x: t * lines.px; height: 26
                        Rectangle { width: 1; height: parent.whole ? 9 : 5; y: 26 - height; color: Look.edge }
                        Txt { visible: parent.whole; x: 4; height: 22; font.pixelSize: 12; color: Look.quiet; text: Look.clock(parent.t) } }
                }
            }
            // --- health bars and fog
            Lane {
                id: cover
                high: 26; name: Look.t("timeline.overlay"); slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                head: Key { anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } width: 24; height: 24; icon_: "plus"; enabled: lines.bench.ready && !lines.bench.video
                    tip: lines.bench.video ? Look.t("timeline.a_video_has_no") : Look.t("timeline.add_health_bars_or"); onClicked: coverMenu.open()
                    Pop { id: coverMenu; y: -implicitHeight - 4; rows: [[Look.t("timeline.health_bars_from_the"), () => lines.bench.cover("bars", false)], [Look.t("timeline.health_bars_all_along"), () => lines.bench.cover("bars", true)],
                                                                        [Look.t("timeline.fog_from_the_needle"), () => lines.bench.cover("fog", false)], [Look.t("timeline.fog_all_along"), () => lines.bench.cover("fog", true)]] } }
                Repeater { model: lines.still ? lines.bench.covers : []
                    Rectangle {
                        id: span
                        required property var modelData
                        required property int index
                        readonly property bool on: lines.on(modelData.key)
                        property real a: slide.moved ? Math.max(0, lines.caught(modelData.start + slide.d / lines.px, modelData.start)) : modelData.start
                        property real b: end.moved ? Math.max(a + .1, lines.caught(modelData.end + end.d / lines.px, modelData.end)) : a + modelData.end - modelData.start
                        x: a * lines.px; width: Math.max(6, (b - a) * lines.px - 1); y: modelData.layer === "fog" ? 13 : 3; height: 10; color: on ? Look.dim : Look.soft; border.color: on ? Look.accent : Look.edge
                        Txt { x: 5; width: parent.width - 8; height: 10; font.pixelSize: 11; elide: Text.ElideRight; color: span.on ? Look.accent : Look.text; text: span.modelData.layer === "bars" ? Look.t("common.health_bars") : Look.t("common.fog") }
                        Grab { id: slide; anchors.fill: parent; lane: cover.field_; enabled: true; onPicked: (more) => { lines.forceActiveFocus(); lines.bench.pick(span.modelData.key, more) } onDropped: { if (!span.modelData.whole) lines.bench.stretch(span.modelData.key, span.a, span.b) } }
                        Grab { id: end; visible: !span.modelData.whole; anchors.right: parent.right; width: 7; height: parent.height; lane: cover.field_; cursorShape: Qt.SizeHorCursor; onDropped: lines.bench.stretch(span.modelData.key, span.modelData.start, span.b) }
                    } }
            }
            // --- the pieces
            Lane {
                id: film
                high: 92; name: Look.t("common.picture"); slid: flick.contentX; color: Look.film; onScrub: (x, first) => lines.scrub(x, first)
                Repeater { model: lines.pieces.length
                    Item {
                        id: piece
                        required property int index
                        readonly property var p: lines.pieces[index]
                        readonly property bool on: lines.on("piece:" + p.id)
                        readonly property bool going: !!lines.carry && lines.carry.id === p.id
                        x: p.at * lines.px + (going ? lines.carry.d : 0); width: Math.max(4, p.long * lines.px); height: 91; z: going ? 3 : 0; opacity: going ? .8 : 1; clip: true
                        Rectangle { anchors.fill: parent; color: Look.film }
                        Txt { x: 7; width: parent.width - 12 - (draft.visible ? draft.width + 4 : 0); height: 18; font.pixelSize: 12; elide: Text.ElideRight; color: piece.on ? Look.accent : Look.quiet; text: (piece.index + 1) + " " + Look.t(piece.p.says) }
                        Txt { id: draft; visible: piece.p.light && parent.width > 120; anchors { right: parent.right; rightMargin: 6 } height: 18; font.pixelSize: 12; color: Look.faint; text: Look.t("timeline.light") }
                        Holes { y: 17; width: parent.width }
                        Row { y: 26; x: 1; height: 56; spacing: 1
                            Repeater { id: cells; model: Math.max(1, Math.min(60, Math.round(piece.width / (56 * lines.bench.ratio + 4))))
                                Rectangle { required property int index; width: (piece.width - 1) / cells.count - 1; height: 56; color: Look.well; clip: true
                                    Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true; retainWhileLoading: true; sourceSize.height: 112
                                        source: piece.p.folder + "/" + String(Math.max(0, Math.round((piece.p.zero + piece.p.from + piece.p.long * (index + .4) / cells.count) * piece.p.fps))).padStart(5, "0") + ".jpg?" + piece.p.stamp } } } }
                        Rectangle { visible: piece.p.velocity.on; y: 54; x: 1; width: parent.width - 2; height: 28; color: Look.veil; Pace { anchors.fill: parent; rows: piece.p.velocity.speed; filled: false } }
                        Holes { width: parent.width; anchors { bottom: parent.bottom } }
                        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Look.line }
                        Rectangle { visible: piece.on; anchors.fill: parent; color: "transparent"; border.color: Look.accent }
                        Grab { id: body; anchors.fill: parent; lane: film.field_; cursorShape: moved ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                            onPulled: (d) => { const mid = piece.p.at + piece.p.long / 2 + d / lines.px; lines.carry = { id: piece.p.id, d: d, to: 1 + lines.pieces.filter((q) => q.id !== piece.p.id && q.at + q.long / 2 < mid).length } }
                            onDropped: { const c = lines.carry; lines.carry = null; if (c.to !== piece.index + 1) lines.bench.run([["move", c.id, c.to]], "") }
                            onPicked: (more) => { lines.forceActiveFocus(); lines.bench.pick("piece:" + piece.p.id, more) } }
                        Repeater { model: 2
                            Grab {
                                id: edge
                                required property int index
                                x: index ? piece.width - 7 : 0; width: 7; height: 91; lane: film.field_; cursorShape: Qt.SizeHorCursor
                                property var was
                                Rectangle { visible: edge.containsMouse || edge.pressed; x: edge.index ? 4 : 0; width: 3; height: parent.height; color: Look.accent }
                                onPressed: was = piece.p
                                onPulled: (d) => {
                                    const v = d / lines.px, w = was
                                    if (index) lines.trim = { id: w.id, from: w.from, long: Math.max(.1, Math.min(w.high - w.from, lines.caught(w.at + w.long + v, w.at + w.long) - w.at)) }
                                    else { const k = Math.min(w.long - .1, Math.max(w.low - w.from, v)); lines.trim = { id: w.id, from: w.from + k, long: w.long - k } } }
                                onDropped: { const t = lines.trim; lines.trim = null; if (t) lines.bench.run([["trim", t.id, t.from.toFixed(4), t.long.toFixed(4)]], "") }
                                onPicked: (more) => { lines.forceActiveFocus(); const n = piece.index + index; if (n > 0 && n < lines.pieces.length) lines.bench.pick("cut:" + lines.pieces[n].id, more); else lines.bench.pick("piece:" + piece.p.id, more) }
                            } }
                    } }
                Rectangle { visible: !!lines.carry; x: { if (!lines.carry) return 0; const rest = lines.pieces.filter((p) => p.id !== lines.carry.id), before = rest.slice(0, lines.carry.to - 1).reduce((a, p) => a + p.long, 0); return before * lines.px - 1 } width: 2; height: 91; color: Look.accent; z: 4 }
            }
            // --- cuts and hits; a slanted line shows how far a hit is from its beat
            Lane {
                id: links
                high: 40; name: Look.t("timeline.cuts_hits"); slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                Repeater { model: lines.still ? lines.hits.filter((m) => m.off !== -999 && m.off !== 0 && Math.abs(m.off) <= 9) : []
                    Item { required property var modelData
                        Rectangle { readonly property real w: (modelData.beat - modelData.at) * lines.px; x: modelData.at * lines.px; width: 1; height: Math.hypot(w, 39); antialiasing: true; transformOrigin: Item.Top; rotation: -Math.atan2(w, 39) * 180 / Math.PI; color: Look.faint }
                        Txt { visible: lines.closer; x: Math.max(modelData.at, modelData.beat) * lines.px + 11; y: 22; height: 16; font.pixelSize: 12; color: Look.quiet; text: lines.late(modelData.off) } } }
                Repeater { model: lines.still ? lines.cuts : []
                    Item {
                        id: cut
                        required property var modelData
                        readonly property bool on: lines.on(modelData.key)
                        x: modelData.at * lines.px - 10; width: 20; height: 24
                        Item { anchors.centerIn: parent; width: 12; height: 14
                            Repeater { model: 2; Item { required property int index; x: index ? 8 : 0; width: 4; height: 14; readonly property color ink: cut.on ? Look.accent : cut.modelData.technique !== "" || over.containsMouse ? Look.bright : Look.faint
                                Rectangle { x: parent.index ? 0 : 3; width: cut.modelData.technique !== "" ? 2 : 1; height: 14; color: parent.ink } Rectangle { width: 4; height: 1; color: parent.ink } Rectangle { y: 13; width: 4; height: 1; color: parent.ink } } } }
                        Rectangle { visible: cut.on; x: 10; y: -92; width: 1; height: 92; color: Look.accent }
                        Grab { id: over; anchors.fill: parent; lane: links.field_; onPicked: (more) => { lines.forceActiveFocus(); lines.bench.pick(cut.modelData.key, more); if (!more) lines.bench.go(Math.max(0, cut.modelData.at - .12)) }
                            ToolTip.visible: containsMouse && !pressed; ToolTip.delay: 500; ToolTip.text: cut.modelData.technique !== "" ? Look.t("technique." + cut.modelData.technique) : Look.t("timeline.plain_cut_click_for") }
                    } }
                Repeater { model: lines.still ? lines.hits : []
                    Item {
                        id: hit
                        required property var modelData
                        readonly property bool on: lines.on(modelData.key)
                        readonly property bool met: modelData.off === 0
                        readonly property real at: pull.moved ? lines.caught(modelData.at + pull.d / lines.px, modelData.at) : modelData.at
                        x: at * lines.px - 9; y: 10; width: 18; height: 22; z: on ? 2 : 1
                        Rectangle { visible: pull.moved; x: 9; y: -200; width: 1; height: 400; color: Look.accent }
                        Rectangle { anchors.centerIn: parent; width: hit.modelData.kill ? 14 : 11; height: width; radius: width / 2; color: hit.on ? Look.accent : hit.modelData.technique !== "" ? (hit.met ? Look.bright : Look.quiet) : Look.well
                            border.width: hit.met ? 3 : 1; border.color: hit.on ? Look.accent : hit.met ? Look.bright : pull.containsMouse ? Look.bright : Look.quiet }
                        Grab { id: pull; anchors.fill: parent; lane: links.field_
                            onDropped: lines.bench.shift(hit.modelData.key, hit.at)
                            onPicked: (more) => { lines.forceActiveFocus(); lines.bench.pick(hit.modelData.key, more); if (!more) lines.bench.go(hit.modelData.at) }
                            ToolTip.visible: containsMouse && !pressed; ToolTip.delay: 500
                            ToolTip.text: (hit.modelData.technique !== "" ? Look.t("technique." + hit.modelData.technique) : Look.t("timeline.no_effect")) + ". " + (hit.modelData.mine ? Look.t("timeline.drag_mark") : Look.t("timeline.drag_hit")) }
                    } }
            }
            // --- the song and its beats
            Lane {
                id: music
                high: 54; name: Look.t("common.music"); slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                head: [Mix { bench: lines.bench; kind: "music"; y: 2 }, Word { x: 14; y: 28; width: 150; text: lines.bench.song_ || Look.t("timeline.choose_a_song"); contentItem: Txt { text: parent.text; small: true; elide: Text.ElideMiddle; font.underline: true; color: parent.hovered ? Look.bright : lines.bench.song_ ? Look.quiet : Look.text } onClicked: song.open() }]
                Wave { kind: "music"; y: 16; height: 36 }
                Txt { visible: lines.bench.song_ === ""; x: 12; height: 53; small: true; color: Look.faint; text: Look.t("timeline.drop_a_song_here", { key: Look.keys.beat }) }
                Repeater { model: lines.beats
                    Item {
                        id: beat
                        required property real modelData
                        required property int index
                        readonly property string key: "beat:" + index
                        readonly property bool on: lines.on(key)
                        visible: modelData <= lines.total + .01
                        readonly property real at: tug.moved ? Math.max(0, modelData + tug.d / lines.px) : modelData
                        x: at * lines.px - 6; width: 12; height: 53
                        Rectangle { x: 6; width: 1; height: 53; color: beat.on || tug.moved ? Look.accent : tug.containsMouse ? Look.bright : Look.quiet }
                        Rectangle { x: 4; width: 5; height: 5; color: beat.on || tug.moved ? Look.accent : Look.quiet }
                        Txt { visible: beat.index === 0 || (beat.modelData - lines.beats[beat.index - 1]) * lines.px > 24; x: 11; height: 14; font.pixelSize: 11; color: beat.on ? Look.accent : Look.quiet; text: beat.index + 1 }
                        Grab { id: tug; anchors.fill: parent; lane: music.field_; onDropped: lines.bench.put_beat(beat.index, beat.at); onPicked: (more) => { lines.forceActiveFocus(); lines.bench.pick(beat.key, more) } }
                    } }
                DropArea { anchors.fill: parent; keys: ["text/uri-list"]; onDropped: (e) => { if (e.urls.length) lines.bench.song(e.urls[0]) } }
            }
            Lane { high: 34; name: Look.t("common.game"); slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                head: Mix { bench: lines.bench; kind: "game"; y: 4 }
                Wave { id: gameWave; kind: "game"; y: 4; height: 26; middle: true; colour: Look.wave }
                Txt { visible: lines.bench.sound_busy && !gameWave.rows.length; x: 12; height: 33; small: true; color: Look.quiet; text: Look.t("common.making_the_sound") } }
            Lane { high: 28; visible: lines.bench.layers.some((l) => l.name === "voices"); name: Look.t("timeline.voices"); slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                head: Mix { bench: lines.bench; kind: "voices"; y: 1 }
                Wave { kind: "voices"; y: 3; height: 22; middle: true; colour: Look.wave } }
            Lane {
                id: sfx
                high: 28; name: "SFX"; slid: flick.contentX; onScrub: (x, first) => lines.scrub(x, first)
                head: [Mix { bench: lines.bench; kind: "sfx"; y: 1 }, Key { x: 46; y: 2; width: 24; height: 24; icon_: "plus"; enabled: lines.bench.ready; tip: Look.t("timeline.add_a_sound_at"); onClicked: sounds.open()
                    Pop { id: sounds; y: -implicitHeight - 4; rows: [[Look.t("timeline.boom"), () => lines.bench.add_sound("boom")], [Look.t("timeline.rise_ends_at_the"), () => lines.bench.add_sound("rise")], [Look.t("timeline.heartbeat"), () => lines.bench.add_sound("heart")], [Look.t("timeline.choose_a_sound_file"), () => sound.open()]] } }]
                Repeater { model: lines.bench.sounds
                    Rectangle {
                        id: bit
                        required property var modelData
                        required property int index
                        readonly property bool on: lines.on(modelData.key)
                        readonly property real at: haul.moved ? Math.max(0, lines.caught(modelData.at + haul.d / lines.px, modelData.at)) : modelData.at
                        x: at * lines.px; y: 4; height: 19; width: Math.max(16, label.implicitWidth + 12); color: on ? Look.dim : Look.soft; border.color: on ? Look.accent : Look.edge
                        Txt { id: label; x: 6; height: 19; font.pixelSize: 12; color: bit.on ? Look.accent : Look.text; text: ({ boom: Look.t("timeline.boom_5"), rise: Look.t("timeline.rise"), heart: Look.t("timeline.heart") })[bit.modelData.made ? bit.modelData.name : ""] || bit.modelData.name }
                        Grab { id: haul; anchors.fill: parent; lane: sfx.field_; onDropped: lines.bench.put_sound(bit.index, bit.at); onPicked: (more) => { lines.forceActiveFocus(); lines.bench.pick(bit.modelData.key, more) } }
                    } }
            }
        }
        // --- the needle
        Item { x: lines.head + lines.bench.time * lines.px; height: all.height; z: 4; visible: x - flick.contentX >= lines.head - 1
            Rectangle { width: 1; height: parent.height; color: Look.accent }
            Rectangle { x: -4; y: 14; width: 9; height: 9; rotation: 45; color: Look.accent; antialiasing: true } }
    }
}
