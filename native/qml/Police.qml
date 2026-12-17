// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Police: what is licensed near the kit (P25 trunked sites, analog channels, DMR), and the two listening faces:
// P25 through OP25 (the call, hold and skip, recent calls, talkgroups) and one DMR channel (its two timeslots).
// As on the web page: encrypted calls are skipped and labelled, never decoded; no key is ever set. Receive only.
Item {
    id: police
    property var st: ({})
    property string mode: "idle"
    property var dialogs: null
    readonly property string face: mode === "p25" ? "run" : mode === "dv" ? "dv" : "start"
    readonly property var ps: st.ps || null
    readonly property var d: st.data || ({})
    readonly property double now: st.now || 0
    property string zone: "btns"                 // "btns" or "list" (the start face's list)
    property int sel: 0
    signal back()
    signal listenTo()
    signal say(string message, bool bad)

    readonly property var cat: ({police: "police", fire: "fire", ems: "EMS", emergency: "emergency mgmt", "city/county": "city / county", school: "school", national: "national", other: "other"})
    function ago(s) {
        if (s === undefined || s === null || isNaN(s)) return ""
        s = Math.max(0, s)
        return s < 2 ? "now" : s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"
    }

    // ---------------------------------------------------------------- the start face: buttons, then what is near
    readonly property var startButtons: {
        var P = ps
        if (!P || !P.installed || !P.opts) return ["GPS", "Analog: 25 mi", "P25: 50 mi", "Police, fire, EMS", "On the air?", "Scan analog"]
        return ["GPS: " + (P.gps_on ? (P.fix >= 2 ? "fix" : "on, no fix") : "off"), "Analog: " + P.opts.analog_mi + " mi", "P25: " + P.opts.p25_mi + " mi",
                P.opts.scope === "all" ? "All public safety" : "Police, fire, EMS", (P.check || {}).state === "running" ? "Checking…" : "On the air?", "Scan analog"]
    }
    readonly property var buttons: face === "start" ? startButtons
        : face === "run" ? [d.cur && d.cur.hold ? "Release the hold" : "Hold this talkgroup", "Skip this call", "OP25's own page", "Stop P25"]
        : ["Either slot", "Slot 1 only", "Slot 2 only", "Stop DMR"]
    readonly property var rows: {                // [key, kind, a, b, c, lit, i]; kind "h" is a heading
        var P = ps, r = []
        if (face !== "start" || !P || !P.installed || P.err || !P.opts) return r
        var ck = P.check || {}
        r.push(["h:p", "h", "", "P25 TRUNKED SITES · A follows them with OP25" + (ck.state === "done" ? " · " + ck.msg : ck.state === "failed" ? " · check failed: " + ck.msg : ""), "", false, -1])
        ;(P.p25 || []).forEach(function (c) {
            r.push(["p:" + c.key, "p", c.mi.toFixed(1) + " mi", c.name + " · " + c.city + (c.towers > 1 ? " · " + c.towers + " towers" : "") + " · " + c.n + " ch" + (c.kind !== "P25" ? " · " + c.kind : ""),
                    c.heard === undefined || c.heard === null ? "" : c.heard >= 8 ? "on air +" + Math.round(c.heard) + " dB" : "not heard", c.heard >= 8, -1])
        })
        if (!(P.p25 || []).length) r.push(["h:p0", "h", "", "none within " + P.opts.p25_mi + " mi", "", false, -1])
        r.push(["h:a", "h", "", "ANALOG CHANNELS · A plays it in Listen" + (P.hidden && P.opts.scope !== "all" ? " · " + P.hidden + " more (schools, utilities) with \"All public safety\"" : ""), "", false, -1])
        ;(P.analog || []).forEach(function (c, i) {
            r.push(["a:" + c.mhz, "a", c.mhz.toFixed(4), (c.nat ? c.nat + " · " : "") + c.name + (c.city && c.name.indexOf(c.city) < 0 ? " · " + c.city : "") + " · " + (cat[c.cat] || c.cat)
                    + (c.others ? " · +" + c.others : ""), c.mi.toFixed(1) + " mi", false, i])
        })
        if (!(P.analog || []).length) r.push(["h:a0", "h", "", "none within " + P.opts.analog_mi + " mi", "", false, -1])
        var D = P.digital || []
        r.push(["h:d", "h", "", "DIGITAL VOICE (DMR) · A listens with OP25: clear calls only" + (P.hidden_digital && P.opts.scope !== "all" ? " · " + P.hidden_digital + " more with \"All public safety\"" : ""), "", false, -1])
        D.forEach(function (c, i) {
            var dmr = c.modes.indexOf("dmr") >= 0
            r.push(["d:" + c.mhz, "d", c.mhz.toFixed(4), c.name + (c.city && c.name.indexOf(c.city) < 0 ? " · " + c.city : "") + " · " + (cat[c.cat] || c.cat) + " · "
                    + c.modes.map(function (m) { return m.toUpperCase() }).join(" / ") + (dmr ? "" : ": no decoder on this kit") + (c.analog ? " · or analog" : "")
                    + (c.trunked ? " · one channel of a trunked system" : "") + (c.others ? " · +" + c.others : ""), c.mi.toFixed(1) + " mi", false, i])
        })
        if (!D.length) r.push(["h:d0", "h", "", "none within " + P.opts.analog_mi + " mi", "", false, -1])
        return r
    }
    readonly property var picks: { var p = []; for (var i = 0; i < rows.length; i++) if (rows[i][1] !== "h") p.push(i); return p }   // the rows the D-pad stops on
    property string pickedKey: ""                // the list keeps its place by the row's key while the list is refreshed
    onRowsChanged: if (zone === "list") {
        var at = -1
        for (var i = 0; i < picks.length; i++) if (rows[picks[i]][0] === pickedKey) at = i
        if (at >= 0) sel = at; else if (!picks.length) { zone = "btns"; sel = 0 } else sel = Math.min(sel, picks.length - 1)
    }
    onFaceChanged: { zone = "btns"; sel = 0 }

    function pressButton(i) {
        if (face === "run") {
            if (i === 0) hub.act({a: "p25", cmd: d.cur && d.cur.hold ? "release" : "hold"})
            else if (i === 1) hub.act({a: "p25", cmd: "skip"})
            else if (i === 2) hub.act({a: "op25_page"})
            else hub.act({a: "quiet"})
            return
        }
        if (face === "dv") { if (i === 3) hub.act({a: "quiet"}); else hub.act({a: "dv_slot", want: i}); return }
        var o = ps && ps.opts ? ps.opts : null, next = function (l, v) { return l[(l.indexOf(v) + 1) % l.length] }
        if (i === 0) { if (st.kit && st.kit.rails && st.kit.rails.GPS) say("The GPS is on. A first fix needs a view of the sky and can take a few minutes.", false); else hub.act({a: "rail", name: "GPS", on: true}) }
        else if (i === 1) hub.act({a: "ps_opts", analog_mi: next([10, 25, 50], o ? o.analog_mi : 25)})
        else if (i === 2) hub.act({a: "ps_opts", p25_mi: next([25, 50, 100], o ? o.p25_mi : 50)})
        else if (i === 3) hub.act({a: "ps_opts", scope: o && o.scope === "all" ? "core" : "all"})
        else if (i === 4) dialogs.confirm("Check what's on the air?", "The radio stops for about 20 seconds while the SDR listens to every P25 frequency in the list. Sites whose control channel is heard are marked.",
                                          function () { hub.act({a: "ps_check"}) })
        else { hub.act({a: "ps_scan"}); listenTo() }
    }
    function pressRow(r) {
        if (r[1] === "p") hub.act({a: "ps_p25", key: r[0].slice(2)})
        else if (r[1] === "a") { hub.act({a: "ps_play", i: r[6]}); listenTo() }
        else if (r[1] === "d") hub.act({a: "ps_dv", i: r[6]})
    }
    readonly property var keys: face === "start" ? (zone === "btns" ? [["◀▶", "button"], ["A", "press"], ["▼", "the list"], ["B", "back"], ["Y", "stop radio"]]
                                                                    : [["▲▼", "move"], ["A", "listen"], ["B", "back"], ["Y", "stop radio"]])
                                                 : [["◀▶", "button"], ["A", "press"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (zone === "btns") {
            if (name === "left") sel = Math.max(0, sel - 1)
            else if (name === "right") sel = Math.min(buttons.length - 1, sel + 1)
            else if (name === "a") pressButton(sel)
            else if (name === "down" && face === "start" && picks.length) { zone = "list"; sel = 0; pickedKey = rows[picks[0]][0] }
        } else {
            if (name === "up") { if (sel > 0) sel--; else { zone = "btns"; sel = 0; return } }
            else if (name === "down") sel = Math.min(picks.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(picks.length - 1, sel + 8)
            else if (name === "a") { pressRow(rows[picks[sel]]); return }
            pickedKey = rows[picks[sel]][0]
        }
    }

    // ================================================================ the frame, the buttons
    Rectangle {
        id: left
        x: Theme.px(8); y: Theme.px(8); height: parent.height - Theme.px(16)
        width: police.face === "start" ? parent.width - Theme.px(16) : parent.width - Theme.px(24) - side.width
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}

        // ---- start: where, the buttons, the list
        Row {
            id: where
            visible: police.face === "start"
            x: Theme.px(10); y: Theme.px(8); spacing: Theme.px(8)
            Text { text: "POLICE · FIRE · EMS NEAR"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.small; bold: true; letterSpacing: 1.6 * Theme.u } anchors.baseline: place.baseline }
            Text {
                id: place
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                text: !police.ps ? "…" : !police.ps.installed ? "the channel list is not installed" : police.ps.nopos ? "the kit (waiting for a GPS fix)" : police.ps.place || "here"
            }
            Text {
                anchors.baseline: place.baseline
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: {
                    var P = police.ps
                    if (!P || !P.installed) return ""
                    if (P.err) return String(P.err)
                    var since = P.age > 5400 ? Math.round(P.age / 3600) + " h ago" : Math.round(P.age / 60) + " min ago"
                    return P.src === "gps" ? "· GPS fix" + (P.sats ? ", " + P.sats + " satellites" : "")
                        : P.src === "last" ? "· last GPS fix, " + since + (P.gps_on ? " (GPS on, no fix yet)" : " (GPS off)")
                        : "· no GPS fix yet" + (P.gps_on ? " (GPS on, waiting for a fix)" : " (GPS off: switch it on)")
                }
            }
        }

        // ---- P25: the call
        Rectangle {
            id: call
            visible: police.face === "run"
            x: Theme.px(10); y: Theme.px(10); width: parent.width - Theme.px(20); height: Theme.px(96); radius: Theme.px(5)
            readonly property var c: police.d.cur || ({})
            color: !c.tgid ? Theme.panel3 : c.enc ? "#2a1014" : "#0c2424"
            border.width: Theme.hair; border.color: !c.tgid ? Theme.line : c.enc ? Theme.red : Theme.green2
            Text {
                x: Theme.px(14); y: Theme.px(14); width: parent.width - Theme.px(28); elide: Text.ElideRight
                text: call.c.tgid ? (call.c.tag || "Talkgroup " + call.c.tgid) : (police.d.err ? String(police.d.err) : "Waiting for a call…")
                color: !call.c.tgid ? Theme.muted : call.c.enc ? Theme.red : Theme.green; font { family: Theme.sans; pixelSize: Theme.display; bold: true }
            }
            Text {
                x: Theme.px(14); y: Theme.px(58); width: parent.width - Theme.px(28); elide: Text.ElideRight
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.lead }
                text: call.c.tgid ? "TG " + call.c.tgid + (call.c.enc ? " · ENCRYPTED: skipped" : "") + (call.c.emergency ? " · EMERGENCY" : "") + (call.c.hold ? " · HOLD on " + call.c.hold : "")
                                  : (call.c.hold ? "HOLD on " + call.c.hold : "")
            }
        }

        // ---- DMR: the two timeslots
        Column {
            id: slots
            visible: police.face === "dv"
            x: Theme.px(10); y: Theme.px(10); width: parent.width - Theme.px(20); spacing: Theme.px(8)
            Repeater {
                model: [1, 2]
                Rectangle {
                    readonly property var x_: { var s = police.d.slots || []; for (var i = 0; i < s.length; i++) if (s[i].slot === modelData) return s[i]; return {state: "idle"} }
                    readonly property bool playing: !!police.d.ok && police.d.voiced === modelData && x_.state === "clear"
                    width: slots.width; height: Theme.px(84); radius: Theme.px(5)
                    color: playing ? "#0c2424" : x_.state === "idle" || x_.state === "clear" ? Theme.panel3 : "#2a1014"
                    border.width: Theme.hair; border.color: playing ? Theme.green2 : x_.state === "idle" || x_.state === "clear" ? Theme.line : Theme.red
                    Text {
                        x: Theme.px(12); y: Theme.px(8); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.4 * Theme.u }
                        text: "SLOT " + modelData + (playing ? " · ▶ PLAYING" : x_.state === "clear" ? " · CLEAR, NOT PLAYED" : x_.state === "encrypted" ? " · ENCRYPTED: SKIPPED"
                            : x_.state === "not-standard" ? " · NOT STANDARD: CLOSED" : x_.state === "waiting" ? " · WAITING" : "")
                    }
                    Text {
                        x: Theme.px(12); y: Theme.px(26); width: parent.width - Theme.px(24); elide: Text.ElideRight
                        color: playing ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.big; bold: true }
                        text: x_.state === "idle" ? (police.d.ok ? (police.d.sync ? "Nothing on this slot" : "No signal") : "…")
                            : (x_.kind === "unit" ? "Unit-to-unit call" : x_.tg !== undefined && x_.tg !== null ? "Group " + x_.tg : "A call")
                    }
                    Text {
                        x: Theme.px(12); y: Theme.px(58); width: parent.width - Theme.px(24); elide: Text.ElideRight
                        color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                        text: x_.state === "clear" ? (x_.emergency ? "EMERGENCY · " : "") + x_.secs + " s" + (playing ? "" : police.d.want && police.d.want !== modelData ? " · you chose slot " + police.d.want + " only"
                                                                                                                  : " · the other slot is being heard: one at a time")
                            : x_.state !== "idle" ? (x_.emergency ? "EMERGENCY · " : "") + (x_.why || "") : ""
                    }
                }
            }
        }

        // ---- the buttons of whichever face
        Flow {
            id: btns
            x: Theme.px(10); width: parent.width - Theme.px(20); spacing: Theme.px(5)
            y: police.face === "start" ? Theme.px(34) : police.face === "run" ? call.y + call.height + Theme.px(10) : slots.y + slots.height + Theme.px(10)
            Repeater {
                model: police.buttons
                Rectangle {
                    readonly property bool current: police.zone === "btns" && police.sel === index
                    readonly property bool stop: police.face !== "start" && index === police.buttons.length - 1
                    readonly property bool lit: police.face === "dv" && index < 3 && (police.d.want || 0) === index
                    readonly property bool go: (police.face === "start" && index >= 4) || (police.face === "run" && index === 0)
                    width: label.implicitWidth + Theme.px(22); height: Theme.px(28); radius: Theme.px(5)
                    color: lit ? "#0c2424" : Theme.panel2
                    border.width: current ? Theme.px(2) : Theme.hair
                    border.color: current ? Theme.amber : stop ? Theme.red : lit || go ? Theme.green2 : Theme.line
                    Text { id: label; anchors.centerIn: parent; text: modelData; color: parent.stop ? Theme.red : parent.lit || parent.go ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                    MouseArea { anchors.fill: parent; onClicked: { police.zone = "btns"; police.sel = index; police.pressButton(index) } }
                }
            }
        }
        Text {
            visible: police.face !== "start"
            x: Theme.px(10); y: btns.y + btns.height + Theme.px(10); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: {
                var d = police.d, det = (police.st.mode && police.st.mode.detail) || ""
                if (police.face === "run") { var c = d.cur || {}; return det + (c.system ? " · " + c.system : "") + (c.freq ? " · " + (c.freq / 1e6).toFixed(5) + " MHz" : "") }
                return det + (d.cc !== undefined && d.cc !== null ? " · colour code " + d.cc : "") + (d.ok ? (d.sync ? " · signal" : " · no signal") : "")
                    + (d.p25 ? " · P25 is on this frequency too: OP25 plays its clear calls and skips its encrypted ones; they are not listed here" : "") + (d.err ? " · " + d.err : "")
                    + (d.errors ? " · the gate closed both slots after an error " + d.errors + " time" + (d.errors > 1 ? "s" : "") : "")
                    + "\n\nA call is played only while its own link control says it is clear. One that says it is encrypted is skipped and labelled, never decoded; no key is ever set. Radio unit IDs are not read."
            }
        }

        // ---- start: the list
        ListView {
            id: list
            visible: police.face === "start"
            x: Theme.px(10); y: btns.y + btns.height + Theme.px(8); width: parent.width - Theme.px(20); height: note.y - y - Theme.px(6)
            clip: true; interactive: false
            model: police.rows
            readonly property int wanted: police.zone === "list" && police.picks.length ? police.picks[Math.min(police.sel, police.picks.length - 1)] : 0
            onWantedChanged: positionViewAtIndex(Math.max(0, wanted - (police.zone === "list" && police.sel === 0 ? 1 : 0)), ListView.Contain)
            delegate: Item {
                readonly property bool head: modelData[1] === "h"
                readonly property bool current: police.zone === "list" && list.wanted === index && !head
                width: list.width; height: head ? Theme.px(24) : Theme.px(26)
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line; visible: !parent.head }
                Text {
                    visible: parent.head
                    x: Theme.px(4); width: parent.width - Theme.px(8); anchors { bottom: parent.bottom; bottomMargin: Theme.px(3) } elide: Text.ElideRight
                    text: modelData[3]; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u }
                }
                Text { id: ca; visible: !parent.head; x: Theme.px(10); width: Theme.px(86); anchors.verticalCenter: parent.verticalCenter; text: modelData[2]; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.body } }
                Text {
                    id: cc
                    visible: !parent.head
                    anchors { right: parent.right; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: modelData[4]; color: modelData[5] ? Theme.green : Theme.muted; font { family: Theme.mono; pixelSize: Theme.small }
                }
                Text {
                    visible: !parent.head
                    anchors { left: ca.right; leftMargin: Theme.px(6); right: cc.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: modelData[3]; elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                }
                MouseArea {
                    anchors.fill: parent; enabled: !parent.head
                    onClicked: { var at = police.picks.indexOf(index); if (at >= 0) { police.zone = "list"; police.sel = at; police.pickedKey = modelData[0]; police.pressRow(modelData) } }
                }
            }
        }
        Text {
            id: note
            visible: police.face === "start"
            x: Theme.px(10); width: parent.width - Theme.px(20); y: parent.height - height - Theme.px(8); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: "From the FCC's licence list. A licence does not say which channel is dispatch, or if it is used or encrypted; encrypted calls are skipped and labelled, never decoded."
        }
    }

    // ================================================================ the side: recent calls, talkgroups heard
    Rectangle {
        id: side
        visible: police.face !== "start"
        anchors { right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        width: Theme.px(300)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        readonly property var calls: (police.d.calls || []).slice(0, 18)
        readonly property var groups: (police.d.groups || []).slice(0, 24)
        Text { id: h1; x: Theme.px(10); y: Theme.px(8); text: "RECENT CALLS"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.6 * Theme.u } }
        Text { visible: !side.calls.length; x: Theme.px(10); y: Theme.px(28); text: "No calls yet."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
        ListView {
            id: callList
            x: Theme.px(8); y: Theme.px(26); width: parent.width - Theme.px(16); height: Math.round((parent.height - Theme.px(60)) * 0.6)
            clip: true; interactive: false; model: side.calls
            delegate: Item {
                width: callList.width; height: Theme.px(22)
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: "#0f2530" }
                Text { id: t0; x: Theme.px(2); width: Theme.px(52); anchors.verticalCenter: parent.verticalCenter; text: police.ago(police.now - modelData.t0); color: Theme.green; font { family: Theme.mono; pixelSize: Theme.small } }
                Text {
                    id: t2
                    anchors { right: parent.right; rightMargin: Theme.px(2); verticalCenter: parent.verticalCenter }
                    color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small }
                    text: police.face === "run" ? (modelData.enc ? "enc" : modelData.dur + " s")
                        : "slot " + modelData.slot + " · " + (modelData.what === "enc" ? "enc" : modelData.what === "other" ? "closed" : modelData.dur + " s")
                }
                Text {
                    anchors { left: t0.right; right: t2.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                    text: police.face === "run" ? (modelData.tag || "TG " + modelData.tgid) : (modelData.kind === "unit" ? "unit call" : "TG " + modelData.tg) + (modelData.emergency ? " · EMERG" : "")
                }
            }
        }
        Text { id: h2; x: Theme.px(10); y: callList.y + callList.height + Theme.px(8); text: "TALKGROUPS HEARD"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.6 * Theme.u } }
        Text { visible: !side.groups.length; x: Theme.px(10); y: h2.y + Theme.px(20); text: "None heard yet."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
        ListView {
            id: groupList
            x: Theme.px(8); y: h2.y + Theme.px(18); width: parent.width - Theme.px(16); height: parent.height - y - Theme.px(8)
            clip: true; interactive: false; model: side.groups
            delegate: Item {
                readonly property string what: modelData.enc && modelData.clear ? "mixed" : modelData.enc ? "enc" : modelData.clear ? "clear" : "other"
                width: groupList.width; height: Theme.px(22)
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: "#0f2530" }
                Text { id: g0; x: Theme.px(2); width: Theme.px(52); anchors.verticalCenter: parent.verticalCenter; text: parent.what; color: parent.what === "clear" ? Theme.green : parent.what === "other" ? Theme.muted : Theme.red; font { family: Theme.mono; pixelSize: Theme.small } }
                Text {
                    id: g2
                    anchors { right: parent.right; rightMargin: Theme.px(2); verticalCenter: parent.verticalCenter }
                    color: modelData.enc && !modelData.clear ? Theme.red : Theme.muted; font { family: Theme.mono; pixelSize: Theme.small }
                    text: modelData.enc && modelData.clear ? modelData.clear + " clear, " + modelData.enc + " enc" : (modelData.enc || modelData.clear || modelData.other || 0) + "×"
                }
                Text {
                    anchors { left: g0.right; right: g2.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                    text: police.face === "run" ? (modelData.tag || "TG " + modelData.tgid) : (modelData.tg === undefined || modelData.tg === null ? "unit calls" : "TG " + modelData.tg)
                }
            }
        }
    }
}
