import QtQuick
import QtQuick.Controls.Basic
import "."

// How the effect gathers and loses speed: the common curves, one that is drawn by hand, and the thirty of easings.net. The mouse over one plays the effect with it.
Column {
    id: easing
    property var marks: []
    property bool time: false                               // the effect changes time: a curve that goes back plays the film backwards for a moment
    property var table: ({})
    signal put(string values, string tag)
    signal tried(string values)                             // "" when the mouse is gone
    property string under: ""                               // the curve under the mouse, shown large
    readonly property var families: ["Sine", "Quad", "Cubic", "Quart", "Quint", "Expo", "Circ", "Back", "Elastic", "Bounce"]
    readonly property var parts: /^ease(InOut|In|Out)([A-Z]\w+)$/.exec(under || ease.name)
    function back_(name) { return back.includes(name) || /(Back|Elastic|Bounce)$/.test(name) }
    function over(name, on) { if (on) { under = name; tried(JSON.stringify({ ease: name })) } else if (under === name) { under = ""; tried("") } }
    readonly property var ease: marks.length ? marks[0].ease : { name: "", bezier: [] }
    readonly property bool one: marks.every((m) => m.ease.name === ease.name && String(m.ease.bezier) === String(ease.bezier))
    readonly property var back: ["overshoot", "bounce", "elastic"]
    property var held: null                                 // the four numbers while a handle is pulled
    readonly property var points: held || large.points
    spacing: 8

    function round(v) { return Math.round(v * 100) / 100 }
    function choose(name) { put(JSON.stringify({ ease: name === "custom" ? (large.points || [.65, 0, .35, 1]) : name }), "") }

    Item { width: parent.width; height: 24
        Txt { height: 24; text: Look.t("ease.title"); color: Look.bright; font.weight: Font.DemiBold }
        Word { anchors { right: parent.right; verticalCenter: parent.verticalCenter } visible: easing.ease.name !== ""; text: Look.t("common.reset"); onClicked: easing.put(JSON.stringify({ ease: null }), "") } }
    Grid {
        columns: 4; spacing: 6; width: parent.width
        Repeater {
            model: ["linear", "in", "out", "in_out", "overshoot", "bounce", "elastic", "custom"]
            AbstractButton {
                id: tile
                required property string modelData
                readonly property bool on: easing.one && easing.ease.name === modelData
                width: (easing.width - 18) / 4; height: 66; hoverEnabled: true; focusPolicy: Qt.TabFocus

                Accessible.name: window.terms.eases[modelData]; Accessible.checked: on
                onClicked: easing.choose(modelData)
                HoverHandler { id: over; cursorShape: Qt.PointingHandCursor; onHoveredChanged: if (tile.modelData !== "custom") easing.over(tile.modelData, hovered) }
                background: Rectangle { radius: 4; color: tile.on ? Look.dim : Look.room; border.color: tile.on || tile.visualFocus ? Look.accent : tile.hovered ? Look.rim : Look.line }
                contentItem: Item {
                    Curve { x: 2; width: parent.width - 4; height: 46; name: tile.modelData; table: easing.table; bezier: tile.modelData !== "custom" ? [] : easing.ease.name === "custom" ? easing.ease.bezier : [.2, .75, .75, .2]; ink: tile.on ? Look.accent : Look.text }
                    Txt { y: 45; width: parent.width; height: 18; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 12; color: tile.on ? Look.accent : Look.quiet; text: window.terms.eases[tile.modelData] } }
            }
        }
    }
    Txt { width: parent.width; height: 34; wrapMode: Text.WordWrap; small: true
        text: { const name = easing.under || (easing.one ? easing.ease.name : ""), p = easing.parts
            if (name === "") return Look.t(easing.one ? "ease.the_effect_uses_a" : "ease.these_markers_differ")
            const said = p ? name + ": " + Look.t("ease.way_" + p[1].toLowerCase()) + ". " + Look.t("ease.family_" + p[2].toLowerCase()) : Look.t("ease." + name)
            return said + (easing.time && easing.back_(name) ? ". " + Look.t("ease.the_film_would_run") : "") } }
    Item {
        id: box
        readonly property string name: easing.under || (easing.one ? easing.ease.name : "")
        width: parent.width; height: 126
        Curve {
            id: large
            anchors.fill: parent; large: true; table: easing.table; name: box.name || "in_out"; bezier: easing.held || (easing.under ? [] : easing.ease.bezier); ink: box.name === "" ? "transparent" : Look.bright
            tall: ["overshoot", "elastic"].includes(name) || /(Back|Elastic)$/.test(name) || (!!points && (points[1] > 1.1 || points[3] > 1.1 || points[1] < -.1 || points[3] < -.1))
        }
        FrameAnimation { id: clock; running: box.name !== "" && easing.visible; readonly property real u: Math.min(1, (elapsedTime % 1.7) / 1.1) }
        Rectangle { visible: box.name !== ""; width: 7; height: 7; radius: 4; color: Look.accent; x: large.px(clock.u) - 3.5; y: large.py(large.run(clock.u)) - 3.5 }
        Rectangle { visible: box.name !== ""; width: 9; height: 9; radius: 5; color: Look.accent; x: large.px(large.run(clock.u)) - 4.5; y: box.height - 13.5 }
        Repeater { model: large.points && easing.one && easing.ease.name !== "" && easing.under === "" ? 2 : 0
            Item {
                id: hand
                required property int index
                readonly property real hx: large.px(large.points[index * 2])
                readonly property real hy: large.py(large.points[index * 2 + 1])
                readonly property real ox: large.px(index)
                readonly property real oy: large.py(index)
                Rectangle { x: hand.ox; y: hand.oy; width: Math.hypot(hand.hx - hand.ox, hand.hy - hand.oy); height: 1; transformOrigin: Item.TopLeft; rotation: Math.atan2(hand.hy - hand.oy, hand.hx - hand.ox) * 180 / Math.PI; color: Look.accent; antialiasing: true }
                Rectangle { x: hand.hx - 5; y: hand.hy - 5; width: 10; height: 10; radius: 5; color: grip.pressed || grip.containsMouse ? Look.glow : Look.accent }
                MouseArea { id: grip; x: hand.hx - 12; y: hand.hy - 12; width: 24; height: 24; hoverEnabled: true; preventStealing: true; cursorShape: Qt.PointingHandCursor
                    onPositionChanged: (e) => {
                        if (!pressed) return
                        const at = mapToItem(large, e.x, e.y), p = Array.from(large.points), low = -.4, high = 1.6
                        p[hand.index * 2] = easing.round(Math.min(1, Math.max(0, (at.x - large.side) / (large.width - 2 * large.side))))
                        p[hand.index * 2 + 1] = easing.round(Math.min(high, Math.max(low, large.low + (large.floor_ - at.y) / (large.floor_ - large.roof) * (large.high - large.low))))
                        easing.held = p
                    }
                    onReleased: { const p = easing.held; easing.held = null; if (p) easing.put(JSON.stringify({ ease: p }), "") } }
            } }
    }
    Row { visible: easing.one && easing.ease.name !== "" && !!large.points && easing.under === ""; spacing: 10
        Txt { height: 28; small: true; text: Look.t("ease.bezier") }
        TextField {
            id: numbers
            width: 190; height: 28; color: Look.text; font.pixelSize: 13; selectByMouse: true; leftPadding: 8
            text: large.points ? large.points.join(", ") : ""
            readonly property var read: text.split(/[\s,;]+/).filter(Boolean).map(Number)
            readonly property bool good: read.length === 4 && read.every(isFinite) && read[0] >= 0 && read[0] <= 1 && read[2] >= 0 && read[2] <= 1 && [read[1], read[3]].every((v) => v >= -3 && v <= 4)
            background: Rectangle { radius: 4; color: Look.room; border.color: !numbers.good ? Look.bad : numbers.activeFocus ? Look.accent : Look.edge }
            onEditingFinished: { if (good && String(read) !== String(large.points)) easing.put(JSON.stringify({ ease: read }), ""); text = Qt.binding(() => large.points ? large.points.join(", ") : ""); focus = false }
        } }
    // The library: a family in every group, its three ways side by side: in, out, in and out.
    Txt { topPadding: 4; height: 24; small: true; text: Look.t("ease.library") }
    Grid {
        columns: 2; columnSpacing: 12; rowSpacing: 6; width: parent.width
        Repeater {
            model: easing.families
            Column {
                id: family
                required property string modelData
                spacing: 2; width: (easing.width - 12) / 2
                Txt { height: 16; font.pixelSize: 12; color: easing.ease.name.endsWith(family.modelData) ? Look.accent : Look.quiet; text: family.modelData }
                Row { spacing: 3
                    Repeater {
                        model: ["In", "Out", "InOut"]
                        AbstractButton {
                            id: small
                            required property string modelData
                            readonly property string name: "ease" + modelData + family.modelData
                            readonly property bool on: easing.one && easing.ease.name === name
                            width: (family.width - 6) / 3; height: 36; hoverEnabled: true; focusPolicy: Qt.TabFocus
                            Accessible.name: name; Accessible.checked: on
                            onClicked: easing.choose(name)
                            HoverHandler { cursorShape: Qt.PointingHandCursor; onHoveredChanged: easing.over(small.name, hovered) }
                            background: Rectangle { radius: 4; color: small.on ? Look.dim : Look.room; border.color: small.on || small.visualFocus ? Look.accent : small.hovered ? Look.rim : Look.line }
                            contentItem: Curve { dots: false; name: small.name; table: easing.table; ink: small.on ? Look.accent : Look.text }
                        }
                    } }
            }
        }
    }
}
