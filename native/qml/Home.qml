// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Home: the sixteen tiles, with what each is doing right now.
Item {
    id: home
    property var st: ({})
    property string mode: "idle"
    property int sel: 0
    property string radarLine: ""              // what the radar last saw, while this window had it open
    signal open(string key, string title)
    signal hide()
    signal settings()

    readonly property var keys: onGear ? [["A", "open Settings"], ["▼", "back to the tiles"], ["B", "back to the tiles"]]
                                      : [["D-pad", "move"], ["A", "open"], ["▲", "settings"], ["Tab", "settings"], ["B", "close"], ["Y", "stop radio"]]
    readonly property var tiles: [
        ["listen", "Listen", "Any frequency · favorites · scan"], ["ham", "Ham radio", "Transceiver · VFO · PTT"],
        ["scan", "Scan all", "Every band, Wi-Fi, Bluetooth"], ["radar", "Radar", "Tags · devices · Flock"],
        ["police", "Police", "Police, fire, EMS calls (P25)"], ["adsb", "Aircraft", "ADS-B map"],
        ["ais", "Ships", "AIS map: ships, buoys"], ["sat", "Satellites", "Meteor weather pictures"],
        ["sensors", "Sensors", "Weather, tyres, meters"], ["remotes", "Remotes", "Gates · fobs · buttons"],
        ["files", "Files", "Recordings · captures · notes"], ["aprs", "APRS", "Ham position reports"],
        ["mesh", "Mesh", "MeshCore + Meshtastic chats"], ["wifi", "Wi-Fi", "Monitor, survey, sniffers"],
        ["net", "Network", "Scan the network you are on"], ["index", "Index", "Where everything lives"]]
    readonly property var viewOfMode: ({adsb: "adsb", sensors: "sensors", aprs: "aprs", survey: "scan", listen: "listen", ham: "ham",
                                        p25: "police", dv: "police", ais: "ais", sat: "sat", remotes: "remotes"})

    function two(n) { return (n < 10 ? "0" : "") + n }
    function fmtF(mhz) {
        if (mhz === undefined || mhz === null) return ""
        if (mhz < 2) { var k = mhz * 1000; return (Math.abs(k - Math.round(k)) < 0.05 ? Math.round(k) : k.toFixed(1)) + " kHz" }
        return (+mhz).toFixed(mhz >= 1000 ? 2 : 3)
    }
    function running(key) {
        if (viewOfMode[mode] === key) return true
        if (key === "net") return !!st.netrun
        if (key === "wifi") return !!(st.sniff && (st.sniff.running || st.sniff.kismet))
        return false
    }
    function live(key) {                         // the amber line: the same words the web page shows
        var d = st.data, k = st.kit
        if (key === "listen") return mode === "listen" && d ? "▶ " + fmtF(d.freq) + " " + (d.chl || (d.rds && d.rds.ps ? d.rds.ps.trim() : "")) : ""
        if (key === "scan") return mode === "survey" && d ? "pass " + ((d.pass || 0) + 1) + " · " + (d.signals || []).length + " found" : ""
        if (key === "police") return mode === "p25" && d && d.cur ? (d.cur.tgid ? "▶ " + (d.cur.tag || "TG " + d.cur.tgid) : "waiting for a call") : ""
        if (key === "adsb") return mode === "adsb" && d ? (d.aircraft || []).length + " aircraft" : ""
        if (key === "ais") return mode === "ais" && d ? (d.ships || []).filter(function (x) { return x.kind !== "aid" && x.kind !== "base" }).length + " ships" : ""
        if (key === "sensors") return mode === "sensors" && d ? (d.devices || []).length + " devices" : ""
        if (key === "aprs") return mode === "aprs" && d ? (d.stations || []).length + " stations" : ""
        if (key === "radar") return radarLine
        if (key === "remotes") return mode === "remotes" && d ? (d.found || []).length + " codes" : ""
        if (key === "net") return st.netrun ? "▶ " + st.netrun.kind + " " + Math.round(st.netrun.pct || 0) + "%" : ""
        if (key === "sat") {
            var sb = st.satb
            if (sb && sb.rec) return "● recording " + sb.rec.sat
            if (sb && sb.next) { var t = new Date(sb.next.aos * 1000); return "next " + two(t.getHours()) + ":" + two(t.getMinutes()) + " · " + Math.round(sb.next.max_el) + "°" }
            return ""
        }
        if (key === "mesh" && k) {
            var mu = st.meshb ? (((st.meshb.mc || {}).unread || 0) + ((st.meshb.mt || {}).unread || 0)) : 0
            return (k.mesh === "meshcore" ? "MeshCore on" : k.mesh === "meshtastic" ? "Meshtastic on" : "radio off") + (mu ? " · ✉ " + mu + " unread" : "")
        }
        if (key === "wifi" && k) {
            var S = st.sniff || {}
            if (S.running) return S.mode === "wifi" ? "▶ SNIFFER" : "▶ CAPTURE " + (S.packets || 0) + " packets"
            if (S.kismet) return "▶ KISMET"
            return k.wifi ? (k.wifi.monitor ? "MONITOR MODE ON" : (k.wifi.conn ? "on " + k.wifi.conn : "not connected")) : ""
        }
        return ""
    }
    // The header's gear has the focus. Up from the top row of tiles reaches it, the way the page put its own
    // gear in the focus order on Home - a button you can see and cannot reach with the D-pad is worse than no
    // button at all, which is what it was when it only answered the trackball.
    property bool onGear: false
    onVisibleChanged: if (!visible) onGear = false

    function key(name, text) {
        if (onGear) {
            if (name === "a" || name === "tab") { onGear = false; settings() }
            else if (name === "down" || name === "b") onGear = false
            else if (name === "y") hub.act({a: "quiet"})
            return
        }
        var col = sel % 4, row = Math.floor(sel / 4)
        if (name === "left" && col > 0) sel--
        else if (name === "right" && col < 3) sel++
        else if (name === "up" && row > 0) sel -= 4
        else if (name === "up") onGear = true    // already on the top row: up goes to the header
        else if (name === "down" && row < 3) sel += 4
        else if (name === "a") open(tiles[sel][0], tiles[sel][1])
        else if (name === "b") hide()
        else if (name === "y") hub.act({a: "quiet"})
        else if (name === "tab") settings()      // the header's Settings, as the page's Tab reaches it
    }

    readonly property int gap: Theme.px(8)
    readonly property int tw: Math.floor((width - 5 * gap) / 4)
    readonly property int th: Math.floor((height - 5 * gap) / 4)
    Repeater {
        model: home.tiles
        Tile {
            x: home.gap + (index % 4) * (home.tw + home.gap)
            y: home.gap + Math.floor(index / 4) * (home.th + home.gap)
            width: home.tw; height: home.th
            key: modelData[0]; title: modelData[1]; sub: modelData[2]
            live: home.live(modelData[0])
            running: home.running(modelData[0])
            current: home.sel === index && !home.onGear
            onPicked: { home.sel = index; home.open(modelData[0], modelData[1]) }
        }
    }
}
