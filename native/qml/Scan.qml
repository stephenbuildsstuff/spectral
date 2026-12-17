// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Scan all: every band in turn, with Wi-Fi, Bluetooth and Meshtastic counted beside it. A on a signal listens to
// it. Hunt (Mayhem's Signal Hunter) is a watch over the same list: a threshold, and a note of what appears above
// it from the moment it is started. Nothing is recorded and nothing leaves the kit. Receive only.
Item {
    id: scan
    property var st: ({})
    property string mode: "idle"
    property var dialogs: null
    readonly property bool running: mode === "survey"
    readonly property var d: running ? (st.data || null) : null
    readonly property double now: st.now || 0
    property int sel: 0                          // 0: the Hunt row; 1..n: the signals
    signal back()
    signal listenTo()
    signal say(string message, bool bad)

    // ---- Hunt
    readonly property var huntSteps: [10, 15, 20, 25, 30]
    property bool huntOn: false
    property int huntOver: 20
    property bool huntNewOnly: true
    property double huntSince: 0
    property var huntSeen: ({})
    property var huntLog: []
    function huntKey(f) { return "h" + Math.round(f / 100) }
    function huntDb(x) { return x.max !== undefined && x.max !== null ? x.max : x.db }
    function huntStart() {
        var seen = ({}), all = (d && d.signals) || []
        for (var i = 0; i < all.length; i++) seen[huntKey(all[i].f)] = true      // already up: not new
        huntSeen = seen; huntLog = []; huntSince = now; huntOn = true
        say("Hunting: anything at +" + huntOver + " dB or above, from now", false)
    }
    function huntStop() { huntOn = false; say("Hunt off", false) }
    function ago(s) {
        if (s === undefined || s === null || isNaN(s)) return ""
        s = Math.max(0, s)
        return s < 2 ? "now" : s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"
    }
    function mhz(f) { return (f / 1e6).toFixed(f < 1e9 ? 4 : 3) }

    // what the list shows; while hunting, also notes what is new
    property var signals: []
    function refresh() {
        var all = (d && d.signals) || []
        if (!huntOn) { signals = all; return }
        var over = all.filter(function (x) { return huntDb(x) >= huntOver })
        var fresh = 0, named = "", log = huntLog.slice(), seen = huntSeen
        for (var i = 0; i < over.length; i++) {
            var x = over[i], k = huntKey(x.f)
            if (seen[k]) continue
            seen[k] = true
            log.unshift({f: x.f, db: huntDb(x), label: x.label || x.band, t: now})
            fresh++
            named = (x.f / 1e6).toFixed(4) + " MHz +" + Math.round(huntDb(x)) + " dB" + (x.label ? " · " + x.label : "")
        }
        if (fresh) { if (log.length > 40) log.length = 40; huntLog = log; huntSeen = seen }
        if (fresh === 1) say("New: " + named, false)
        else if (fresh > 1) say(fresh + " new above +" + huntOver + " dB; newest " + named, false)
        var keep = huntNewOnly ? over.filter(function (x) { return x.first !== undefined && x.first !== null && x.first >= huntSince }) : over
        signals = keep.slice().sort(function (p, q) { return huntDb(q) - huntDb(p) })      // strongest first while hunting
    }
    onDChanged: refresh()
    onHuntOnChanged: refresh()
    onHuntNewOnlyChanged: refresh()
    onHuntOverChanged: refresh()
    onSignalsChanged: if (sel > signals.length) sel = signals.length
    onRunningChanged: if (!running) sel = 0

    function tune(f) { hub.act({a: "tune", mhz: f / 1e6}); listenTo() }
    function huntMenu() {
        var o = []
        if (!huntOn) o.push({t: "Start hunting at +" + huntOver + " dB", fn: huntStart})
        else {
            o.push({t: "Stop hunting", fn: huntStop})
            o.push({t: huntNewOnly ? "Show everything above the threshold" : "Show only what is new", fn: function () { huntNewOnly = !huntNewOnly }})
            if (huntLog.length) o.push({t: "What has turned up (" + huntLog.length + ")", fn: function () {
                dialogs.menu("What has turned up", huntLog.length + " since hunting started. A tunes the receiver to it.", huntLog.map(function (h) {
                    return {t: (h.f / 1e6).toFixed(4) + " MHz · +" + Math.round(h.db) + " dB · " + (ago(now - h.t) || "now") + (h.label ? " · " + h.label : ""),
                            fn: function () { tune(h.f) }} })) }})
        }
        huntSteps.forEach(function (v) {
            o.push({t: "+" + v + " dB" + (v === 10 ? " (everything the scan reports)" : v === 30 ? " (close by)" : ""), cls: v === huntOver ? "cur" : "",
                    fn: function () { huntOver = v; if (huntOn) huntStart() }})
        })
        dialogs.menu("Hunt", "Leave the scan running and the kit notes anything that appears at or above the threshold, strongest first. The threshold is dB over "
                     + "each band's own noise floor, so it means the same on a quiet band and a busy one. Nothing is recorded.", o)
    }

    readonly property var keys: !running ? [["A", "start"], ["B", "back"], ["Y", "stop radio"]]
        : [["▲▼", "move"], ["A", sel === 0 ? "Hunt" : "listen to it"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (!running) { if (name === "a") hub.act({a: "tool", tool: "survey"}); return }
        if (name === "up") sel = Math.max(0, sel - 1)
        else if (name === "down") sel = Math.min(signals.length, sel + 1)
        else if (name === "pgup") sel = Math.max(0, sel - 8)
        else if (name === "pgdn") sel = Math.min(signals.length, sel + 8)
        else if (name === "a") { if (sel === 0) huntMenu(); else if (signals[sel - 1]) tune(signals[sel - 1].f) }
    }

    // ---- not scanning
    Rectangle {
        visible: !scan.running
        anchors.centerIn: parent
        width: Theme.px(520); height: Theme.px(170); radius: Theme.px(5)
        color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Column {
            anchors.centerIn: parent; spacing: Theme.px(12)
            Text {
                width: Theme.px(470); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                text: !hub.online ? "Spectral's radio server is not running." : "Scan everything nearby: 15 radio bands, Wi-Fi, Bluetooth and Meshtastic, until stopped."
            }
            Rectangle {
                width: Theme.px(200); height: Theme.px(34); radius: Theme.px(5); anchors.horizontalCenter: parent.horizontalCenter
                color: Theme.panel2; border.width: Theme.px(2); border.color: Theme.amber
                Text { anchors.centerIn: parent; text: "START THE SCAN"; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.lead; bold: true; letterSpacing: 1 * Theme.u } }
                MouseArea { anchors.fill: parent; onClicked: hub.act({a: "tool", tool: "survey"}) }
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: scan.mode !== "idle" ? "Starting it stops what the radio is doing now." : "Strong, nearby transmitters stand out. A on a signal listens to it."
            }
        }
    }

    // ---- scanning: the signals
    Rectangle {
        id: left
        visible: scan.running
        x: Theme.px(8); y: Theme.px(8); width: parent.width - side.width - Theme.px(24); height: parent.height - Theme.px(16)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Text {
            id: sum
            x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); elide: Text.ElideRight
            color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.body; bold: true; letterSpacing: 1.5 * Theme.u }
            text: {
                var d = scan.d
                if (!d) return "STARTING THE SCAN…"
                var all = d.signals || []
                return ((d.sdr === false ? "SDR off · " : "Pass " + ((d.pass || 0) + 1) + " · ")
                    + (scan.huntOn ? scan.signals.length + " of " + all.length + " · hunting +" + scan.huntOver + " dB" : all.length + " found") + " · " + (d.current || "")).toUpperCase()
            }
        }
        SetRow {
            id: huntRow
            x: Theme.px(10); y: Theme.px(32); width: parent.width - Theme.px(20)
            label: "Hunt"; plain: true
            value: !scan.huntOn ? "off" : "+" + scan.huntOver + " dB · " + scan.huntLog.length + " new" + (scan.huntNewOnly ? " · new only" : " · all above it")
            current: scan.sel === 0; on: scan.huntOn
            onPicked: { scan.sel = 0; scan.huntMenu() }
        }
        Text {
            visible: scan.signals.length === 0
            x: Theme.px(18); y: Theme.px(76); width: parent.width - Theme.px(36); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: scan.huntOn ? (scan.huntNewOnly ? "Nothing new at +" + scan.huntOver + " dB or above since you started hunting."
                                                  : "Nothing at +" + scan.huntOver + " dB or above yet. Lower the threshold, or wait — a full pass takes about half a minute.")
                              : "Nothing above the noise yet. A full pass takes about half a minute."
        }
        ListView {
            id: list
            x: Theme.px(10); y: Theme.px(70); width: parent.width - Theme.px(20); height: parent.height - y - Theme.px(8)
            clip: true; interactive: false
            model: scan.signals
            readonly property int wanted: Math.max(0, scan.sel - 1)
            onWantedChanged: positionViewAtIndex(wanted, ListView.Contain)
            delegate: Rectangle {
                readonly property bool current: scan.sel === index + 1
                width: list.width; height: Theme.px(27)
                color: current ? Theme.selBg : "transparent"
                opacity: scan.now - modelData.last < 40 ? 1 : 0.55
                Rectangle { width: Theme.px(3); height: parent.height; color: current ? Theme.amber : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line }
                Text {
                    id: fq
                    x: Theme.px(10); width: Theme.px(92); anchors.verticalCenter: parent.verticalCenter
                    text: scan.mhz(modelData.f); color: Theme.green; font { family: Theme.mono; pixelSize: Theme.lead }
                }
                Text {
                    id: lvl
                    anchors { right: parent.right; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: "+" + Math.round(modelData.db) + " dB · " + scan.ago(scan.now - modelData.last)
                    color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.body }
                }
                Text {
                    anchors { left: fq.right; leftMargin: Theme.px(8); right: lvl.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: modelData.label || modelData.band || ""; elide: Text.ElideRight
                    color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                }
                MouseArea { anchors.fill: parent; onClicked: { scan.sel = index + 1; scan.tune(modelData.f) } }
            }
        }
    }

    // ---- and what else is around
    Rectangle {
        id: side
        visible: scan.running
        anchors { right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        width: Theme.px(250)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        readonly property var blocks: {
            var d = scan.d, out = []
            if (!d) return out
            var w = d.wifi, b = d.bt, l = d.lora
            out.push(["Wi-Fi", !w ? "first look…" : w.error ? String(w.error) : w.total + " networks · 2.4 GHz " + w.bands["2.4 GHz"] + " · 5 GHz " + w.bands["5 GHz"],
                      w && !w.error ? "others counted, not named" : "", !!(w && w.error)])
            out.push(["Bluetooth", !b ? "first look…" : b.error ? String(b.error) : b.total + " devices · close " + b.close + " · near " + b.near + " · far " + b.far, "", !!(b && b.error)])
            out.push(["Meshtastic", !l ? "first look…" : l.error ? String(l.error) : l.on ? l.nodes + " other nodes" : "LoRa off", "", !!(l && l.error)])
            out.push(["Counted", "FM " + (d.fm || 0) + " · TV " + (d.tv || 0) + " · cellular " + (d.cell || 0), "", false])
            if (scan.huntOn) {
                var log = scan.huntLog
                out.push(["Hunt", !log.length ? "nothing yet" : log.slice(0, 6).map(function (h) {
                              return (h.f / 1e6).toFixed(4) + "  +" + Math.round(h.db) + " dB · " + (scan.ago(scan.now - h.t) || "now") }).join("\n"),
                          !log.length ? "watching for +" + scan.huntOver + " dB or above, started " + (scan.ago(scan.now - scan.huntSince) || "now") + " ago"
                                      : log.length > 6 ? (log.length - 6) + " more" : "", false])
            }
            return out
        }
        Column {
            x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); spacing: Theme.px(10)
            Repeater {
                model: side.blocks
                Column {
                    width: parent.width; spacing: Theme.px(2)
                    Text { text: modelData[0].toUpperCase(); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.6 * Theme.u } }
                    Text { width: parent.width; wrapMode: Text.WordWrap; text: modelData[1]; color: modelData[3] ? Theme.red : Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                    Text { width: parent.width; wrapMode: Text.WordWrap; visible: text !== ""; text: modelData[2]; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                }
            }
        }
    }
}
