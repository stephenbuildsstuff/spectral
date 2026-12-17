// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// The survey log (Wi-Fi → Survey log): walk or drive a site and every network and Bluetooth device you pass is
// written down with the place it was heard, and drawn on the map as you go. It adds no radio - the hearing is the
// Radar's own passive listener - and it transmits nothing and uploads nothing. The one thing it needs that no other
// screen does is a GPS fix: with none it listens and counts and writes NOTHING down, because a row with no position
// is the whole point of the file. It keeps running while other screens are used, so it is stopped from here.
Item {
    id: wd
    property var st: ({})
    property var dialogs: null
    readonly property var d: st.wardrive || ({})
    readonly property var brief: st.wd || ({})
    readonly property bool on: !!d.on
    readonly property var fix: d.fix || null
    property int sel: 0
    property string picked: ""
    property bool fitted: false
    signal back()
    signal say(string message, bool bad)
    signal openLogs()                            // Files, on the Survey logs folder

    readonly property var colour: ({open: "#ff6464", wep: "#ffb21e", wpa: "#3fd88a", wpa3: "#3fd8ff", ble: "#8b9dff"})
    readonly property var legend: [["open", "open"], ["wep", "WEP"], ["wpa", "WPA/WPA2"], ["wpa3", "WPA3"], ["ble", "Bluetooth"]]
    function has(v) { return v !== undefined && v !== null }
    function dur(s) {
        s = Math.max(0, Math.round(s || 0))
        var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
        return h ? h + " h " + m + " min" : m ? m + " min " + (s % 60) + " s" : s + " s"
    }
    function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s") }
    function devName(x) { return x.n || (x.k === "wifi" ? "(hidden) " + x.id : x.id) }
    function devColour(x) { return colour[x.sec] || colour.ble }

    // ---------------------------------------------------------------- what is walked: the two buttons, then the devices
    readonly property var devs: on ? (d.devs || []) : []
    readonly property var rows: {
        var out = [{btn: "stop", name: "Stop the survey"}, {btn: "logs", name: "The logs"}]
        for (var i = 0; i < devs.length; i++) {
            var x = devs[i]
            out.push({btn: "", key: String(x.id) + String(x.p), x: x})
        }
        return out
    }
    readonly property var marks: {
        var m = []
        for (var i = 0; i < devs.length; i++) {
            var x = devs[i]
            if (!has(x.lat) || !has(x.lon)) continue
            var k = String(x.id) + String(x.p)
            m.push({key: k, lat: x.lat, lon: x.lon, shape: "dot", rot: 0, color: devColour(x), label: k === picked ? devName(x) : "", sel: k === picked})
        }
        return m
    }
    readonly property var way: on && d.track ? d.track : []
    readonly property var here: fix && has(fix.lat) ? ({lat: fix.lat, lon: fix.lon}) : ({})

    onRowsChanged: {
        var at = -1
        for (var i = 2; i < rows.length; i++) if (rows[i].key === picked) at = i
        if (at >= 0) sel = at
        else { sel = Math.min(sel, Math.max(0, rows.length - 1)); picked = sel >= 2 ? rows[sel].key : "" }
    }
    onMarksChanged: if (!fitted && marks.length && visible) fitTimer.restart()
    onOnChanged: { fitted = false; sel = 0; picked = ""; startRow = 0 }
    onVisibleChanged: if (visible) { place(); if (!fitted && marks.length) fitTimer.restart() }
    onStChanged: if (visible && !map.placed) place()
    Timer { id: fitTimer; interval: 50; onTriggered: if (map.fit(17)) wd.fitted = true }
    function place() {                           // before anything is placed: where the kit is, close in - this is a site, not a county
        if (map.placed) return
        var g = fix || (st.kit && st.kit.gps)
        if (g && has(g.lat) && (g.mode === undefined || g.mode >= 2)) map.setView(g.lat, g.lon, 16)
        else if (st.pos && has(st.pos.lat)) map.setView(st.pos.lat, st.pos.lon, 14)
    }
    function centre() {
        var r = rows[sel]
        if (!r || r.btn) return
        if (has(r.x.lat)) map.panTo(r.x.lat, r.x.lon)
        else say("That one has no position yet.", false)
    }

    // ---------------------------------------------------------------- before it is started
    property int startRow: 0                     // 0 = start, 1 = the logs
    readonly property string why: !brief.ok ? "The survey is not installed on this kit."
        : fix ? "The GPS has a " + (fix.mode >= 3 ? "3D" : "2D") + " fix"
                + (has(fix.sats) ? " on " + fix.sats + " satellites" : "")
                + (has(fix.acc) ? ", to about " + Math.round(fix.acc) + " m" : "") + ": ready."
        : "No GPS fix yet. The survey will still listen and count, but nothing is written down until there is one — a row with no position is the whole point of the file."
    readonly property string lastWords: d.last && d.last.words ? "Last survey: " + d.last.words + "." : ""

    function start() {
        if (!brief.ok) { say("The survey is not installed on this kit.", true); return }
        dialogs.confirm("Start the survey?",
            "Every network and Bluetooth device heard from here on is written down with the place it was heard, to a file on this kit (Files → Survey logs). "
            + "Nothing is transmitted and nothing is uploaded. It keeps running while you use other screens, so stop it when the job is over."
            + (fix ? "" : " There is NO GPS FIX yet: it will listen and count, but write nothing down until there is one."),
            function () { hub.act({a: "wardrive", cmd: "on"}) })
    }

    readonly property var keys: !on ? [["▲▼", "move"], ["A", "press"], ["B", "back"], ["Y", "stop radio"]]
        : [["▲▼", "move"], ["A", "press"], ["◀▶", "zoom"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (!on) {
            if (name === "up") startRow = 0
            else if (name === "down") startRow = 1
            else if (name === "a") { if (startRow === 0) start(); else openLogs() }
            return
        }
        if (name === "left") map.zoomBy(-0.5)
        else if (name === "right") map.zoomBy(0.5)
        else if (name === "a") {
            var r = rows[sel]
            if (!r) return
            if (r.btn === "stop") hub.act({a: "wardrive", cmd: "off"})
            else if (r.btn === "logs") openLogs()
            else centre()
        } else {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(rows.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(rows.length - 1, sel + 8)
            else return
            picked = sel >= 2 && rows[sel] ? rows[sel].key : ""
        }
    }

    // ---------------------------------------------------------------- not running
    Rectangle {
        visible: !wd.on
        anchors.centerIn: parent
        width: Theme.px(620); height: Theme.px(250); radius: Theme.px(5)
        color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Column {
            anchors.centerIn: parent; spacing: Theme.px(10)
            Text {
                width: Theme.px(570); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                text: "Survey log: every network and Bluetooth device you walk past, written down with the place it was heard."
            }
            Text {
                width: Theme.px(570); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: wd.brief.ok && !wd.fix ? Theme.red : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: wd.why + (wd.lastWords ? "\n" + wd.lastWords : "")
            }
            Text {
                width: Theme.px(570); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: "Nothing is transmitted: the hearing is the Radar's own passive listener, which reads the list the kernel holds and listens on each channel without sending a probe. "
                    + "The log is a file on this kit, in the format the wardriving tools read — nothing is uploaded anywhere. It keeps running while you use other screens."
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: Theme.px(10)
                Rectangle {
                    width: Theme.px(210); height: Theme.px(34); radius: Theme.px(5)
                    color: Theme.panel2; border.width: Theme.px(2); border.color: wd.startRow === 0 ? Theme.amber : Theme.line
                    Text { anchors.centerIn: parent; text: "START THE SURVEY"; color: wd.brief.ok ? Theme.green : Theme.muted; font { family: Theme.mono; pixelSize: Theme.body; bold: true; letterSpacing: 1 * Theme.u } }
                    MouseArea { anchors.fill: parent; onClicked: { wd.startRow = 0; wd.start() } }
                }
                Rectangle {
                    width: Theme.px(170); height: Theme.px(34); radius: Theme.px(5)
                    color: Theme.panel2; border.width: Theme.px(2); border.color: wd.startRow === 1 ? Theme.amber : Theme.line
                    Text { anchors.centerIn: parent; text: "THE LOGS (FILES)"; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.body; letterSpacing: 1 * Theme.u } }
                    MouseArea { anchors.fill: parent; onClicked: { wd.startRow = 1; wd.openLogs() } }
                }
            }
        }
    }

    // ---------------------------------------------------------------- running: the map, and what was heard beside it
    Rectangle {
        visible: wd.on
        x: Theme.px(8); y: Theme.px(8); width: parent.width - side.width - Theme.px(24); height: parent.height - Theme.px(16)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        MapView {
            id: map
            anchors { fill: parent; margins: Theme.hair }
            server: hub.address
            unit: Theme.u
            marks: wd.marks
            track: wd.way
            here: wd.here
            onPicked: function (key) { for (var i = 2; i < wd.rows.length; i++) if (wd.rows[i].key === key) { wd.sel = i; wd.picked = key } }
        }
        Corners {}
    }
    Rectangle {
        id: side
        visible: wd.on
        anchors { right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        width: Theme.px(330)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Text {
            id: l1
            x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap
            color: Theme.green; font { family: Theme.mono; pixelSize: Theme.small; bold: true; letterSpacing: 1.2 * Theme.u }
            text: "▶ SURVEY · " + wd.dur(wd.d.secs) + " · " + wd.plural((wd.d.counts || {}).wifi || 0, "network") + " · " + wd.plural((wd.d.counts || {}).ble || 0, "Bluetooth device")
        }
        Text {
            id: l2
            x: Theme.px(10); y: l1.y + l1.height + Theme.px(4); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap
            color: !wd.fix || wd.d.err || wd.d.full ? Theme.red : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: {
                var c = wd.d.counts || {}
                if (!wd.fix) return "NO GPS FIX: " + (wd.d.nofix || 0) + " sightings heard and nothing written down. Take it outside, or wait for the GPS."
                var p = [c.placed + " placed", (wd.d.rows || 0) + " rows in " + (wd.d.file || "the log")]
                if (c.open) p.push(c.open + " open")
                if (c.wep) p.push(c.wep + " WEP")
                if (wd.d.full) p.push("FULL: no more devices are being added")
                if (wd.d.err) p.push("ERROR: " + wd.d.err)
                if (wd.d.listening === false) p.push("the listener is not running")
                return p.join(" · ")
            }
        }
        Row {
            id: btns
            x: Theme.px(8); y: l2.y + l2.height + Theme.px(8); spacing: Theme.px(8)
            Repeater {
                model: 2
                Rectangle {
                    width: index === 0 ? Theme.px(170) : Theme.px(126); height: Theme.px(28); radius: Theme.px(4)
                    color: wd.sel === index ? Theme.selBg : Theme.panel2
                    border.width: wd.sel === index ? Theme.px(2) : Theme.hair; border.color: wd.sel === index ? Theme.amber : Theme.line
                    Text {
                        anchors.centerIn: parent; text: index === 0 ? "STOP THE SURVEY" : "THE LOGS"
                        color: index === 0 ? Theme.red : Theme.text; font { family: Theme.mono; pixelSize: Theme.small; letterSpacing: 1 * Theme.u }
                    }
                    MouseArea { anchors.fill: parent; onClicked: { wd.sel = index; if (index === 0) hub.act({a: "wardrive", cmd: "off"}); else wd.openLogs() } }
                }
            }
        }
        Flow {
            id: legendRow
            x: Theme.px(10); y: btns.y + btns.height + Theme.px(8); width: parent.width - Theme.px(20); spacing: Theme.px(8)
            Repeater {
                model: wd.legend
                Row {
                    spacing: Theme.px(4)
                    Rectangle { width: Theme.px(8); height: Theme.px(8); radius: Theme.px(4); color: wd.colour[modelData[0]]; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: modelData[1]; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny } }
                }
            }
        }
        Text {
            id: head
            x: Theme.px(10); y: legendRow.y + legendRow.height + Theme.px(6); width: parent.width - Theme.px(20); elide: Text.ElideRight
            color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.4 * Theme.u }
            text: "HEARD · " + wd.devs.length + " SHOWN"
        }
        Text {
            visible: wd.devs.length === 0
            x: Theme.px(10); y: list.y + Theme.px(4); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: "Nothing heard yet. The listener asks for a passive Wi-Fi scan every few seconds."
        }
        ListView {
            id: list
            x: Theme.px(6); width: parent.width - Theme.px(12)
            y: head.y + head.height + Theme.px(4); height: parent.height - y - Theme.px(8)
            clip: true; interactive: false
            model: wd.devs
            readonly property int wanted: Math.max(0, wd.sel - 2)
            onWantedChanged: positionViewAtIndex(wanted, ListView.Contain)
            delegate: Item {
                readonly property bool current: wd.sel - 2 === index
                readonly property bool placed: wd.has(modelData.lat)
                width: list.width; height: Theme.px(25)
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: "#0f2530" }
                Text {
                    id: c0
                    x: Theme.px(8); width: Theme.px(112); elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter
                    opacity: parent.placed ? 1 : 0.55
                    text: wd.devName(modelData); color: wd.devColour(modelData); font { family: Theme.mono; pixelSize: Theme.body }
                }
                Text {
                    id: c2
                    anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    text: (wd.has(modelData.best_r) ? modelData.best_r : modelData.r) + " dBm" + (modelData.rows ? " · " + modelData.rows : "")
                    color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small }
                }
                Text {
                    anchors { left: c0.right; leftMargin: Theme.px(6); right: c2.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
                    text: [modelData.mk || modelData.p, modelData.k === "wifi" ? (modelData.ch ? "ch " + modelData.ch + " · " + modelData.band + " GHz" : "Wi-Fi") : "Bluetooth"].filter(function (s) { return !!s }).join(" · ")
                }
                MouseArea { anchors.fill: parent; onClicked: { wd.sel = index + 2; wd.picked = String(modelData.id) + String(modelData.p); wd.centre() } }
            }
        }
    }
}
