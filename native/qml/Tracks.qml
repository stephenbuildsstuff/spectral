// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// Aircraft (ADS-B), Ships (AIS) and APRS: a map of what is heard, and its list. One screen for the three, since they
// are the same screen on the web page too: `kind` is "adsb", "ais" or "aprs". ▲▼ walks the list, A centres the map on the one
// chosen, ◀▶ zooms. Receive only.
Item {
    id: tracks
    property string kind: "adsb"
    property var st: ({})
    property string mode: "idle"
    readonly property bool ships: kind === "ais"
    readonly property bool aprs: kind === "aprs"
    readonly property bool running: mode === kind
    readonly property var d: running ? (st.data || ({})) : ({})
    property int sel: 0
    property string picked: ""                   // the chosen one's key: the list keeps its place as it is refreshed
    property bool fitted: false
    signal back()
    signal say(string message, bool bad)

    readonly property var shipColour: ({cargo: "#3fd88a", tanker: "#ff6464", passenger: "#5ab0ff", fishing: "#ffb21e", special: "#3fd8ff", pleasure: "#d98aff", other: "#c8c8c8",
                                        aid: "#ffe066", base: "#ffffff"})
    readonly property var shipKey: [["cargo", "cargo"], ["tanker", "tanker"], ["passenger", "passenger"], ["fishing", "fishing"], ["special", "tug, pilot, SAR"],
                                    ["pleasure", "sail, pleasure"], ["other", "other"], ["aid", "buoy, light"], ["base", "coast"]]
    function altColour(a) { return a === "ground" ? "#c8c8c8" : a === undefined || a === null ? "#dddddd" : a < 5000 ? "#ffb21e" : a < 15000 ? "#ffe066" : a < 30000 ? "#3fd8ff" : "#b8a9ff" }
    function acAlt(a) { return a.alt_baro === "ground" ? "ground" : a.alt_baro !== undefined && a.alt_baro !== null ? a.alt_baro : a.alt_geom }
    function acName(a) { return String(a.flight || "").trim() || String(a.hex).toUpperCase() }
    function shipName(x) { return x.name || (x.kind === "base" ? "Coast station " : x.kind === "aid" ? "Aid " : "MMSI ") + x.mmsi }
    function age(s) { return s === undefined || s === null ? "" : s < 60 ? Math.round(s) + " s" : s < 3600 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h" }
    function has(v) { return v !== undefined && v !== null }
    function ago(s) {
        if (!has(s) || isNaN(s)) return ""
        s = Math.max(0, s)
        return s < 2 ? "now" : s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"
    }

    // the list: [key, name, middle, right, colour]; and the marks for the map
    readonly property var items: {
        var out = []
        if (!running) return out
        if (aprs) {
            ;(d.stations || []).forEach(function (s) {
                var ll = s.track && s.track.length ? s.track[s.track.length - 1] : null
                out.push({key: String(s.name), name: String(s.name), mid: s.comment || "", right: ago(st.now - s.last), colour: "#3dff9a",
                          lat: ll ? ll[0] : null, lon: ll ? ll[1] : null, shape: "dot", rot: 0, label: String(s.name)})
            })
            return out
        }
        if (!ships) {
            ;(d.aircraft || []).forEach(function (a) {
                if (has(a.seen) && a.seen >= 60) return
                var alt = acAlt(a)
                out.push({key: String(a.hex), name: acName(a), mid: alt === "ground" ? "ground" : has(alt) ? alt + " ft" : "", right: has(a.gs) ? Math.round(a.gs) + " kt" : "",
                          colour: altColour(alt), lat: a.lat, lon: a.lon, shape: "plane", rot: +a.track || 0, label: acName(a)})
            })
            return out
        }
        var order = function (x) { return x.kind === "base" ? 2 : x.kind === "aid" ? 1 : 0 }
        ;(d.ships || []).slice().sort(function (p, q) { return order(p) - order(q) || shipName(p).localeCompare(shipName(q)) }).forEach(function (x) {
            var dir = has(x.hdg) ? x.hdg : x.cog, moving = has(x.sog) && x.sog >= 0.5
            out.push({key: String(x.mmsi), name: shipName(x),
                      mid: !has(x.lat) ? ((x.type_text || "no position yet") + " · no position yet")
                         : moving ? x.sog.toFixed(1) + " kn" : (x.status_text || x.type_text || ""), right: age(x.seen),
                      colour: shipColour[x.kind] || shipColour.other, lat: x.lat, lon: x.lon,
                      shape: x.kind === "base" ? "square" : x.kind === "aid" ? "diamond" : moving && has(dir) ? "ship" : "dot", rot: +dir || 0,
                      label: x.kind === "aid" ? "" : shipName(x)})
        })
        return out
    }
    readonly property var marks: {
        var m = [], k = picked
        for (var i = 0; i < items.length; i++) {
            var it = items[i]
            if (has(it.lat) && has(it.lon)) m.push({key: it.key, lat: it.lat, lon: it.lon, shape: it.shape, rot: it.rot, color: it.colour, label: it.label, sel: it.key === k})
        }
        return m
    }
    onItemsChanged: {
        var at = -1
        for (var i = 0; i < items.length; i++) if (items[i].key === picked) at = i
        if (at >= 0) sel = at
        else { sel = Math.min(sel, Math.max(0, items.length - 1)); picked = items.length ? items[sel].key : "" }
    }
    onMarksChanged: if (!fitted && marks.length && visible) fitTimer.restart()
    onVisibleChanged: if (visible) { place(); if (!fitted && marks.length) fitTimer.restart() }
    onRunningChanged: { fitted = false; sel = 0; picked = "" }
    Timer { id: fitTimer; interval: 50; onTriggered: if (map.fit(10)) tracks.fitted = true }
    function place() {                           // before anything is heard: where the kit is (a fix, else the last one)
        if (map.placed) return
        var g = st.kit && st.kit.gps
        if (g && g.mode >= 2 && has(g.lat)) map.setView(g.lat, g.lon, 8)
        else if (st.pos && has(st.pos.lat)) map.setView(st.pos.lat, st.pos.lon, 8)
    }
    onStChanged: if (visible && !map.placed) place()
    function centre() { var it = items[sel]; if (it && has(it.lat) && has(it.lon)) map.panTo(it.lat, it.lon); else if (it) say(it.name + " has not sent a position yet.", false) }

    readonly property var keys: !running ? [["A", "start"], ["B", "back"], ["Y", "stop radio"]]
        : [["▲▼", "move"], ["A", "centre the map on it"], ["◀▶", "zoom"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (!running) { if (name === "a") hub.act({a: "tool", tool: kind}); return }
        if (name === "left") map.zoomBy(-0.5)
        else if (name === "right") map.zoomBy(0.5)
        else if (name === "a") centre()
        else {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(items.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(items.length - 1, sel + 8)
            else return
            picked = items.length ? items[sel].key : ""
        }
    }

    // ---- not running
    Rectangle {
        visible: !tracks.running
        anchors.centerIn: parent
        width: Theme.px(540); height: Theme.px(170); radius: Theme.px(5)
        color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Column {
            anchors.centerIn: parent; spacing: Theme.px(12)
            Text {
                width: Theme.px(490); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                text: !hub.online ? "Spectral's radio server is not running."
                    : tracks.aprs ? "APRS: position reports from ham radio stations and trackers (144.39 MHz)."
                    : tracks.ships ? "Ships, buoys and coast stations on a map, from their AIS signals (161.975 and 162.025 MHz)." : "Aircraft on a map from their ADS-B signals (1090 MHz)."
            }
            Rectangle {
                width: Theme.px(200); height: Theme.px(34); radius: Theme.px(5); anchors.horizontalCenter: parent.horizontalCenter
                color: Theme.panel2; border.width: Theme.px(2); border.color: Theme.amber
                Text { anchors.centerIn: parent; text: tracks.aprs ? "START APRS" : tracks.ships ? "START SHIPS" : "START AIRCRAFT"; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.lead; bold: true; letterSpacing: 1 * Theme.u } }
                MouseArea { anchors.fill: parent; onClicked: hub.act({a: "tool", tool: tracks.kind}) }
            }
            Text {
                width: Theme.px(490); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: tracks.aprs ? "Receive only."
                    : tracks.ships ? "Receive only. AIS needs a marine VHF antenna with a view of the water; indoors the kit hears little."
                                   : "Needs a 1090 MHz antenna; the kit's own antenna hears little there."
            }
        }
    }

    // ---- running: the map, and the list beside it
    Rectangle {
        visible: tracks.running
        x: Theme.px(8); y: Theme.px(8); width: parent.width - side.width - Theme.px(24); height: parent.height - Theme.px(16)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        MapView {
            id: map
            anchors { fill: parent; margins: Theme.hair }
            server: hub.address
            unit: Theme.u
            marks: tracks.marks
            onPicked: function (key) { for (var i = 0; i < tracks.items.length; i++) if (tracks.items[i].key === key) { tracks.sel = i; tracks.picked = key } }
        }
        Corners {}
    }
    Rectangle {
        id: side
        visible: tracks.running
        anchors { right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        width: Theme.px(290)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Text {
            id: head
            x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); elide: Text.ElideRight
            color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.4 * Theme.u }
            text: (tracks.aprs ? tracks.items.length + " stations · " + (tracks.d.packets || 0) + " packets"
                : tracks.ships ? tracks.items.filter(function (x) { return x.shape !== "square" && x.shape !== "diamond" }).length + " ships · " + (tracks.d.msgs || 0) + " messages"
                                : tracks.items.length + " aircraft · " + tracks.marks.length + " on the map").toUpperCase()
        }
        Flow {
            id: legend
            visible: tracks.ships
            x: Theme.px(10); y: Theme.px(28); width: parent.width - Theme.px(20); spacing: Theme.px(8)
            Repeater {
                model: tracks.ships ? tracks.shipKey : []
                Row {
                    spacing: Theme.px(4)
                    Rectangle { width: Theme.px(8); height: Theme.px(8); radius: Theme.px(2); color: tracks.shipColour[modelData[0]]; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: modelData[1]; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny } }
                }
            }
        }
        Text {
            visible: tracks.items.length === 0
            x: Theme.px(10); y: list.y + Theme.px(4); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: tracks.aprs ? "No APRS packets yet." : tracks.ships ? "No ships heard yet. AIS-catcher is listening on 161.975 and 162.025 MHz." : "No aircraft yet."
        }
        ListView {
            id: list
            x: Theme.px(6); width: parent.width - Theme.px(12)
            y: tracks.ships ? legend.y + legend.height + Theme.px(6) : Theme.px(28); height: parent.height - y - Theme.px(8)
            clip: true; interactive: false
            model: tracks.items
            readonly property int wanted: tracks.sel
            onWantedChanged: positionViewAtIndex(wanted, ListView.Contain)
            delegate: Item {
                readonly property bool current: tracks.sel === index
                readonly property bool placed: tracks.has(modelData.lat) && tracks.has(modelData.lon)
                width: list.width; height: Theme.px(25)
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: "#0f2530" }
                Text {
                    id: n0
                    x: Theme.px(8); width: tracks.ships ? Theme.px(118) : tracks.aprs ? Theme.px(92) : Theme.px(84); elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name; color: tracks.ships ? modelData.colour : Theme.green; font { family: Theme.mono; pixelSize: Theme.body }
                    opacity: parent.placed ? 1 : 0.55
                }
                Text { id: n2; anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } text: modelData.right; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small } }
                Text {
                    anchors { left: n0.right; leftMargin: Theme.px(6); right: n2.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    text: modelData.mid; elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                }
                MouseArea { anchors.fill: parent; onClicked: { tracks.sel = index; tracks.picked = modelData.key; tracks.centre() } }
            }
        }
    }
}
