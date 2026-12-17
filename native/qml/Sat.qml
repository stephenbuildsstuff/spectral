// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Satellites: when the Meteor weather satellites pass over, recording a pass, and the pictures made from one.
// Left: the next pass, the three buttons (where this kit can record), the passes. Right: the pictures, by pass.
// Receive only.
Item {
    id: sat
    property var st: ({})
    property var dialogs: null
    readonly property var s: st.sat || null
    readonly property var b: st.satb || ({})
    readonly property bool canRec: s !== null && !!s.can_record
    readonly property var passes: s ? (s.passes || []) : []
    readonly property var gallery: s ? (s.gallery || []) : []
    property string zone: "list"                 // "btns", "list" or "gal"
    property int sel: 0
    property var open: null                      // the picture on show: [capture, index]
    signal back()
    signal say(string message, bool bad)

    readonly property var wday: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    function two(n) { return (n < 10 ? "0" : "") + n }
    function shortName(n) { return String(n || "").replace("Meteor-M2 ", "M2-") }
    function when(t) { var d = new Date(t * 1000), hm = two(d.getHours()) + ":" + two(d.getMinutes()); return d.toDateString() === new Date().toDateString() ? hm : wday[d.getDay()] + " " + hm }
    function age(x) { return x === undefined || x === null ? "" : x < 60 ? Math.round(x) + " s" : x < 3600 ? Math.round(x / 60) + " min" : Math.round(x / 3600) + " h" }
    function mmss(x) { x = Math.round(x || 0); return Math.floor(x / 60) + ":" + two(x % 60) }
    function mark(m) { return !m ? "" : m === "picked" ? "will record" : m === "recording" ? "● recording" : m }
    function img(f) { return "http://" + hub.address + "/api/sat/img?f=" + encodeURIComponent(f) }
    readonly property string nowLine: {
        var now = Date.now() / 1000, rec = b.rec
        if (!s) return ""
        if (rec) return rec.los > now ? "● Recording " + rec.sat + " · " + mmss(rec.los - now) + " left" : "● " + rec.sat + ": SatDump is making the pictures…"
        if (b.next) { var p = b.next; return "Next: " + shortName(p.sat) + " at " + when(p.aos) + " · " + Math.round(p.max_el) + "° · " + Math.round(p.secs / 60) + " min"
            + (p.aos > now ? " (in " + age(p.aos - now) + ")" : " (now)") + (canRec && (p.mark === "picked" || s.auto) ? " · will record" : "") }
        return passes.length ? "No pass over " + s.min_el + "° in the next day and a half" : ""
    }
    function pressButton(i) {
        if (i === 0) hub.act({a: "sat_auto", on: !s.auto})
        else if (i === 1) dialogs.menu("Record passes higher than", "Low passes are short and noisy; 25° or more gives the best pictures.", [10, 15, 20, 25, 30, 40, 50].map(function (v) {
            return {t: v + "°", cls: v === s.min_el ? "cur" : "", fn: function () { hub.act({a: "sat_min", v: v}) }} }))
        else if (b.next) hub.act({a: "sat_pick", id: b.next.id, on: true})
        else say("No pass to record in the next day and a half", false)
    }
    function pressPass(p) { if (!p) return; if (canRec) hub.act({a: "sat_pick", id: p.id, on: p.mark !== "picked"}); else say("This kit shows pass times only: it cannot record a pass yet.", false) }
    function pressCapture(c) {
        var g = gallery[c]
        if (!g) return
        var o = []
        if (g.imgs.length) o.push({t: "Look at the pictures (" + g.imgs.length + ")", fn: function () { sat.open = [c, 0] }})
        o.push({t: "Delete", cls: "bad", fn: function () {
            dialogs.confirm("Delete these pictures?", g.imgs.length + " pictures and the recording of " + (g.sat || g.dir) + " are deleted from the kit. This cannot be undone.",
                            function () { hub.act({a: "sat_del", dir: g.dir}) }) }})
        dialogs.menu(shortName(g.sat) + " · " + (g.start ? when(g.start) : g.dir), g.imgs.length ? "" : "No pictures (yet): SatDump makes them after the pass.", o)
    }
    readonly property var keys: open ? [["◀▶", "next picture"], ["B", "close"]]
        : zone === "btns" ? [["◀▶", "button"], ["A", "press"], ["▼", "passes"], ["B", "back"]]
        : zone === "gal" ? [["▲▼", "pass"], ["A", "pictures · delete"], ["◀", "passes"], ["B", "back"]]
        : [["▲▼", "pass"], ["A", canRec ? "record it · or not" : "—"], ["▶", "pictures"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (open) {
            var g = gallery[open[0]]
            if (!g || !g.imgs.length) { open = null; return }
            if (name === "left" || name === "right") open = [open[0], (open[1] + (name === "right" ? 1 : -1) + g.imgs.length) % g.imgs.length]
            else if (name === "a" || name === "b" || name === "back") open = null
            return
        }
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (zone === "btns") {
            if (name === "left") sel = Math.max(0, sel - 1)
            else if (name === "right") sel = Math.min(2, sel + 1)
            else if (name === "a") pressButton(sel)
            else if (name === "down" && passes.length) { zone = "list"; sel = 0 }
        } else if (zone === "list") {
            if (name === "up") { if (sel > 0) sel--; else if (canRec) { zone = "btns"; sel = 0 } }
            else if (name === "down") sel = Math.min(passes.length - 1, sel + 1)
            else if (name === "a") pressPass(passes[sel])
            else if (name === "right" && gallery.length) { zone = "gal"; sel = 0 }
        } else {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(gallery.length - 1, sel + 1)
            else if (name === "a") pressCapture(sel)
            else if (name === "left") { zone = "list"; sel = 0 }
        }
    }
    onGalleryChanged: if (zone === "gal" && sel >= gallery.length) { if (gallery.length) sel = gallery.length - 1; else { zone = "list"; sel = 0 } }
    onPassesChanged: if (zone === "list" && sel >= passes.length) sel = Math.max(0, passes.length - 1)

    Rectangle {
        id: left
        x: Theme.px(8); y: Theme.px(8); width: Math.round(parent.width * 0.56); height: parent.height - Theme.px(16)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Text { id: h; x: Theme.px(10); y: Theme.px(8); text: "METEOR PASSES · " + sat.passes.length; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.small; bold: true; letterSpacing: 1.6 * Theme.u } }
        Text {
            id: nowText
            x: Theme.px(10); y: Theme.px(30); width: parent.width - Theme.px(20); elide: Text.ElideRight
            text: sat.s ? sat.nowLine : (sat.b.installed === false ? "The satellite module is not installed." : "Working out the passes…")
            color: sat.b.rec ? Theme.red : Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
        }
        Row {
            id: btns
            visible: sat.canRec
            x: Theme.px(10); y: Theme.px(56); spacing: Theme.px(5); height: visible ? Theme.px(28) : 0
            Repeater {
                model: sat.s ? ["Auto record: " + (sat.s.auto ? "on" : "off"), "Over " + sat.s.min_el + "°", "Record the next pass"] : []
                Rectangle {
                    readonly property bool current: sat.zone === "btns" && sat.sel === index
                    readonly property bool lit: index === 0 && sat.s && !!sat.s.auto
                    width: bl.implicitWidth + Theme.px(22); height: Theme.px(28); radius: Theme.px(5); color: lit ? "#0c2424" : Theme.panel2
                    border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : lit ? Theme.green2 : Theme.line
                    Text { id: bl; anchors.centerIn: parent; text: modelData; color: parent.lit ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                    MouseArea { anchors.fill: parent; onClicked: { sat.zone = "btns"; sat.sel = index; sat.pressButton(index) } }
                }
            }
        }
        Text {
            visible: sat.s !== null && sat.passes.length === 0
            x: Theme.px(14); y: list.y + Theme.px(4); width: parent.width - Theme.px(28); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: sat.s && (sat.s.tle || {}).src === "none" ? "Pass times need to know where the kit is: switch the GPS on and give it a view of the sky (one fix is enough)."
                                                            : "No passes worked out yet (orbit data: " + ((sat.s && (sat.s.tle || {}).state) || "?") + ")."
        }
        ListView {
            id: list
            x: Theme.px(8); y: btns.y + btns.height + Theme.px(8); width: parent.width - Theme.px(16); height: note.y - y - Theme.px(6)
            clip: true; interactive: false; model: sat.passes
            readonly property int wanted: sat.zone === "list" ? sat.sel : 0
            onWantedChanged: positionViewAtIndex(wanted, ListView.Contain)
            delegate: Item {
                readonly property bool current: sat.zone === "list" && sat.sel === index
                width: list.width; height: Theme.px(26); opacity: sat.s && modelData.max_el < sat.s.min_el ? 0.55 : 1
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line }
                Text { id: p0; x: Theme.px(8); width: Theme.px(84); anchors.verticalCenter: parent.verticalCenter; text: sat.when(modelData.aos); color: Theme.green; font { family: Theme.mono; pixelSize: Theme.body } }
                Text { id: p2; anchors { right: parent.right; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter } text: Math.round(modelData.max_el) + "° " + Math.round(modelData.secs / 60) + " min"; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.body } }
                Text {
                    anchors { left: p0.right; leftMargin: Theme.px(6); right: p2.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight; color: modelData.mark === "recording" ? Theme.red : modelData.mark ? Theme.amber : Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                    text: sat.shortName(modelData.sat) + " · " + (modelData.dir === "north to south" ? "N→S" : "S→N") + " · " + (modelData.day ? "day" : "night") + (modelData.note ? " · weak" : "")
                        + (modelData.mark ? " · " + sat.mark(modelData.mark) : "")
                }
                MouseArea { anchors.fill: parent; onClicked: { sat.zone = "list"; sat.sel = index; sat.pressPass(modelData) } }
            }
        }
        Text {
            id: note
            x: Theme.px(10); width: parent.width - Theme.px(20); y: parent.height - height - Theme.px(8); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: {
                if (!sat.s) return ""
                var t = sat.s.tle || {}, src = ({gps: "GPS", last: "last GPS fix", none: "no GPS fix yet (pass times need one)"})[t.src] || "?"
                return "Place: " + src + " · orbit data " + (t.age !== undefined && t.age !== null ? sat.age(t.age) + " old" : t.state || "?")
                    + (sat.canRec ? " · needs an outdoor 137 MHz antenna" : sat.s.satdump ? " · pass times only (SatDump on this kit cannot decode LRPT yet)" : " · pass times only (SatDump not installed)")
            }
        }
    }
    Rectangle {
        anchors { left: left.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Text { x: Theme.px(10); y: Theme.px(8); text: "PICTURES"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.small; bold: true; letterSpacing: 1.6 * Theme.u } }
        Text { visible: sat.gallery.length === 0; x: Theme.px(12); y: Theme.px(32); text: "No pictures yet. A recorded pass shows here."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
        ListView {
            id: gal
            x: Theme.px(8); y: Theme.px(30); width: parent.width - Theme.px(16); height: parent.height - y - Theme.px(8)
            clip: true; interactive: false; model: sat.gallery; spacing: Theme.px(6)
            readonly property int wanted: sat.zone === "gal" ? sat.sel : 0
            onWantedChanged: positionViewAtIndex(wanted, ListView.Contain)
            delegate: Rectangle {
                readonly property bool current: sat.zone === "gal" && sat.sel === index
                width: gal.width; height: Theme.px(96); radius: Theme.px(5); color: Theme.panel3
                border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : Theme.line
                Text {
                    x: Theme.px(8); y: Theme.px(5); width: parent.width - Theme.px(16); elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
                    text: sat.shortName(modelData.sat) + " · " + (modelData.start ? sat.when(modelData.start) : modelData.dir) + " · " + modelData.imgs.length + " pictures"
                }
                Row {
                    x: Theme.px(8); y: Theme.px(26); spacing: Theme.px(4)
                    Repeater {
                        model: modelData.imgs.slice(0, 5)
                        Image { width: Theme.px(62); height: Theme.px(62); fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize: Qt.size(Theme.px(124), Theme.px(124)); source: sat.img(modelData.f) }
                    }
                }
                MouseArea { anchors.fill: parent; onClicked: { sat.zone = "gal"; sat.sel = index; sat.pressCapture(index) } }
            }
        }
    }

    // one picture, large
    Rectangle {
        visible: sat.open !== null
        anchors.fill: parent; color: "#000000"
        readonly property var g: sat.open ? sat.gallery[sat.open[0]] : null
        readonly property var im: g && g.imgs.length ? g.imgs[Math.min(sat.open[1], g.imgs.length - 1)] : null
        Image { anchors { fill: parent; bottomMargin: Theme.px(22) } fillMode: Image.PreserveAspectFit; asynchronous: true; source: parent.im ? sat.img(parent.im.f) : "" }
        Text {
            anchors { bottom: parent.bottom; bottomMargin: Theme.px(4); horizontalCenter: parent.horizontalCenter }
            color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
            text: parent.g && parent.im ? sat.shortName(parent.g.sat) + " · " + (parent.g.start ? sat.when(parent.g.start) : "") + " · " + (sat.open[1] + 1) + " of " + parent.g.imgs.length + " · "
                                          + String(parent.im.f).split("/").pop() : ""
        }
        MouseArea { anchors.fill: parent; onClicked: sat.open = null }
    }
}
