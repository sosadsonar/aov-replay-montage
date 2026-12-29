import QtQuick
import QtQuick.Controls.Basic
import "."

// What is picked on the timeline, and everything that can be set for it. Without anything picked: how well the hits lie on the song, and the style.
Column {
    id: side
    property var bench
    readonly property var picked: bench.picked
    readonly property var marks: bench.marks.filter((m) => picked.includes(m.key))
    readonly property var cuts: marks.filter((m) => m.kind === "cut")
    readonly property var hits: marks.filter((m) => m.kind !== "cut")
    readonly property var some: hits.length ? hits : cuts
    readonly property var one: some.length === 1 ? some[0] : null
    readonly property var piece: marks.length ? null : bench.pieces.find((p) => picked.includes("piece:" + p.id)) || null
    readonly property var cover: marks.length || piece ? null : bench.covers.find((c) => picked.includes(c.key)) || null
    readonly property string beat: marks.length || piece || cover ? "" : picked.find((k) => k.startsWith("beat:")) || ""
    readonly property var sound: marks.length || piece || cover || beat ? null : bench.sounds.find((s) => picked.includes(s.key)) || null
    readonly property var all: bench.marks.filter((m) => m.kind === "hit")
    readonly property var met: all.filter((m) => m.off === 0)
    readonly property bool mixed: hits.length > 0 && cuts.length > 0
    readonly property bool tuned: some.length > 0 && !mixed
    property bool more: false
    readonly property var curves: bench.eases()
    // What can be chosen for all of them. Nothing is locked: "why" only says what to know before.
    property var offers: []
    readonly property string sign: some.map((m) => m.key + m.technique).join()
    function ask() {
        if (!tuned) { offers = []; return }
        const lists = some.map((m) => bench.choices(m.key))
        offers = lists[0].filter((c) => lists.every((l) => l.some((x) => x.name === c.name)))
            .map((c) => Object.assign({}, c, { why: lists.map((l) => l.find((x) => x.name === c.name).why).find((w) => !!w) || "" }))
        draw.restart()
    }
    Timer { id: draw; interval: 300; onTriggered: if (side.tuned && side.offers.length) side.bench.want_stills(side.keys[0], side.offers.map((c) => c.name)) }
    Connections { target: side.bench; function onEdited() { draw.restart() } }
    onSignChanged: Qt.callLater(ask)
    Connections { target: side.bench; function onOpened() { Qt.callLater(side.ask) } }
    readonly property var keys: some.map((m) => m.key)
    readonly property string chosen: some.length && some.every((m) => m.technique === some[0].technique) ? some[0].technique : "?"
    readonly property var spec: offers.find((c) => c.name === chosen) || null
    readonly property var now: some.length ? some[0] : ({ values: {}, set: {}, strength: 0 })
    readonly property var times: spec ? spec.params.filter((p) => p.unit === "s") : []
    readonly property var details: spec ? spec.params.filter((p) => p.unit !== "s" && !(window.terms.unseen[spec.name] || []).includes(p.name)) : []
    readonly property var whys: ({ cut: Look.t("inspector.these_two_angles_do"), view: Look.t("inspector.does_not_suit_this"), fps: Look.t("inspector.too_few_pictures_slow"),
                                    layers: Look.t("inspector.one_layer"), velocity: Look.t("inspector.velocity_here") })
    // Who sets a value of an effect the app chose keeps that effect.
    function full(values) { return spec && !("use" in values) && !("sound" in values) && some.some((m) => !m.wished) ? Object.assign({ use: chosen, variant: now.variant }, values) : values }
    function put(values, tag) { bench.put(keys, JSON.stringify(full(values)), tag || "") }
    function taste(values) { if (values) bench.taste(keys[0], JSON.stringify(full(values))); else bench.taste("", "") }
    function fine(t) { return Math.floor(t / 60) + ":" + (t % 60).toFixed(2).padStart(5, "0") }
    function sum(k) { return times.reduce((a, p) => a + (k === "now" ? now.values[p.name] || 0 : p[k]), 0) }

    width: parent ? parent.width : 0; padding: 0; spacing: 0
    component Part: Column { x: 16; width: side.width - 32; spacing: 10; topPadding: 14; bottomPadding: 14 }
    component Rule: Rectangle { width: side.width; height: 1; color: Look.line }
    component Say: Txt { width: parent ? parent.width : 0; wrapMode: Text.WordWrap; small: true }

    // --- marks
    Part {
        visible: side.marks.length > 0
        Item { width: parent.width; height: 30; visible: !side.mixed
            Txt { height: 30; head: true; text: !side.one ? Look.t(side.hits.length ? "inspector.hits" : "inspector.cuts", { n: side.some.length })
                : side.cuts.length ? Look.t("inspector.cut_n", { n: side.bench.marks.filter((m) => m.kind === "cut").findIndex((m) => m.key === side.one.key) + 1 })
                : side.one.kill ? Look.t("inspector.the_kill") : side.one.mine ? Look.t("inspector.your_marker") : Look.t("inspector.hit_n", { n: side.all.findIndex((m) => m.key === side.one.key) + 1 }) }
            Txt { visible: !!side.one; anchors { right: look.left; rightMargin: 10 } height: 30; small: true; text: side.one ? side.fine(side.one.at) : "" }
            Key { id: look; visible: !!side.one; anchors.right: parent.right; icon_: "play"; text: Look.t("inspector.preview"); onClicked: side.bench.around(side.one.at) } }
        Txt { visible: side.mixed; head: true; text: Look.t("inspector.markers", { n: side.picked.length }) }
        Say { visible: side.mixed; text: Look.t("inspector.hits_and_cuts_take") }
        Say { visible: !!side.one; text: !side.one ? "" : side.cuts.length ? Look.t(side.one.before) + " → " + Look.t(side.one.says) : Look.t("inspector.in_shot", { n: side.one.n + 1, shot: Look.t(side.one.says) }) + (side.one.kill ? " " + Look.t("common.kills", { who: side.one.what.split(" > ")[0], whom: side.one.what.split(" > ")[1] || "" }) + "." : "") }
        Item { visible: !!side.one && side.hits.length === 1; width: parent.width; height: Math.max(meet.implicitHeight, 30)
            Txt { id: meet; width: parent.width - (fit.visible ? fit.width + 10 : 0); height: parent.height; wrapMode: Text.WordWrap; color: side.one && side.one.off === 0 ? Look.bright : Look.text
                text: !side.one ? "" : side.one.off === 0 ? Look.t("inspector.on_the_beat") : side.one.off === -999 ? Look.t("inspector.no_beats_yet_tap", { key: Look.keys.beat })
                    : Look.t(side.one.off > 0 ? "inspector.late" : "inspector.early", { n: Math.abs(side.one.off) }) }
            Key { id: fit; visible: !!side.one && side.one.off !== 0 && side.one.off !== -999; anchors.right: parent.right; on: true; text: Look.t("inspector.fit_to_the_beat"); tip: Look.t("inspector.the_picture_slides_inside"); onClicked: side.bench.run([["fit", side.one.at]], "") } }
    }
    Rule { visible: side.tuned }
    Part {
        visible: side.tuned
        Item { width: parent.width; height: 22
            Txt { height: 22; color: Look.bright; font.weight: Font.DemiBold; text: side.cuts.length ? Look.t("inspector.transition") : Look.t("inspector.effect") }
            Txt { visible: !auto.visible; anchors.right: parent.right; height: 22; small: true; text: Look.t("inspector.chosen_by_the_app") }
            Word { id: auto; visible: side.some.some((m) => m.wished); anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: Look.t("inspector.let_the_app_choose"); onClicked: side.put({ use: null, variant: null, ease: null, set: null }) } }
        Repeater {
            model: side.cuts.length ? [[null, ...side.offers.filter((c) => c.group === "transition")], side.offers.filter((c) => c.group !== "transition")] : [[null, ...side.offers]]
            Column { id: group; required property var modelData; required property int index; width: parent.width; spacing: 8
            Txt { visible: group.index > 0; topPadding: 4; height: 24; small: true; text: Look.t("inspector.effects_from_the_cut") }
            Grid {
            columns: 3; spacing: 6; width: parent.width
            Repeater {
                model: group.modelData
                AbstractButton {
                    id: tile
                    required property var modelData
                    readonly property bool on: side.chosen === (modelData ? modelData.name : "")
                    readonly property string no: modelData ? modelData.why : ""
                    width: (side.width - 32 - 12) / 3; height: width * .5625 + 24; hoverEnabled: true; focusPolicy: Qt.TabFocus
                    Accessible.name: label.text; Accessible.checked: on
                    onClicked: side.put(modelData ? { use: modelData.name, variant: null, ease: null, set: null } : { use: "none", variant: null, ease: null, set: null })
                    HoverHandler { id: over; cursorShape: Qt.PointingHandCursor; onHoveredChanged: { if (hovered) { wait.use = tile.modelData ? tile.modelData.name : "none"; wait.restart() } else if (wait.use === (tile.modelData ? tile.modelData.name : "none")) { wait.stop(); wait.use = ""; side.taste(null) } } }
                    background: Rectangle { radius: 4; color: tile.on ? Look.dim : "transparent"; border.color: tile.on || tile.visualFocus ? Look.accent : tile.hovered && tile.enabled ? Look.rim : Look.line }
                    contentItem: Item {
                        Rectangle { x: 1; y: 1; width: parent.width - 2; height: (parent.width) * .5625 - 1; color: Look.film; clip: true
                            Image { anchors.fill: parent; source: tile.modelData ? side.bench.stills_[tile.modelData.name] || "" : ""; fillMode: Image.PreserveAspectCrop; asynchronous: true; retainWhileLoading: true }
                            Rectangle { visible: !tile.modelData; anchors.centerIn: parent; width: 1; height: parent.height * .5; color: Look.edge } }
                        Txt { id: label; anchors.bottom: parent.bottom; width: parent.width; height: 23; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 12; elide: Text.ElideRight; color: tile.on ? Look.accent : Look.text
                            text: tile.modelData ? Look.t("technique." + tile.modelData.name) : side.cuts.length ? Look.t("inspector.plain_cut") : Look.t("inspector.none") } }
                    ToolTip.visible: over.hovered && tile.no !== ""; ToolTip.delay: 900; ToolTip.text: side.whys[tile.no] || ""
                }
            }
            } }
        }
        Timer { id: wait; property string use: ""; interval: 110; onTriggered: side.taste({ use: use }) }
    }
    // --- a jump inside a shot
    Rule { visible: side.tuned && !!side.one && side.cuts.length > 0 && side.one.skips.length > 0 }
    Part {
        visible: side.tuned && !!side.one && side.cuts.length > 0 && side.one.skips.length > 0
        Txt { height: 22; color: Look.bright; font.weight: Font.DemiBold; text: Look.t("inspector.jump_cut") }
        Slide { width: parent.width; labels: 92; label: Look.t("inspector.left_out"); unit: " s"; digits: 2; step: .02; from: 0; to: side.one && side.one.skips.length ? Math.max(.1, side.one.skips[1]) : 1; value: side.one && side.one.skips.length ? side.one.skips[0] : 0; onPulled: (v) => side.bench.skip(side.one.piece, v) }
        Say { text: Look.t("inspector.jump_says") }
    }
    Rule { visible: side.tuned && side.cuts.length > 0 }
    Part {
        visible: side.tuned && side.cuts.length > 0
        readonly property real late: side.cuts.length ? side.cuts[0].sound : 0
        Txt { height: 22; color: Look.bright; font.weight: Font.DemiBold; text: Look.t("inspector.sound_of_the_cut") }
        Slide { width: parent.width; labels: 92; label: Look.t("inspector.sound_shift"); unit: " s"; digits: 2; step: .05; from: -1; to: 1; value: parent.late; back: parent.late !== 0 ? Look.t("common.reset") : ""
            onPulled: (v) => side.put({ sound: Math.abs(v) < .025 ? null : Number(v.toFixed(2)) }, "sound"); onReset: side.put({ sound: null }) }
        Say { text: side.cuts.every((m) => m.runs_on) ? Look.t("inspector.sound_runs_on") : parent.late < 0 ? Look.t("inspector.sound_first") : parent.late > 0 ? Look.t("inspector.sound_stays") : Look.t("inspector.sound_with_picture") }
    }
    Rule { visible: !!side.spec }
    Part { visible: !!side.spec
        Ease { width: parent.width; marks: side.some; time: !!side.spec && side.spec.time; table: side.curves; onPut: (values, tag) => side.put(JSON.parse(values), tag); onTried: (values) => side.taste(values ? JSON.parse(values) : null) } }
    Rule { visible: !!side.spec }
    Part {
        visible: !!side.spec
        Slide { visible: side.times.length > 0; width: parent.width; labels: 92; label: Look.t("param.long"); unit: " s"; digits: 2; step: .01; value: side.sum("now"); from: side.sum("low") * .2; to: Math.max(from + .01, side.sum("high") * 3); good: [side.sum("low"), side.sum("high")]
            back: side.times.some((p) => p.name in side.now.set) ? Look.t("common.reset") : ""
            onPulled: (v) => { const all = side.sum("now"), set = {}; side.times.forEach((p) => { set[p.name] = Number((side.now.values[p.name] * v / all).toFixed(4)) }); side.put({ set: set }, "long") }
            onReset: { const set = {}; side.times.forEach((p) => { set[p.name] = null }); side.put({ set: set }) } }
        Slide { width: parent.width; labels: 92; label: Look.t("inspector.strength"); unit: "%"; from: 0; to: 100; step: 1; value: side.now.strength * 100; onPulled: (v) => side.put({ strength: Number((v / 100).toFixed(3)) }, "strength") }
        Flow { visible: !!side.spec && side.spec.variants.length > 1; width: parent.width; spacing: 6
            Txt { width: 92; height: 26; text: Look.t("inspector.variant") }
            Choice { value: side.now.variant; options: side.spec ? side.spec.variants.map((v) => [v, Look.named("variant." + v, v)]) : []; width: Math.min(whole, side.width - 32 - 98); onPick: (v) => side.put({ use: side.chosen, variant: v }) } }
        Word { visible: side.details.length > 0; text: (side.more ? Look.t("inspector.hide_details") : Look.t("inspector.adjust_every_number")); onClicked: side.more = !side.more }
        Repeater { model: side.more ? side.details : []
            Slide {
                required property var modelData
                readonly property bool percent: ["w", "share", "scale"].includes(modelData.unit)
                readonly property real k: percent ? 100 : 1
                readonly property real wide: modelData.high - modelData.low
                width: side.width - 32; labels: 92; label: Look.named("param." + modelData.name, modelData.name)
                unit: percent ? "%" : ({ deg: "°", hz: " Hz", x: "×" })[modelData.unit] || ""; digits: percent ? (modelData.high < .1 ? 1 : 0) : 2
                value: (side.now.values[modelData.name] || 0) * k; from: Math.max(0, modelData.low - wide) * k; to: (modelData.high + wide * 2) * k; step: wide * k / 100; good: [modelData.low * k, modelData.high * k]
                back: modelData.name in side.now.set ? Look.t("common.reset") : ""
                onPulled: (v) => side.put({ set: { [modelData.name]: Number((v / k).toFixed(5)) } }, modelData.name)
                onReset: side.put({ set: { [modelData.name]: null } })
            } }
    }
    Rule { visible: side.tuned && side.some.some((m) => m.mine) }
    Part { visible: side.tuned && side.some.some((m) => m.mine); Word { text: Look.t("inspector.delete_marker"); onClicked: side.bench.erase(side.keys) } }

    // --- a piece
    Part {
        visible: !!side.piece
        Item { width: parent.width; height: 28; Txt { height: 28; head: true; text: side.piece ? Look.t(side.piece.says) : "" } Txt { anchors.right: parent.right; height: 28; small: true; text: side.piece ? side.piece.long.toFixed(2) + " s" : "" } }
        Key { visible: !side.bench.video; width: parent.width; text: Look.t("common.change_the_camera"); onClicked: { window.takes.see(side.piece.shot); window.work.go("shots") } }
    }
    // --- the speed of a piece
    Rule { visible: !!side.piece }
    Part {
        id: speed
        visible: !!side.piece
        readonly property var fast: side.piece ? side.piece.velocity : ({ on: false, params: [], values: {}, set: {}, speed: [], leaps: 0 })
        readonly property var says: ({ slow: "param.slow_part", wide: "param.leap", soft: "param.round", zoom: "param.zoom", shake: "param.shake", blur: "param.blur", every: "param.every" })
        function put(values, tag) { side.bench.leap(side.piece.id, typeof values === "string" ? values : JSON.stringify(values), tag || "") }
        Item { width: parent.width; height: 26
            Txt { height: 26; color: Look.bright; font.weight: Font.DemiBold; text: Look.t("inspector.speed") }
            Choice { anchors.right: parent.right; value: speed.fast.on; options: [[false, Look.t("inspector.even_speed")], [true, "Velocity"]]; onPick: (v) => { if (v !== speed.fast.on) speed.put(v ? {} : "none") } } }
        Pace { visible: speed.fast.on; width: parent.width; height: 58; rows: speed.fast.speed }
        Say { visible: speed.fast.on; text: Look.t("inspector.velocity_sums", { n: speed.fast.leaps, fast: (speed.fast.fastest || 1).toFixed(1), slow: (speed.fast.values.slow || 1).toFixed(2) }) }
        Say { visible: speed.fast.on && !!side.piece && side.piece.close; color: Look.accent; text: Look.t("inspector.velocity_close") }
        Repeater { model: speed.fast.on ? speed.fast.params.filter((p) => p.name === "every" ? side.bench.beats.length === 0 && side.more : p.name !== "soft" || side.more) : []
            Slide {
                required property var modelData
                readonly property bool percent: ["w", "share", "scale"].includes(modelData.unit)
                readonly property real k: percent ? 100 : 1
                width: side.width - 32; labels: 112; label: Look.t(speed.says[modelData.name]); unit: percent ? "%" : modelData.unit === "s" ? " s" : "×"; digits: percent ? (modelData.high < .1 ? 1 : 0) : 2
                value: (speed.fast.values[modelData.name] || 0) * k; from: modelData.least * k; to: Math.min(modelData.most, modelData.high * 2.5) * k; step: (to - from) / 100; good: [modelData.low * k, modelData.high * k]
                back: modelData.name in speed.fast.set ? Look.t("common.reset") : ""
                onPulled: (v) => speed.put({ [modelData.name]: Number((v / k).toFixed(4)) }, "velocity " + modelData.name)
                onReset: speed.put({ [modelData.name]: null })
            } }
        Say { visible: speed.fast.on && side.bench.beats.length === 0; text: Look.t("inspector.velocity_no_beats", { key: Look.keys.beat }) }
        Word { visible: speed.fast.on; text: side.more ? Look.t("inspector.hide_details") : Look.t("inspector.adjust_every_number"); onClicked: side.more = !side.more }
        Say { visible: speed.fast.on; text: Look.t("inspector.velocity_says") }
        Word { visible: side.bench.pieces.some((p) => p.above && !p.velocity.on); text: Look.t("inspector.velocity_all"); onClicked: side.bench.leap("all", JSON.stringify(speed.fast.set), "") }
        Word { visible: side.bench.pieces.filter((p) => p.velocity.on).length > 1; text: Look.t("inspector.velocity_none"); onClicked: side.bench.leap("none", "{}", "") }
    }
    Rule { visible: !!side.piece }
    Part {
        visible: !!side.piece
        Grid { columns: 2; columnSpacing: 14; rowSpacing: 4
            Txt { height: 22; small: true; text: Look.t("inspector.source") } Txt { height: 22; text: side.piece ? side.piece.fps >= 60 ? Look.t("inspector.fps_slow", { n: side.piece.fps }) : side.piece.fps + " fps" : "" }
            Txt { height: 22; small: true; text: Look.t("inspector.pictures") } Txt { height: 22; text: !side.piece ? "" : side.piece.light ? Look.t("inspector.light_not_rendered_yet") : side.bench.video ? "Video" : Look.t("inspector.rendered") } }
        Say { text: Look.t("inspector.drag_an_edge_to") }
        Word { enabled: side.bench.pieces.length > 1; text: Look.t("inspector.remove_this_shot"); onClicked: side.bench.erase(side.picked) }
    }
    // --- health bars or fog
    Part {
        visible: !!side.cover
        Txt { head: true; text: !side.cover ? "" : side.cover.layer === "bars" ? Look.t("common.health_bars") : Look.t("common.fog") }
        Say { text: !side.cover ? "" : side.cover.whole ? Look.t("inspector.over_the_whole_film") : Look.t("inspector.drag_its_right_edge") }
        Say { visible: !!side.cover && side.cover.layer === "fog" && side.cover.light; text: Look.t("inspector.fog_needs_depth_so"); color: Look.accent }
        Word { text: Look.t("inspector.remove_it"); onClicked: side.bench.erase([side.cover.key]) }
    }
    // --- a beat, a sound
    Part {
        visible: side.beat !== ""
        Txt { head: true; text: Look.t("inspector.beat") }
        Say { text: Look.t("inspector.drag_to_move_beats") }
        Word { text: Look.t("inspector.delete_the_selected_beats"); onClicked: side.bench.erase(side.picked) }
        Word { text: Look.t("inspector.clear_all_beats"); onClicked: side.bench.no_beats() }
    }
    Part {
        visible: !!side.sound
        Item { width: parent.width; height: 28; Txt { height: 28; head: true; text: side.sound ? side.sound.name : "" } Txt { anchors.right: parent.right; height: 28; small: true; text: side.sound ? side.fine(side.sound.at) : "" } }
        Word { text: Look.t("inspector.delete_this_sound"); onClicked: side.bench.erase(side.picked) }
    }
    // --- nothing picked
    Part {
        visible: side.picked.length === 0
        Txt { head: true; text: Look.t("inspector.hits_on_the_beat") }
        Item { width: parent.width; height: 44; visible: side.all.length > 0
            Rectangle { width: parent.width; height: 1; color: Look.line } Rectangle { y: 43; width: parent.width; height: 1; color: Look.line }
            Repeater { model: side.all
                Rectangle { required property var modelData; required property int index; readonly property real d: modelData.off === -999 ? 0 : Math.max(-26, Math.min(26, modelData.off * 4))
                    x: (index + .5) / side.all.length * parent.width; width: modelData.off === 0 ? 2 : 1; height: Math.hypot(44, d); y: 44 - height; transformOrigin: Item.Bottom; rotation: Math.atan2(d, 44) * 180 / Math.PI; antialiasing: true; color: modelData.off === 0 ? Look.bright : Look.faint } } }
        Say { text: !side.all.length ? Look.t("inspector.no_hits_yet_press", { key: Look.keys.marker }) : !side.bench.beats.length ? Look.t("inspector.choose_a_song_play", { key: Look.keys.beat }) : Look.t("inspector.on_beat", { n: side.met.length, of: side.all.length }) }
        Row { spacing: 14; visible: side.bench.beats.length > 0 && side.met.length < side.all.length
            Word { text: Look.t("inspector.fit_the_strongest_hits"); onClicked: side.bench.run([["fit", "all"]], "") }
            Word { text: Look.t("inspector.show_one_that_is"); onClicked: { const m = side.all.find((x) => x.off !== 0); side.bench.pick(m.key, false); side.bench.go(m.at) } } }
    }
    Rule { visible: side.picked.length === 0 }
    Part {
        visible: side.picked.length === 0
        Txt { head: true; text: Look.t("inspector.style") }
        Choice { width: parent.width; value: side.bench.style; options: [["", Look.t("inspector.balanced")], ["hype", Look.t("inspector.hype")], ["velocity", "Velocity"], ["cinematic", Look.t("inspector.cinematic")], ["theme", Look.t("inspector.theme")]]; onPick: (v) => side.bench.restyle(v) }
        Say { text: Look.t("inspector.the_app_uses_it") }
    }
}
