import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import "."

// The way out, in the column beside the timeline: what the file will be, what may still be wrong with the film, and the button.
Item {
    id: side
    readonly property var bench: window.bench
    readonly property var work: window.work
    readonly property var job: work.exporting
    readonly property bool busy: !!job.name
    readonly property bool upright: bench.ratio < 1
    readonly property var off: bench.beats.length ? bench.marks.filter((m) => m.kind === "hit" && m.off !== 0) : []
    readonly property int drafts: work.drafts_
    readonly property int inner: width - 32
    readonly property var steps: ({ render: Look.t("export.rendering_the_missing_shots"), light: Look.t("export.gathering_the_pictures"), dress: Look.t("common.drawing_the_overlay"),
                                     plan: Look.t("export.working_out_the_keyframes"), cut: Look.t("export.writing_the_film"), clean: Look.t("export.writing_the_clean_clips") })
    signal leave()
    FileDialog { id: where; fileMode: FileDialog.SaveFile; defaultSuffix: "mp4"; nameFilters: ["MP4 (*.mp4)", "ProRes (*.mov)"]; onAccepted: side.work.export(selectedFile) }

    component Line: Item { property string says; default property alias inside: seat.data; width: side.inner; height: 28; Txt { height: 28; small: true; text: parent.says } Item { id: seat; anchors.right: parent.right; width: childrenRect.width; height: 28 } }
    component Check: Item { id: check; property bool warns; property string says; property string todo: ""; signal act(); width: side.inner; height: told.implicitHeight + (todo !== "" ? 24 : 0)
        Rectangle { width: 1; height: parent.height; color: check.warns ? Look.accent : Look.faint }
        Txt { id: told; x: 13; width: parent.width - 13; wrapMode: Text.WordWrap; text: check.says }
        Word { visible: check.todo !== ""; x: 13; y: told.implicitHeight + 3; text: check.todo; onClicked: check.act() } }

    Flickable {
        anchors { fill: parent; bottomMargin: foot.height } contentHeight: words.height + 28; clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: Bar {}
        Column {
            id: words
            x: 16; y: 14; width: side.inner; spacing: 10; enabled: !side.busy
            Item { width: parent.width; height: 28
                Txt { head: true; height: 28; text: Look.t("export.export") }
                Key { anchors { right: parent.right; rightMargin: -6 } icon_: "x"; tip: Look.t("export.back"); onClicked: side.leave() } }
            Line { says: Look.t("common.frame")
                Choice { visible: side.work.mode === "match"; y: 1; value: side.upright; options: [[false, "16:9"], [true, "9:16"]]; onPick: (v) => { window.takes.set_upright(v); side.work.relay() } }
                Txt { visible: side.work.mode !== "match"; height: 28; text: side.upright ? "9:16" : "16:9" } }
            Line { says: Look.t("export.size"); Choice { y: 1; value: side.work.size; options: [["1080", "1080p"], ["720", "720p"]]; onPick: (v) => side.work.size = v } }
            Line { says: Look.t("export.frame_rate"); Choice { y: 1; value: side.work.rate; options: [[30, "30"], [60, "60"]]; onPick: (v) => side.work.rate = v } }
            Line { visible: side.work.mode === "match"; says: Look.t("export.also_write_clean_clips")
                Tick { on: side.work.clean; says: Look.t("export.also_write_clean_clips"); onClicked: side.work.clean = !side.work.clean } }
            Txt { visible: side.work.mode === "match"; width: parent.width; wrapMode: Text.WordWrap; small: true; text: Look.t("export.another_frame_or_frame") }
            Rectangle { x: -16; width: side.width; height: 1; color: Look.line }
            Check { warns: side.off.length > 0; says: !side.bench.song_ ? Look.t("export.the_film_has_no") : !side.bench.beats.length ? Look.t("export.no_beats_were_tapped")
                    : side.off.length ? Look.t("export.off_beat", { n: side.off.length }) : Look.t("export.every_hit_is_on")
                todo: side.off.length ? Look.t("export.fix") : ""; onAct: { const m = side.off[0]; side.leave(); side.bench.pick(m.key, false); side.bench.go(m.at) } }
            Check { visible: side.work.mode === "match"; warns: side.drafts > 0; says: side.drafts ? Look.t("export.unrendered", { n: side.drafts, time: Look.minutes(side.work.drafts_left) }) : Look.t("export.every_shot_is_rendered") }
        }
    }
    Item {
        id: foot
        anchors.bottom: parent.bottom; width: parent.width; height: said.visible ? 53 + said.height + 12 : 53
        Rectangle { width: parent.width; height: 1; color: Look.line }
        Txt { id: said; visible: side.busy || side.work.written !== ""; x: 16; y: 11; width: side.inner; wrapMode: Text.WordWrap; color: side.busy ? Look.bright : Look.quiet
            text: side.busy ? Look.t("export.step", { what: (side.job.waits ? Look.t("export.waiting") : side.steps[side.job.name]) + (side.job.share > 0 ? " " + Math.floor(side.job.share * 100) + "%" : ""), n: side.job.n, of: side.job.of })
                : Look.t("export.finished", { file: side.work.written.split("/").pop() }) }
        Row { anchors { right: parent.right; rightMargin: 16; bottom: parent.bottom; bottomMargin: 11 } spacing: 8
            Key { visible: side.busy; text: Look.t("export.cancel"); onClicked: side.work.stop_export() }
            Key { visible: !side.busy && side.work.written !== ""; text: Look.t("export.open_folder"); onClicked: side.work.show_output() }
            Key { objectName: "write"; visible: !side.busy; go: true; enabled: side.bench.ready; text: side.drafts ? Look.t("export.render_then_export") : Look.t("export.choose_place"); onClicked: { where.selectedFile = side.work.suggestion; where.open() } } }
    }
}
