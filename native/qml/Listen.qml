// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// Listen: the receiver, as the web page has it. Left: four tabs (Tune, Lists, Rec, Settings); right: the frequency,
// the badges and meter, the station's RDS line, the spectrum and the waterfall. Typing digits enters a frequency.
// Not here yet (still in Spectral's own window): Fox hunt, Morse, Sound shape, VOR bearing, Decoder apps, trimming a
// recording and reading one back as a remote, pager, beacon or TETRA.
Item {
    id: listen
    property var st: ({})
    property string mode: "idle"
    property var dialogs: null
    readonly property var rx: st.data || null
    readonly property bool listening: mode === "listen" && rx !== null && rx.f !== undefined && rx.f !== null && !rx.hung
    readonly property var opts: hub.meta.rx && hub.meta.rx.opts ? hub.meta.rx.opts : null
    property string tab: "tune"
    property string zone: "rows"                // where the D-pad is: "tabs", "rows", "btns" (Lists) or "items"
    property int sel: 0
    property double asked: 0                    // when a start was asked for: "Starting…" until the receiver answers
    property var groupWant: null
    property var remoteWant: null
    property var recs: null                     // /api/recs: {dir, items, free, playing}
    signal back()
    signal say(string message, bool bad)
    signal openSecplus(var press)                // a Security+ press read here: Remotes sends the next one

    readonly property var modeName: ({wfm: "WFM", nfm: "NFM", am: "AM", usb: "USB", lsb: "LSB", cw: "CW", dsb: "DSB", raw: "RAW I/Q"})
    readonly property var busyName: ({adsb: "Aircraft", sensors: "Sensors", aprs: "APRS", survey: "Scan all", p25: "Police (OP25)", dv: "Police (a DMR channel)",
                                      sdrpp: "SDR++", ais: "Ships", sat: "a satellite pass"})
    readonly property var tabs: [["tune", "Tune"], ["lists", "★ Lists"], ["rec", "Rec"], ["set", "Settings"]]
    readonly property var tuneRows: [["f", "Frequency"], ["mode", "Mode"], ["bw", "Bandwidth"], ["step", "Step"], ["sql", "Squelch"], ["vol", "Volume"],
                                     ["gain", "RF gain"], ["zoom", "Zoom"], ["scan", "Scan list"]]
    readonly property var setRows: [["remote", "Remote control"], ["stream", "Sound stream"], ["agc", "AGC (AM SSB CW)"], ["deemph", "De-emphasis (FM)"],
                                    ["stereo", "Stereo (WFM)"], ["rds", "RDS (WFM)"], ["tone", "Tone filter (NFM)"], ["pitch", "CW pitch"], ["hang", "Scan waits"],
                                    ["dev", "Radio"], ["amp", "HackRF amp"], ["rate", "Sample rate"], ["ppm", "Correction"], ["dcblock", "DC spike filter"],
                                    ["bias", "Antenna power"], ["fft", "FFT size"], ["fps", "Waterfall"], ["avg", "Smoothing"],
                                    ["fox", "Fox hunt"], ["cw", "Morse"], ["scope", "Sound shape"], ["vor", "VOR bearing"],
                                    ["wx", "Weather alerts"], ["hf", "HF data (FT8, WSPR)"],
                                    ["hd", "HD Radio (digital FM)"], ["dsc", "DSC (marine ch 70)"],
                                    ["datv", "Digital TV (DVB-S, DVB-S2)"],
                                    ["apps", "Decoder apps"],
                                    ["wfmin", "Colours from"],
                                    ["wfmax", "Colours to"]]
    readonly property bool hackrf: listening && rx.dev === "hackrf"
    readonly property bool playingIq: listening && !!rx.srcfile
    readonly property var rows: tab === "tune" ? tuneRows
        : tab === "lists" ? [["group", "List"]]
        : tab === "rec" ? (playingIq ? [["recau", "Sound"], ["recskip", "Skip silence"], ["reciq", "IQ (raw)"], ["src", "Playing IQ"]]
                                     : [["recau", "Sound"], ["recskip", "Skip silence"], ["reciq", "IQ (raw)"]])
        : setRows.filter(function (r) { return r[0] !== "amp" || hackrf })
    readonly property int itemCount: tab === "lists" ? channels.length : tab === "rec" && recs && recs.items ? recs.items.length : 0

    function has(v) { return v !== undefined && v !== null }

    // ---------------------------------------------------------------- words
    function trimNum(v, dec) { return String(+v.toFixed(dec)) }
    function hzText(hz) {
        if (hz === undefined || hz === null) return ""
        if (hz < 1000) return Math.round(hz) + " Hz"
        if (hz < 1e6) return trimNum(hz / 1000, 2) + " kHz"
        return trimNum(hz / 1e6, 3) + " MHz"
    }
    function fmtHz(hz) {
        var s = (hz / 1e6).toFixed(6)
        while (s.charAt(s.length - 1) === "0" && s.length - s.indexOf(".") > 4) s = s.slice(0, -1)
        return s
    }
    function freqText(hz) { return hz < 2e6 ? trimNum(hz / 1000, 3) + " kHz" : fmtHz(hz) + " MHz" }
    function mmss(s) { s = Math.round(s || 0); return Math.floor(s / 60) + ":" + (s % 60 < 10 ? "0" : "") + (s % 60) }
    function mbText(n) { return n === undefined || n === null ? "" : n < 1e9 ? (n / 1e6).toFixed(1) + " MB" : (n / 1e9).toFixed(2) + " GB" }
    function valText(k, v) {
        if (k === "mode") return modeName[v] || v
        if (k === "bw" || k === "step") return hzText(v)
        if (k === "sql") return v <= 0 ? "open" : Math.round(v) + " dB"
        if (k === "vol") return Math.round(v * 100) + "%"
        if (k === "gain") return v === "auto" ? "auto" : (+v).toFixed(1) + " dB"
        if (k === "zoom") return v ? hzText(v) : "all " + hzText(((rx && rx.rate) || 1024000) * 0.84)
        if (k === "agc") return ({fast: "fast", med: "medium", slow: "slow"})[v] || v
        if (k === "deemph") return v ? v + " µs" + (v === 75 ? " (US)" : v === 50 ? " (Europe)" : "") : "off"
        if (k === "stereo" || k === "tone" || k === "dcblock" || k === "bias" || k === "rds") return v ? "on" : "off"
        if (k === "pitch") return v + " Hz"
        if (k === "hang") return v + " s"
        if (k === "rate") return (v / 1e6).toFixed(3).replace(/\.?0+$/, "") + " MS/s"
        if (k === "ppm") return (v > 0 ? "+" : "") + v + " ppm"
        if (k === "fft") return v + " (" + hzText(((rx && rx.rate) || 1024000) / v) + ")"
        if (k === "fps") return v + " rows/s"
        if (k === "avg") return ({"1": "none", "0.7": "light", "0.5": "some", "0.35": "medium", "0.2": "more", "0.1": "heavy"})[String(v)] || String(v)
        if (k === "wfmin" || k === "wfmax") return (v > 0 ? "+" : "") + v + " dB"
        return String(v)
    }
    function value(k) {
        if (!listening) return ""
        var L = rx
        if (k === "f") return freqText(curF)
        if (k === "mode") return valText("mode", L.mode)
        if (k === "bw") return hzText(L.bw)
        if (k === "step") return hzText(L.step)
        if (k === "sql" || k === "vol" || k === "gain") return valText(k, L[k])
        if (k === "scan") return L.scan ? (L.holding ? "ON · holding" : "ON") : "off"
        if (k === "recau" || k === "reciq") { var r = (L.rec || {})[k === "recau" ? "audio" : "iq"]; return r ? "● " + mmss(r.secs) + " " + mbText(r.bytes) : "off" }
        if (k === "recskip") return (L.rec || {}).skip ? "on" : "off"
        if (k === "src") return "A: back to the SDR"
        if (k === "remote") { var m = L.remote || {}, how = remoteCur(); return how === "off" ? "off" : (how === "net" ? "network" : "this kit") + " · " + (m.port || 7356) + (m.clients ? " · " + m.clients + " in" : "") }
        if (k === "stream") return (L.remote || {}).stream || "off"
        if (k === "group") return (L.g && L.g.name) || "—"
        if (k === "rate") return valText("rate", L.rate)
        if (k === "dev") {
            var ds = L.devs || []
            for (var i = 0; i < ds.length; i++) if (ds[i].id === L.dev) return ds[i].name
            return ({rtl: "AIO RTL-SDR", hackrf: "HackRF", soapy: "LimeSDR (SoapySDR)"})[L.dev] || L.dev
        }
        if (k === "amp") return L.amp ? "on (+14 dB)" : "off"
        if (k === "fox") return foxOn ? "on" : "off"
        if (k === "cw") {
            var c = st.cw || ({})
            if (!c.on) return "off"
            return (c.signal ? (c.wpm ? c.wpm + " wpm" : "listening") : "no note") + " · " + (c.tone || "?") + " Hz" + (c.fixed ? "" : " auto")
        }
        if (k === "scope") return (st.scope || {}).on ? ({trace: "level over time", bars: "the audio band", both: "both"})[scView] : "off"
        if (k === "vor") { var vr = st.vor || ({}); return !vr.on ? "off" : (has(vr.radial) ? vr.radial.toFixed(1) + "°" : "listening") }
        // The weather watch says the WORST thing standing, because that is the one word worth reading at a
        // glance. With nothing standing it says whether it is actually hearing a transmitter, since "on" and
        // "hearing a station" are different states and only the second one would catch an alert.
        if (k === "wx") {
            var w = st.wx || ({})
            if (!w.have) return "not on this kit"
            if (!w.on) return "off"
            var act = w.active || []
            if (act.length) {
                var worst = act[0], more = act.length > 1 ? " +" + (act.length - 1) : ""
                return (worst.kind === "warning" ? "⚠ " : "") + (worst.event_name || worst.event) + more
            }
            return w.station ? "armed, hearing a station" : (w.tuned ? "armed, no station" : "armed, off channel")
        }
        // HF data says how many it has read, because that is the only number that means anything: a slot that
        // decodes nothing is the normal state of a quiet band, and "on" on its own tells you nothing at all.
        if (k === "hf") {
            var h = st.hf || ({})
            if (!h.have) return "not on this kit"
            if (!h.on) return "off"
            var n = (h.decodes || []).length
            return (h.name || "HF") + " · " + (n ? n + (n === 1 ? " read" : " read") : "listening")
                 + (h.busy ? " · decoding" : "")
        }
        // HD Radio says the STATION and how many streams it carries, because that is what you switched it on
        // to find out. Whether the audio will decode is a separate sentence in the panel, not crammed in here.
        if (k === "hd") {
            var D = st.hd || ({})
            if (!D.have) return "not on this kit"
            if (!D.on) return "off"
            if (D.nothing) return "nothing coming through"
            if (!D.sync) return "looking for the digital sidebands…"
            var np = (D.programs || []).length
            return (D.station || "locked") + (np ? " · " + np + (np === 1 ? " stream" : " streams") : "")
        }
        // DSC counts DISTRESS separately from everything else, because one distress alert among forty routine
        // calls is the only one that matters and a bare total would bury it.
        if (k === "dsc") {
            var S = st.dsc || ({})
            if (!S.have) return "not on this kit"
            if (!S.on) return "off"
            var n = (S.calls || []).length
            if (S.distress) return "⚠ " + S.distress + " DISTRESS" + (n > S.distress ? " · " + n + " calls" : "")
            if (n) return n + (n === 1 ? " call" : " calls")
            return S.tuned ? "watching channel 70" : "watching, but off channel 70"
        }
        if (k === "apps") return apps().length ? apps().length + " installed" : "none installed"
        var v = (L.set || {})[k]
        return v === undefined ? "" : valText(k, v)
    }
    function choices(k) {
        var O = opts, L = rx
        if (!O || !L) return []
        var list
        if (k === "mode") return hub.meta.rx.modes.map(function (m) { return [m, modeName[m]] })
        if (k === "bw") list = O.bw[L.mode] || []
        else if (k === "gain") list = L.gains || ["auto"].concat(hub.meta.rx.gains)
        else if (k === "rate") list = L.rates || O.rate
        else if (k === "dev") return (L.devs || []).map(function (d) { return [d.id, d.name + (d.present === false ? " (not plugged in)" : d.present === null ? " (if installed)" : "")] })
        else if (k === "amp") return [[false, "off"], [true, "on (+14 dB)"]]
        else if (k === "sql") list = [0, 2, 4, 6, 8, 10, 12, 15, 20, 25, 30, 40]
        else if (k === "vol") list = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1]
        else if (k === "ppm") list = [-60, -40, -30, -20, -10, -5, 0, 5, 10, 20, 30, 40, 60]
        else list = O[k] || []
        return list.map(function (v) { return [v, valText(k, v)] })
    }
    function current(k) {
        var L = rx
        if (k === "mode") return L.mode
        if (k === "rate") return L.rate
        if (k === "dev") return L.dev
        if (k === "amp") return !!L.amp
        if (k === "bw") return L.bw
        if (k === "step") return L.step
        if (k === "sql" || k === "vol" || k === "gain") return L[k]
        return (L.set || {})[k]
    }
    function label(k) { for (var i = 0; i < rows.length; i++) if (rows[i][0] === k) return rows[i][1]; return k }

    // where it is tuned: the newest of the state and the waterfall's rows, so the dial follows the key at once
    readonly property double curF: !listening ? 0 : (wf.rowCount > 0 && wf.rowTime > rx.t ? wf.tuned : rx.f)
    readonly property string freqAll: curF < 2e6 ? trimNum(curF / 1000, 3) : fmtHz(curF)
    readonly property int freqDot: freqAll.indexOf(".")
    readonly property bool freqLong: freqDot > 0 && freqAll.length - freqDot > 4
    readonly property string freqMain: freqLong ? freqAll.slice(0, freqDot + 4) : freqAll
    readonly property string freqRest: freqLong ? freqAll.slice(freqDot + 4) : ""

    // ---------------------------------------------------------------- the lists
    readonly property string groupId: listening && rx.g ? rx.g.id : ""
    readonly property var groups: hub.favs.groups || []
    property var channels: []                   // the list in use: [{n, f, m}]
    function group(id) { for (var i = 0; i < groups.length; i++) if (groups[i].id === id) return groups[i]; return null }
    function itemsOf(g) {
        var out = []
        if (!g) return out
        if (g.kind === "range") {
            var names = g.names || {}
            for (var f = g.start; f <= g.stop && out.length < 4000; f += g.step) out.push({n: names[String(f)] || "", f: f, m: g.m})
        } else {
            var items = g.items || []
            for (var j = 0; j < items.length; j++) out.push({n: items[j].n || "", f: items[j].f, m: items[j].m || g.m || "nfm"})
        }
        return out
    }
    function editable(g) { return !!g && g.kind === "list" && g.id !== "ps" }
    function own(g) { return editable(g) && !g.preset }
    function loadChannels() { channels = itemsOf(group(groupId)) }
    onGroupIdChanged: { loadChannels(); if (zone === "items" && tab === "lists") sel = startItem() }
    Connections { target: hub; function onFavsChanged() { listen.loadChannels() } }
    readonly property var levels: {             // channel index -> level, from the receiver's last look at each
        var m = ({}), lv = listening && rx.lv ? rx.lv : []
        for (var i = 0; i < lv.length; i++) m[lv[i][0]] = lv[i][1]
        return m
    }
    readonly property var locked: listening && rx.locked ? rx.locked : []
    function startItem() { return !listening ? 0 : rx.i !== undefined && rx.i !== null ? rx.i : rx.near !== undefined && rx.near !== null ? rx.near : 0 }

    function groupStep(d) {                      // the next list; a fast D-pad steps from where it asked to go
        var gs = groups
        if (!gs.length) return
        var live = groupId, now = Date.now()
        var cur = groupWant && now - groupWant.t < 2500 && groupWant.v !== live ? groupWant.v : live
        var k = 0
        for (var i = 0; i < gs.length; i++) if (gs[i].id === cur) k = i
        var g = gs[(k + d + gs.length) % gs.length]
        groupWant = {v: g.id, t: now}
        hub.act({a: "rx_group", g: g.id})
    }
    function fav(op, extra, then) {
        var a = {a: "fav", op: op}
        for (var k in (extra || {})) a[k] = extra[k]
        hub.act(a, function (r) { hub.reloadFavs(); if (then) then(r) })
    }
    function rdsName() {                         // a new favorite's name: the station's own (RDS), with its call letters
        var R = rx.rds
        if (!R || !R.pi) return ""
        var ps = R.ps_full ? (R.ps || "").trim() : ""
        return ps ? ps + (R.call ? " (" + R.call + ")" : "") : (R.call || "")
    }
    function addFav() {
        var L = rx, g = group(groupId), to = own(g) ? g.id : "fav", nm = rdsName()
        fav("add", {g: to, f: L.f, m: L.mode, bw: L.bw, n: nm}, function (r) {
            if (!r || !r.ok || !r.x) return
            dialogs.prompt("Name it?", "Saved in " + ((group(r.x.g) || {}).name || "Favorites") + ": " + freqText(L.f) + " " + (modeName[L.mode] || "") + ". A name is optional.", nm,
                           function (v) { if (v.trim()) fav("rename", {g: r.x.g, i: r.x.i, n: v.trim()}) })
        })
    }
    function itemMenu(i) {
        var L = rx, g = group(groupId), it = channels[i]
        if (!g || !it) return
        var name = it.n || freqText(it.f), isLocked = locked.indexOf(i) >= 0, o = []
        var here = function (op, extra, then) { var e = {g: g.id, i: i}; for (var k in (extra || {})) e[k] = extra[k]; fav(op, e, then) }
        var follow = function (r) { if (r && r.ok && r.x && zone === "items") sel = r.x.i }
        if (g.id !== "ps") o.push({t: "Rename", fn: function () { dialogs.prompt("Rename", name + " · " + freqText(it.f), it.n || "", function (v) { here("rename", {n: v.trim()}) }) }})
        if (editable(g)) {
            o.push({t: "Move up", fn: function () { here("move", {d: -1}, follow) }})
            o.push({t: "Move down", fn: function () { here("move", {d: 1}, follow) }})
            var others = groups.filter(function (x) { return editable(x) && x.id !== g.id })
            if (others.length) o.push({t: "Move to another list…", fn: function () {
                dialogs.menu("Move " + name + " to", "", others.map(function (x) { return {t: x.name, fn: function () { here("move_to", {to: x.id}) }} })) }})
            o.push({t: "Keep the mode and bandwidth now in use (" + (modeName[L.mode] || L.mode) + ", " + hzText(L.bw) + ")", fn: function () { here("set", {m: L.mode, bw: L.bw}) }})
        } else {
            o.push({t: "Add to Favorites", fn: function () { fav("add", {g: "fav", f: it.f, m: it.m, n: it.n}) }})
        }
        o.push({t: isLocked ? "Let it back into the scan" : "Lock it out of the scan", fn: function () { hub.lcmd({cmd: "lock"}) }})
        if (editable(g)) o.push({t: "Delete", cls: "bad", fn: function () { dialogs.confirm("Delete " + name + "?", "It is removed from " + g.name + ".", function () { here("delete") }) }})
        dialogs.menu(name, freqText(it.f) + " · " + (modeName[it.m] || it.m) + " · " + g.name, o)
    }
    function pickGroup() {
        dialogs.menu("Lists", "A picks the list to step through and scan.", groups.map(function (g) {
            return {t: g.name + "  ·  " + itemsOf(g).length, cls: g.id === groupId ? "cur" : "", fn: function () { hub.act({a: "rx_group", g: g.id}) }} }))
    }
    function groupMenu() {
        var L = rx, g = group(groupId), o = []
        o.push({t: L.scan ? "Stop the scan" : "Scan this list", fn: function () { hub.lcmd({cmd: "scan"}) }})
        o.push({t: "Pick a list…", fn: pickGroup})
        o.push({t: "New list", fn: function () { dialogs.prompt("New list", "A name for it:", "", function (v) {
            fav("group_new", {n: v.trim()}, function (r) { if (r && r.ok && r.x) hub.act({a: "rx_group", g: r.x.g}) }) }) }})
        o.push({t: "New band (a range to step through and scan)", fn: newRange})
        if (g && g.id !== "ps") {
            o.push({t: "Rename this list", fn: function () { dialogs.prompt("Rename the list", g.name, g.name, function (v) { fav("group_rename", {g: g.id, n: v.trim()}) }) }})
            o.push({t: "Move this list up", fn: function () { fav("group_move", {g: g.id, d: -1}) }})
            o.push({t: "Move this list down", fn: function () { fav("group_move", {g: g.id, d: 1}) }})
            if (locked.length) o.push({t: "Let every channel back into the scan", fn: function () { hub.lcmd({cmd: "unlock_all"}) }})
            if (g.id !== "fav") o.push({t: "Delete this list", cls: "bad", fn: function () {
                dialogs.confirm("Delete the list " + g.name + "?", "Its " + itemsOf(g).length + " channels go with it.",
                                function () { fav("group_delete", {g: g.id}, function () { hub.act({a: "rx_group", g: "fav"}) }) }) }})
        }
        dialogs.menu((g && g.name) || "Lists", g ? (g.kind === "range" ? "A band: " + freqText(g.start) + " to " + freqText(g.stop) + ", every " + hzText(g.step)
                                                                       : itemsOf(g).length + " channels") : "", o)
    }
    function newRange() {
        var L = rx, mhz = function (v) { return parseFloat(String(v).replace(",", ".")) }
        dialogs.prompt("New band: its name", "For example: Ham 2 m, Business UHF", "", function (name) {
            dialogs.prompt("Starts at (MHz)", name, fmtHz(L.f), function (a) {
                dialogs.prompt("Ends at (MHz)", name + " from " + a + " MHz", fmtHz(L.f + 1e6), function (b) {
                    dialogs.prompt("Step (kHz)", name + ": " + a + " to " + b + " MHz", String((L.step || 12500) / 1000), function (s) {
                        dialogs.menu("Mode for " + name, "", hub.meta.rx.modes.map(function (m) {
                            return {t: modeName[m], cls: m === L.mode ? "cur" : "", fn: function () {
                                fav("range_new", {n: name.trim(), start: Math.round(mhz(a) * 1e6), stop: Math.round(mhz(b) * 1e6), step: Math.round(mhz(s) * 1000), m: m},
                                    function (r) { if (r && r.ok && r.x) hub.act({a: "rx_group", g: r.x.g}) }) }} }))
                    })
                })
            })
        })
    }

    // ---------------------------------------------------------------- the five tools that read the sound
    // Four of them read what the receiver is already playing - they open no radio of their own and save nothing -
    // and the fifth is a door to the decoder programs that have their own windows. The fox hunt is worked out
    // here, from the level that arrives with the state; the other three are the kit's own, read from it.
    property bool foxOn: false
    property var foxPeak: null
    property var foxHist: []
    readonly property real foxLevel: listening && has(rx.level) ? rx.level : 0
    onFoxLevelChanged: {
        if (!foxOn || !listening) return
        var h = foxHist.slice(-23)
        h.push(foxLevel)
        foxHist = h
        if (foxPeak === null || foxLevel > foxPeak) foxPeak = foxLevel
    }
    readonly property string foxTrend: {
        if (foxHist.length < 6) return "steady"
        var mid = Math.floor(foxHist.length / 2), older = 0, newer = 0
        for (var i = 0; i < mid; i++) older += foxHist[i]
        for (var j = mid; j < foxHist.length; j++) newer += foxHist[j]
        var d = newer / (foxHist.length - mid) - older / mid
        return d > 1.5 ? "warmer" : d < -1.5 ? "colder" : "steady"
    }
    function foxReset() { foxPeak = null; foxHist = [] }
    function foxMenu() {
        dialogs.menu("Fox hunt", foxOn
            ? "Walk with the kit and watch the number. Peak hold shows the best you have seen; reset it when you move."
            : "Turns the level into a direction finder: a big reading, a peak hold, and whether you are getting warmer.",
            [{t: foxOn ? "Turn it off" : "Turn it on", fn: function () { listen.foxOn = !listen.foxOn; listen.foxReset() }},
             {t: "Reset the peak", fn: function () { listen.foxReset() }}])
    }

    // Morse: the kit decodes the receiver's own sound, so it reads whatever is tuned and you still hear it.
    readonly property var cwTones: [0, 400, 500, 600, 700, 800, 1000]
    function cwMenu() {
        var c = st.cw || ({}), o = [{t: c.on ? "Turn it off" : "Turn it on", fn: function () { hub.act({a: c.on ? "cw_off" : "cw_on"}) }}]
        if (c.on) {
            o.push({t: "Clear what it has read", fn: function () { hub.act({a: "cw_clear"}) }})
            cwTones.forEach(function (t) {
                o.push({t: t ? "Listen at " + t + " Hz" : "Find the note itself",
                        cls: (t ? c.tone === t && c.fixed : !c.fixed) ? "cur" : "",
                        fn: function () { hub.act(t ? {a: "cw_on", tone: t} : {a: "cw_on"}) }})
            })
        }
        dialogs.menu("Morse", c.on
            ? "It is reading the receiver’s sound. Told the note (your CW pitch) it misses nothing; left to find the note itself it can lose the first letter of a transmission while it moves onto it. An unknown pattern prints as ?. Nothing is saved."
            : "Reads Morse from the receiver’s own sound, so it decodes whatever is tuned and you still hear it. Nothing is saved.", o)
    }

    // Sound shape: the level over time, or the audio band in bars, from the sound stream the kit already taps.
    readonly property var scopeViews: [["trace", "Level over time"], ["bars", "The audio band in bars"], ["both", "Both at once"]]
    property string scView: "trace"
    property var scopeData: null
    readonly property bool scopeOn: !!(st.scope || {}).on
    Timer {
        interval: 250; repeat: true
        running: listen.visible && listen.scopeOn && hub.awake && !dialogs.open
        onTriggered: hub.get("/api/scope", function (r) { if (r) listen.scopeData = r })
    }
    onScopeDataChanged: if (scopeCanvas.visible) scopeCanvas.requestPaint()
    function scopeMenu() {
        var on = scopeOn, o = [{t: on ? "Turn it off" : "Turn it on", fn: function () { hub.act({a: on ? "scope_off" : "scope_on"}) }}]
        if (on) scopeViews.forEach(function (v) {
            o.push({t: v[1], cls: v[0] === listen.scView ? "cur" : "", fn: function () { listen.scView = v[0]; scopeCanvas.requestPaint() }}) })
        dialogs.menu("Sound shape", on
            ? "Level over time, or the audio band in bars, measured from the sound you are hearing. Four readings a second. Nothing is recorded."
            : "Shows the sound you are hearing as a shape: its level over the last few seconds, or the audio band in bars. Useful for seeing whether a signal is there at all, where the audio sits, and how much hum or hiss is on it. Nothing is recorded.", o)
    }

    // VOR: the bearing FROM the station, worked out from the receiver's own AM sound, with the station's own
    // Morse callsign read off the same sound. Receive only.
    function vorMenu() {
        var v = st.vor || ({})
        dialogs.menu("VOR bearing", v.on
            ? "It is reading the receiver’s sound. The radial is the magnetic bearing FROM the station, as charts publish it; the second figure is the reciprocal, towards it. \"Steady to\" is how much the last readings disagree — treat a wide spread as a weak signal, not a moving aeroplane."
            : "Works out the bearing from a VOR beacon using the receiver’s own sound: tune the station on 108–118 MHz in AM with a wide filter (22 kHz or more, because the reference tone rides on a 9960 Hz subcarrier). It also reads the station’s Morse callsign at 1020 Hz. Receive only.",
            [{t: v.on ? "Turn it off" : "Turn it on", fn: function () { hub.act({a: v.on ? "vor_off" : "vor_on"}) }}])
    }

    // Weather and emergency alerts (SAME), read off the receiver's own sound. Receive only.
    //
    // THERE IS NO AREA FILTER AND THAT IS DELIBERATE. A SAME header carries county codes, but a NOAA Weather
    // Radio transmitter only covers its own local area, so everything it sends is already for where the kit is.
    // Filtering would mean asking the operator for county codes this kit does not carry a table of - a setup
    // step, on paper, before the thing works at all. An unprogrammed consumer weather radio alerts on
    // everything for the same reason. Narrowing to particular counties is a refinement for later, if alerts
    // for neighbouring counties ever turn out to be a nuisance.
    function wxWhen(a) {                         // how long an alert has left, in words
        if (!a || !a.expires) return ""
        var left = a.expires - (Date.now() / 1000)
        if (left <= 0) return "expired"
        if (left < 3600) return "another " + Math.round(left / 60) + " min"
        return "another " + (left / 3600).toFixed(1) + " h"
    }
    function wxLine(a) {
        if (!a) return ""
        var bits = [a.event_name || a.event, a.org_name || a.org]
        if (a.states && a.states.length) bits.push(a.states.join(", "))
        if (a.station) bits.push("from " + a.station)
        var w = wxWhen(a)
        if (w) bits.push(w)
        if (a.conf === "once") bits.push("heard once, not confirmed")
        return bits.filter(function (x) { return !!x }).join(" · ")
    }
    function wxMenu() {
        var w = st.wx || ({}), act = w.active || [], recent = w.recent || []
        if (!w.have) {
            dialogs.menu("Weather alerts", "This kit cannot read alerts: " + (w.err || "samerx.py is not installed (it needs numpy)") + ".", [])
            return
        }
        var body
        if (!w.on) {
            body = "Reads the alert headers NOAA Weather Radio and broadcast stations send ahead of a warning - "
                 + "who sent it, what it is, which counties, and for how long. Turning it on tunes the radio to the "
                 + "weather channels (162.400-162.550) and finds the strongest transmitter near you, then watches it. "
                 + "An alert is announced wherever you are in the app. Receive only; nothing is recorded or sent.\n\n"
                 + "Everything the transmitter sends counts as yours - a weather transmitter is local, so there is "
                 + "nothing to set up."
        } else {
            var where = w.station ? "Hearing a transmitter" : (w.tuned ? "On the weather channels, but no transmitter is coming through"
                                                                       : "NOT on a weather channel - the radio has been tuned away")
            body = where + "." + (w.note ? " " + w.note : "")
            if (w.tone_at) body += " The 1050 Hz attention tone has been heard."
            body += "\n\n"
            body += act.length ? ("STANDING NOW:\n" + act.map(function (a) { return "  " + wxLine(a) }).join("\n"))
                               : "Nothing standing. It will announce one the moment it arrives."
            if (recent.length) {
                var old = recent.filter(function (a) { return act.indexOf(a) < 0 })
                if (old.length) body += "\n\nEARLIER:\n" + old.slice(0, 5).map(function (a) { return "  " + wxLine(a) }).join("\n")
            }
        }
        var o = [{t: w.on ? "Turn the watch off" : "Turn the watch on", fn: function () { hub.act({a: w.on ? "wx_off" : "wx_on"}) }}]
        if (w.on && !w.tuned)                    // it is watching sound that cannot carry an alert: offer the way back
            o.push({t: "Tune back to the weather channels", fn: function () { hub.act({a: "wx_on"}) }})
        dialogs.menu("Weather alerts", body, o)
    }

    // FT8, FT4 and WSPR, read off the receiver's own sound and decoded by WSJT-X's own jt9 and wsprd.
    //
    // WHY THIS IS NOT JUST A LINK TO THE APPS ROW BELOW. Launching WSJT-X works and always has - it also takes
    // the radio off the receiver, opens its own window on this panel, and wants its audio device set by hand.
    // Here the receiver keeps the dongle and you can still listen to the band while it decodes, which is the
    // entire difference and the reason the row exists.
    function hfWhen(d) {                         // one decode, as one line
        if (!d) return ""
        var bits = []
        bits.push((d.snr >= 0 ? "+" : "") + d.snr + " dB")
        if (d.dt !== undefined && d.dt !== null) bits.push((d.dt >= 0 ? "+" : "") + d.dt.toFixed(1) + " s")
        if (d.hz) bits.push(d.hz + " Hz")
        else if (d.mhz) bits.push(d.mhz.toFixed(6) + " MHz")
        if (d.drift) bits.push("drift " + d.drift)
        return bits.join(" · ")
    }
    function hfMenu() {
        var h = st.hf || ({}), list = h.decodes || []
        if (!h.have) {
            dialogs.menu("HF data", "This kit cannot decode these here: " + (h.err || "hfdata.py is not installed (it needs numpy)") + ".", [])
            return
        }
        var body
        if (!h.on) {
            body = "Reads FT8, FT4 or WSPR out of the sound the receiver is already producing, and hands each "
                 + "slot to WSJT-X's own decoder (jt9 or wsprd). The receiver keeps the radio, so you can go on "
                 + "listening to the band while it works - unlike Decoder apps below, which launch WSJT-X in a "
                 + "window of its own and take the radio with it.\n\n"
                 + "Tune single-sideband to one of the mode's calling frequencies first. RECEIVE ONLY: these are "
                 + "two-way modes and this is the listening half; nothing is transmitted."
            if (h.why_not) body += "\n\nAs things stand: " + h.why_not + "."
        } else {
            body = (h.name || "HF") + ", " + (h.slot || 0) + "-second slots."
            body += h.recording ? "  Recording this slot." : "  Next slot in " + (h.next_in || 0) + " s."
            if (h.busy) body += "  " + h.busy + " being decoded."
            if (h.hearing === false) body += "  NO SOUND IS REACHING IT."
            if (h.dial) body += "  On " + h.dial.toFixed(3) + " MHz, which is one of its calling frequencies."
            if (h.why_not) body += "\n\nIt is listening, but: " + h.why_not + "."
            if (h.err) body += "\n\nThe decoder said: " + h.err
            body += "\n\n" + (h.slots || 0) + " slots recorded, " + list.length + " decoded.\n"
            body += list.length ? list.slice(0, 8).map(function (d) { return "  " + d.msg + "   (" + hfWhen(d) + ")" }).join("\n")
                                : "  Nothing yet. A quiet band decodes nothing, which is not a fault."
        }
        var o = [{t: h.on ? "Turn it off" : "Turn it on", fn: function () { hub.act({a: h.on ? "hf_off" : "hf_on", mode: h.mode}) }}]
        ;(h.modes || []).forEach(function (m) {
            if (m.key === h.mode) return
            o.push({t: (m.have ? "Switch to " : "Switch to " + m.name + " — ") + (m.have ? m.name + " — " + m.what : "its decoder is not installed"),
                    fn: m.have ? function () { hub.act({a: "hf_on", mode: m.key}) } : function () {}})
        })
        dialogs.menu("HF data", body, o)
    }

    // Digital television (DVB-S, DVB-S2): amateur TV sent the way satellite television is sent.
    //
    // IT DOES NOT TAKE THE RADIO, unlike HD Radio below: datvrx reads a copy of the receiver's own IQ through
    // digirx's tee, so the waterfall and the sound carry on while it decodes. What it does take is the tuning
    // — the centre has to sit ON the signal rather than beside it — and, if asked to play, the screen.
    function datvMenu() {
        var D = st.datv || ({}), A = D.asked || ({})
        if (!D.have) {
            dialogs.menu("Digital TV", "This kit cannot decode it: "
                         + (D.err || D.why_not || "datvrx is not installed") + ".", [])
            return
        }
        var body
        if (!D.on) {
            body = "Amateur television, sent the way satellite television is sent: DVB-S or DVB-S2, "
                 + "carrying an MPEG transport stream. Repeaters and the QO-100 narrowband transponder "
                 + "use it at low symbol rates, which is what this kit can manage.\n\n"
                 + "IT READS THE RECEIVER'S OWN SIGNAL, so the waterfall keeps working while it decodes — "
                 + "which is what you want while aiming an antenna. The dongle sits dead on the signal "
                 + "rather than beside it for as long as this runs, and goes back after.\n\n"
                 + "YOU MUST GIVE IT THE SYMBOL RATE. Nothing in the signal announces it. With DVB-S you "
                 + "must give the code rate too; DVB-S2 carries its own and will tell you what it found.\n\n"
                 + "Measured on this kit: about a third of one core at 333 kS/s even on a weak signal, so "
                 + "it keeps up comfortably. A lock takes a few seconds — DVB-S2 deliberately hunts.\n\n"
                 + "THE PICTURE ARRIVES TWO WAYS. This strip shows a still a second, which is what you want "
                 + "while aiming — small, beside the waterfall, and enough to tell a picture from noise. "
                 + "Watching it in motion is a separate choice, and it takes the whole screen.\n\n"
                 + "The stream is also written to a file. Receive only."
            if (D.why_not) body += "\n\nAs things stand: " + D.why_not + "."
        } else {
            body = (D.lock ? "Locked" : (D.nothing ? "Nothing is coming through"
                                                   : "Looking for the signal…")) + "\n"
            body += "\n" + (D.quality || "") + "\n"
            body += "\nStandard: " + (D.standard || "").toUpperCase()
                  + "\nSymbol rate: " + fmtSym(D.symrate)
            if (D.fec) body += "\nCode rate: " + D.fec + "  (from " + (D.fec_from || "?") + ")"
            if (D.modulation) body += "\nModulation: " + D.modulation
            if (D.frames) body += "\nFrames: " + D.frames
            if (D.cnr !== undefined && D.cnr !== null) body += "\nCarrier to noise: " + D.cnr.toFixed(1) + " dB"
            body += "\n\nPackets: " + (D.packets || 0)
            if (D.badsync) body += "   bad sync: " + D.badsync
            if (D.warmup) body += "   dropped while the scrambler settled: " + D.warmup
            if (D.bitrate) body += "\nStream: " + (D.bitrate / 1e6).toFixed(2) + " Mbit/s"
            if (D.ts_path) body += "\nWritten to: " + D.ts_path
            if (D.resample) body += "\nResampling " + D.resample[0].toFixed(2)
                                 + ":1 with " + D.resample[1] + " taps"
            if (D.playing) {
                body += "\n\nPlaying full screen in " + (D.player || "a player")
                      + ". Press q in that window to close it, or use the button below. "
                      + "The decode carries on either way."
                // A player that cannot keep up is worth saying, because the
                // alternative is a person watching it stutter and blaming the
                // signal. The stream is dropped for the PLAYER only: the
                // packet count, the file and the still are unaffected.
                if (D.player_dropped)
                    body += "\n\nIt is behind: " + Math.round(D.player_dropped / 1024)
                          + " kB has been dropped on the way to it. The decode is not affected."
            } else if (D.lock) {
                body += "\n\nIt can be played full screen. It joins the stream in progress, "
                      + "so the picture takes a few seconds to appear."
            }
            if (D.player_err && !D.playing) body += "\n\nThe player said: " + D.player_err
            if (D.err) body += "\n\n" + D.err
        }
        // Each of these carries `fn`, which is what Dialogs calls. With the action under an `a` key instead -
        // the shape the server takes, not the shape the menu takes - every button here does nothing at all,
        // silently: the card draws, the decode runs, and Start, Watch and Stop are dead, because `choose()`
        // closes the dialog whether or not there is anything to call.
        var opts = []
        if (D.on && D.playing) opts.push({t: "Close the picture", fn: function () { hub.act({a: "datv_watch_off"}) }})
        else if (D.on) opts.push({t: "Watch it full screen", fn: function () { hub.act({a: "datv_watch_on"}) }})
        opts.push(D.on ? {t: "Stop decoding", fn: function () { hub.act({a: "datv_off"}) }}
                       : {t: "Start", fn: function () { hub.act({a: "datv_on"}) }})
        dialogs.menu("Digital TV", body, opts)
    }

    function fmtSym(x) {
        if (!x) return "—"
        return x >= 1e6 ? (x / 1e6).toFixed(3).replace(/0+$/, "").replace(/\.$/, "") + " MS/s"
                        : (x / 1e3).toFixed(0) + " kS/s"
    }

    // HD Radio (NRSC-5): the digital sidebands an FM station carries beside its analogue signal.
    //
    // THIS ONE TAKES THE RADIO, which nothing else on this screen does. nrsc5 opens the dongle itself at
    // 1.488 MS/s because HD Radio lives in the RF rather than in the demodulated sound, so the receiver hands
    // over and is put back on the same frequency when this stops. The menu says that before it happens.
    function hdMenu() {
        var D = st.hd || ({}), ps = D.programs || [], h = D.history || []
        if (!D.have) {
            dialogs.menu("HD Radio", "This kit cannot decode it: " + (D.err || D.why_not || "nrsc5 is not installed") + ".", [])
            return
        }
        var body
        if (!D.on) {
            body = "An FM station in the United States can carry digital sidebands beside its analogue signal, "
                 + "and they hold more than RDS does: the station's name and slogan, the title and artist of "
                 + "what is playing, and the EXTRA PROGRAMME STREAMS (HD2, HD3) that the analogue signal does "
                 + "not carry at all.\n\n"
                 + "IT READS THE RECEIVER'S OWN SIGNAL, so the music keeps playing: the same samples feed the "
                 + "analogue sound, RDS and this at once. While it runs the dongle sits dead on the station "
                 + "rather than beside it, which costs about 2 dB of audio level and nothing else.\n\n"
                 + "If that cannot be arranged -- the lean engine is not in use, or this is not wide FM -- it "
                 + "falls back to taking the radio: nrsc5 opens the dongle itself, the sound stops, and the "
                 + "receiver is put back on the same frequency when you turn this off. It will say which.\n\n"
                 + "Measured here: the station name, the stream list and the title all decode on a signal far "
                 + "too weak for the digital audio, so expect the words and not the sound unless the station "
                 + "is strong. Receive only."
            if (D.why_not) body += "\n\nAs things stand: " + D.why_not + "."
        } else {
            body = (D.station ? D.station + (D.slogan ? " — " + D.slogan : "") : "Not locked on yet") + "\n"
            body += D.nothing ? "\nNothing is coming through. On this kit that has meant the signal rather than the decoder.\n"
                              : (D.sync ? "\nLocked" + (D.mer ? ", MER " + D.mer[0].toFixed(1) + " / " + D.mer[1].toFixed(1) + " dB" : "")
                                          + (D.ber !== undefined && D.ber !== null ? ", bit error rate " + D.ber.toFixed(4) : "") + ".\n"
                                        : "\nLooking for the digital sidebands…\n")
            body += D.feed === "tee" ? "\nReading the receiver's own signal: the radio is still playing.\n"
                                     : "\nnrsc5 has the dongle: the radio is silent until you turn this off.\n"
            body += "\n" + (D.audio_detail || D.audio || "") + "\n"
            if (ps.length) {
                body += "\nSTREAMS:\n" + ps.map(function (p) {
                    return "  " + p.number + (p.name ? "  " + p.name : "") + (p.type ? "  (" + p.type + ")" : "")
                         + (p.number === D.program ? "   <- the one being decoded" : "")
                }).join("\n") + "\n"
            }
            if (h.length) {
                // "What the station last said", not "the song": these fields carry promos and show names too.
                body += "\nWHAT IT HAS SAID (the station puts shows and promos in these fields, not only songs):\n"
                body += h.slice(0, 6).map(function (x) {
                    return "  " + x.title + (x.artist ? "  —  " + x.artist : "")
                }).join("\n")
            }
            if (D.err) body += "\n\n" + D.err
        }
        var o = [{t: D.on ? "Turn it off and give the radio back" : "Turn it on (the receiver stops)",
                  fn: function () { hub.act({a: D.on ? "hd_off" : "hd_on"}) }}]
        if (D.on)
            ps.forEach(function (p) {
                if (p.number === D.program) return
                o.push({t: "Decode stream " + p.number + (p.name ? " (" + p.name + ")" : ""),
                        fn: function () { hub.act({a: "hd_on", program: p.number}) }})
            })
        dialogs.menu("HD Radio", body, o)
    }

    // Maritime DSC on VHF channel 70: distress alerts and calling, read off the receiver's own sound.
    // THE THIRD TIME THIS BUG CLASS HAS BITTEN in one day: whatever goes last on an elided one-line strip gets
    // eaten. The weather strip lost "heard once, not confirmed"; the HD panel lost its failed-packet count;
    // here a distress alert lost the TIME, which is the field that says whether the position is minutes or
    // hours old. The lesson is not "reorder again" - it is that a strip line has about 58 characters and
    // anything redundant has to come out. The format name is the first casualty: the header above the line
    // already says it, so `withFormat` is false on the strip and true in the menu, where there is room.
    function dscLine(c, withFormat) {
        if (!c) return ""
        var bits = []
        if (withFormat) bits.push(c.format_name || ("format " + c.format))
        if (c.self_id) bits.push("from " + c.self_id)
        if (c.mmsi) bits.push("to " + c.mmsi)
        if (c.category_name) bits.push(c.category_name)
        if (c.nature_name) bits.push(c.nature_name)
        if (c.position) bits.push(c.position.lat.toFixed(3) + ", " + c.position.lon.toFixed(3))
        if (c.utc) bits.push(c.utc + " UTC")
        if (c.ecc_ok === false) bits.push("CHECK FAILED")
        return bits.join(" · ")
    }
    function dscMenu() {
        var S = st.dsc || ({}), cs = S.calls || []
        if (!S.have) {
            dialogs.menu("DSC", "This kit cannot decode it: " + (S.err || S.why_not || "dscrx.py is not installed") + ".", [])
            return
        }
        var body
        if (!S.on) {
            body = "Digital Selective Calling is how ships and coast stations raise each other, and how a "
                 + "vessel in trouble sends a distress alert: the MMSI identifying her, the nature of the "
                 + "distress, her position and the time. It is read off the receiver's own sound, so it takes "
                 + "nothing away from listening.\n\n"
                 + "Turning it on tunes channel 70 (156.525 MHz, narrow FM), which is the calling channel - no "
                 + "voice goes out on it, only these calls. RECEIVE ONLY: there is no transmit side here and "
                 + "there will not be one, because a DSC distress alert sends a rescue service somewhere.\n\n"
                 + "Traffic is sporadic. A quiet watch is the normal state, not a fault."
            if (S.why_not) body += "\n\nAs things stand: " + S.why_not + "."
        } else {
            body = (S.tuned ? "On channel 70." : "NOT on channel 70 - nothing will be heard until it is.")
                 + (S.hearing === false ? "  No sound is reaching it." : "")
            if (S.why_not) body += "\n\n" + S.why_not + "."
            body += "\n\n" + (S.phased || 0) + " phasing sequences seen, " + cs.length
                 + (cs.length === 1 ? " call" : " calls") + " read"
                 + (S.distress ? ", " + S.distress + " OF THEM DISTRESS" : "") + ".\n"
            body += cs.length ? "\n" + cs.slice(0, 6).map(function (c) {
                        return (c.distress ? "  ⚠ " : "  ") + dscLine(c, true)
                    }).join("\n")
                  : "\nNothing heard yet. Channel 70 is quiet most of the time."
            // A failing check is how the module says its one unverified assumption - the DX/RX slot layout -
            // did not hold for that call. Worth surfacing rather than hiding, since it is the open question.
            if (cs.some(function (c) { return c.ecc_ok === false }))
                body += "\n\nA call marked CHECK FAILED did not pass its error-check character. It is shown "
                      + "because it may be the only thing heard of a vessel, but it is not confirmed."
        }
        dialogs.menu("DSC (marine channel 70)", body,
            [{t: S.on ? "Turn the watch off" : "Turn the watch on", fn: function () { hub.act({a: S.on ? "dsc_off" : "dsc_on"}) }}])
    }

    // The decoder apps have windows of their own; this is the door to them, and it only lists what is installed.
    readonly property var appList: [["dw-acars", "ACARS: aircraft text messages on VHF (acarsdec)"],
                                    ["dw-vdl2", "VDL Mode 2: the digital link that replaced most of it (dumpvdl2)"],
                                    ["dw-sonde", "Radiosondes: weather balloons, 400-406 MHz (rs1729)"],
                                    ["dw-qsstv", "SSTV pictures and weather fax (HF)"],
                                    ["dw-fldigi", "RTTY, PSK and the other HF data modes"],
                                    ["dw-wsjtx", "FT8 and the rest of the WSJT modes"],
                                    ["dw-gqrx", "Gqrx, if you want its own receiver"],
                                    ["dw-sdrpp", "SDR++, the same"]]
    function apps() {
        var have = hub.meta && hub.meta.tools ? hub.meta.tools : [], out = []
        appList.forEach(function (a) {
            for (var i = 0; i < have.length; i++)
                if (have[i].id === a[0] || String(have[i].id).toLowerCase() === a[0]) { out.push({id: have[i].id, name: have[i].name || a[0], what: a[1]}); return }
        })
        return out
    }
    function appsMenu() {
        var l = apps()
        if (!l.length) { dialogs.info("Decoder apps", "None of them are installed on this kit. They are ordinary packages (qsstv, fldigi, wsjtx); installing one makes it appear here."); return }
        dialogs.menu("Decoder apps",
            "These run in their own window on the kit’s screen, not in Spectral.\n"
            + "The first three — ACARS, VDL2 and the radiosondes — open the RADIO themselves, so let the receiver go first (Quiet, or Stop on Home). Each one is receive only and prints to its own terminal, saving nothing.\n"
            + "The rest take SOUND rather than the radio: in the app’s audio settings choose PulseAudio/PipeWire and the MONITOR of “Built-in Audio Stereo” — that is whatever the receiver is playing. Keep the receiver running and turned up, tune the station here, and decode there.",
            l.map(function (a) { return {t: a.name + " — " + a.what, fn: function () { hub.act({a: "launch", id: a.id}) }} }))
    }

    // ---------------------------------------------------------------- recordings
    function loadRecs() { hub.get("/api/recs", function (r) { if (r && r.items) listen.recs = r }) }
    Timer { interval: 3000; repeat: true; running: listen.visible && listen.listening && listen.tab === "rec" && hub.awake; triggeredOnStart: true; onTriggered: listen.loadRecs() }
    function recLabel(r) {                       // 20261117_062208_162.55MHz_NFM.wav -> 11/17 06:22 · 162.55 MHz NFM
        var m = r.name.match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})\d{2}_([0-9.]+)(MHz|kHz)_([A-Z]+)\.wav$/)
        if (m) return m[2] + "/" + m[3] + " " + m[4] + ":" + m[5] + " · " + m[6] + " " + m[7] + " " + m[8]
        var q = r.name.match(/^baseband_(\d+)Hz_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})/)
        if (q) return q[3] + "/" + q[4] + " " + q[5] + ":" + q[6] + " · IQ around " + fmtHz(+q[1]) + " MHz"
        return r.name
    }
    function recMenu(i) {
        var R = recs, r = R && R.items ? R.items[i] : null, L = rx || {}
        if (!r) return
        var o = [], name = r.name, then = function () { loadRecs() }
        var open = L.srcfile && L.srcfile.name === name
        if (r.kind === "iq") o.push({t: open ? "Back to the SDR" : "Open it in the receiver (tune inside it)",
                                      fn: function () { hub.act(open ? {a: "rx_source"} : {a: "rec_play", name: name}, then) }})
        else if (R.playing === name) o.push({t: "Stop playing", fn: function () { hub.act({a: "rec_stop"}, then) }})
        else o.push({t: "Play it", fn: function () { hub.act({a: "rec_play", name: name}, then) }})
        o.push({t: "Trim the quiet ends off it", fn: function () { listen.trimLook(name, 0, -1) }})
        if (r.kind === "iq") {
            o.push({t: "Read it as a remote…", fn: function () { listen.read("iqread", "rec_remote", name) }})
            o.push({t: "Read it for pagers and signalling…", fn: function () { listen.read("signals", "rec_signals", name) }})
            o.push({t: "Read it for a distress beacon (406 MHz)…", fn: function () { listen.read("epirb", "rec_beacon", name) }})
            o.push({t: "Read it for a TETRA downlink…", fn: function () { listen.read("tetra", "rec_tetra", name) }})
        }
        o.push({t: "Delete", cls: "bad", fn: function () {
            dialogs.confirm("Delete " + recLabel(r) + "?", name + " (" + mbText(r.bytes) + ") is removed from the kit for good.",
                            function () { hub.act({a: "rec_del", name: name}, then) }) }})
        dialogs.menu(recLabel(r), name + " · " + (r.secs !== undefined && r.secs !== null ? mmss(r.secs) : "?") + " · " + mbText(r.bytes), o)
    }

    // ---------------------------------------------------------------- the four readers, and the trim
    // A read runs on the kit and its answer arrives with the state, so the box opens at once and keeps itself up
    // to date until the read finishes. None of them transmits or saves anything: they read a recording that is
    // already here. The words are Readers.qml's, so Remotes' own pagers row shows exactly the same.
    property string readKind: ""                 // "iqread", "signals", "epirb" or "tetra"
    property string readName: ""
    readonly property var readBlock: readKind === "iqread" ? (st.iqread || ({})) : readKind === "signals" ? (st.signals || ({}))
                                   : readKind === "epirb" ? (st.epirb || ({})) : readKind === "tetra" ? (st.tetra || ({})) : ({})
    readonly property var readTitles: ({iqread: "In ", signals: "Pagers and signalling in ", epirb: "Distress beacons in ", tetra: "TETRA in "})
    function read(kind, action, name) {
        listen.readKind = kind
        listen.readName = name
        hub.act({a: action, name: name}, function (r) { if (r && r.ok) { listen.readBox(); readAgain.restart() } })
    }
    Timer { id: readAgain; interval: 700; repeat: true; onTriggered: listen.readBox() }
    function readBody(kind, s) {
        return kind === "iqread" ? Readers.remote(s) : kind === "signals" ? Readers.signalling(s)
             : kind === "epirb" ? Readers.beacon(s) : Readers.tetra(s)
    }
    function readBox() {
        var kind = readKind, s = readBlock, o = []
        if (kind === "") { readAgain.running = false; return }
        if (!s.running) {
            readAgain.running = false
            if (kind === "iqread") {
                var frames = (s.records || []).filter(function (x) { return !!x.bits })
                if (frames.length) o.push({t: "Save one as a capture…", fn: function () { listen.readSave() }})
                var sec = (s.named || []).filter(function (n) { return String(n.model || "") === "Secplus-v1" })
                if (sec.length) o.push({t: "Send the next press of this Security+ remote…", fn: function () { listen.openSecplus({fixed: sec[0].fixed, rolling: sec[0].rolling}) }})
            }
            o.push({t: "Read it again", fn: function () { listen.read(kind, kind === "iqread" ? "rec_remote" : kind === "signals" ? "rec_signals" : kind === "epirb" ? "rec_beacon" : "rec_tetra", s.name || listen.readName) }})
        }
        dialogs.menu((readTitles[kind] || "In ") + (s.name || readName || "the recording"), readBody(kind, s), o)
    }
    function readSave() {
        var s = readBlock, frames = []
        ;(s.records || []).forEach(function (r, i) { if (r.bits) frames.push([i, r]) })
        if (!frames.length) { say("nothing to save", true); return }
        dialogs.menu("Save which one", "It joins the Remotes screen’s own captures, with the recording’s name as its label, and can be replayed or edited by family like any other.",
            frames.map(function (e) { return {t: Readers.remoteLine(e[1]), fn: function () { hub.act({a: "rm_save", src: "file", i: e[0], label: String(s.name || "recording").slice(0, 40)}) }} }))
    }

    // the trim: the kit measures where the energy is, this shows it as an envelope and writes a shorter copy
    // beside the original. The original is never touched and nothing is deleted.
    readonly property var trimOver: [4, 6, 10, 16, 24]
    readonly property var trimPad: [0, 250, 500, 1000]
    function trimLook(name, over, pad) {
        var q = "/api/iqlook?name=" + encodeURIComponent(name) + (over ? "&over=" + over : "") + (pad >= 0 ? "&pad=" + pad : "")
        hub.get(q, function (r) {
            if (!r || !r.ok) { listen.say((r && r.err) || "that recording could not be measured", true); return }
            listen.trimBox(r) })
    }
    function trimBox(r) {
        var head = (r.kind === "iq" ? "IQ" : "Sound") + " · " + r.secs + " s · " + mbText(r.bytes)
        var d = Readers.spark(r, 60) + "\n" + head + ". Floor " + r.floor + " dB, loudest " + r.peak + " dB; a slice counts as signal at +" + r.over + " dB over the floor, with " + r.pad_ms + " ms either side."
        if (r.sampled) d += " The file is large, so each slice was measured from a sample of its start."
        d += r.all_quiet ? " Nothing stands out of this one, so there is nothing to keep."
                         : " The signal runs " + r.t0 + " s to " + r.t1 + " s: keeping it gives " + r.keep_secs + " s (" + mbText(r.keep_bytes) + "), saving " + mbText(r.saves_bytes) + ". The copy is written beside it and this recording is kept as it is."
        var o = []
        if (!r.all_quiet) o.push({t: "Write the trimmed copy (" + r.keep_secs + " s, " + mbText(r.keep_bytes) + ")",
                                  fn: function () { hub.act({a: "rec_trim", name: r.name, t0: r.t0, t1: r.t1}, function () { listen.loadRecs() }) }})
        trimOver.forEach(function (v) { o.push({t: "Signal is +" + v + " dB over the floor", cls: v === Math.round(r.over) ? "cur" : "", fn: function () { listen.trimLook(r.name, v, r.pad_ms) }}) })
        trimPad.forEach(function (v) { o.push({t: "Keep " + (v ? v + " ms" : "nothing") + " either side", cls: v === r.pad_ms ? "cur" : "", fn: function () { listen.trimLook(r.name, r.over, v) }}) })
        dialogs.menu("Trim the quiet ends", d, o)
    }

    // ---------------------------------------------------------------- remote control and the sound stream
    function remoteCur() {                       // the value just asked for, until the receiver confirms it
        var live = ((rx || {}).remote || {}).rig || "off"
        if (remoteWant && Date.now() - remoteWant.t < 2500 && remoteWant.v !== live) return remoteWant.v
        return live
    }
    function remote(how) {
        if (how === remoteCur()) return
        var go = function () { listen.remoteWant = {v: how, t: Date.now()}; hub.lcmd({cmd: "remote", how: how}) }
        if (how === "net") dialogs.confirm("Let the network tune this radio?", "Anyone on the network the kit is on can then tune the receiver and change its mode, with no password "
            + "(Gqrx works the same way). It only listens; nothing can transmit. It switches off when the receiver stops.", go)
        else go()
    }
    function remoteMenu() {
        var cur = remoteCur()
        dialogs.menu("Remote control", "Gqrx's remote commands on port 7356: tune, mode, squelch, volume, recording.", [
            {t: "Off", cls: cur === "off" ? "cur" : "", fn: function () { remote("off") }},
            {t: "This kit only (127.0.0.1)", cls: cur === "local" ? "cur" : "", fn: function () { remote("local") }},
            {t: "The network (anyone on it can tune)", cls: cur === "net" ? "cur" : "", fn: function () { remote("net") }}])
    }
    function streamAsk() {
        var cur = (rx.remote || {}).stream
        dialogs.prompt("Send the sound to", "host:port of the computer that plays it (UDP, 48 kHz, 16-bit mono, as Gqrx sends). Empty stops it.", cur || "127.0.0.1:7355",
                       function (v) { hub.lcmd({cmd: "stream", dest: v.trim() || null}) })
    }

    // ---------------------------------------------------------------- doing things
    function parseFreq(s) {                      // MHz, or kHz with k, or Hz when big: 146.52, 1250k, 7.074m, 162550000
        s = String(s).trim().toLowerCase().replace(",", ".").replace(/\s+/g, "")
        var m = s.match(/^(\d*\.?\d+)(hz|k|khz|m|mhz|g|ghz)?$/)
        if (!m) return null
        var v = parseFloat(m[1]), u = m[2] || ""
        if (u.charAt(0) === "k") return v * 1e3
        if (u.charAt(0) === "m") return v * 1e6
        if (u.charAt(0) === "g") return v * 1e9
        if (u === "hz") return v
        return v < 2000 ? v * 1e6 : v < 2e6 ? v * 1e3 : v
    }
    function typeFreq(first) {
        dialogs.prompt("Tune to", "MHz (146.52), kHz with k (1250k). A tunes; the mode stays " + (modeName[rx.mode] || "") + ".", first || "", function (v) {
            var hz = parseFreq(v)
            if (hz === null || hz < 5e5 || hz > 1766e6) { say("Not a frequency this SDR tunes (0.5 to 1766 MHz): " + v, true); return }
            hub.lcmd({cmd: "tune", f: Math.round(hz)})
        })
    }
    function choose(k) {
        var ch = choices(k), cur = current(k)
        if (!ch.length) return
        dialogs.menu(label(k), "Now: " + value(k), ch.map(function (c) { return {t: c[1], cls: c[0] === cur ? "cur" : "", fn: function () { hub.lcmd({cmd: "set", k: k, v: c[0]}) }} }))
    }
    function adjust(k, d) {
        if (!listening) return
        var L = rx
        if (k === "f") hub.nudge(d * (L.step || 1000))
        else if (k === "group") groupStep(d)
        else if (k === "recau" || k === "reciq") hub.lcmd({cmd: "rec", k: k === "recau" ? "audio" : "iq", on: d > 0}, function () { loadRecs() })
        else if (k === "recskip") hub.lcmd({cmd: "set", k: "recskip", v: d > 0})
        else if (k === "remote") { var order = ["off", "local", "net"]; remote(order[Math.max(0, Math.min(2, order.indexOf(remoteCur()) + d))]) }
        else if (k === "stream") { if (d < 0) hub.lcmd({cmd: "stream", dest: null}); else streamAsk() }
        else if (k === "scan") hub.lcmd({cmd: "scan", on: d > 0})
        else if (k === "src") return
        else hub.lcmd({cmd: "adj", k: k, d: d})
    }
    function press(k) {                          // A on a row
        var L = rx
        if (k === "f") hub.lcmd({cmd: "snap"})
        else if (k === "scan") hub.lcmd({cmd: "scan"})
        else if (k === "group") pickGroup()
        else if (k === "recau" || k === "reciq") hub.lcmd({cmd: "rec", k: k === "recau" ? "audio" : "iq"}, function () { loadRecs() })
        else if (k === "recskip") hub.lcmd({cmd: "set", k: "recskip", v: !(L.rec || {}).skip})
        else if (k === "src") hub.act({a: "rx_source"})
        else if (k === "remote") remoteMenu()
        else if (k === "stream") streamAsk()
        else if (k === "fox") foxMenu()
        else if (k === "cw") cwMenu()
        else if (k === "scope") scopeMenu()
        else if (k === "vor") vorMenu()
        else if (k === "wx") wxMenu()
        else if (k === "hf") hfMenu()
        else if (k === "hd") hdMenu()
        else if (k === "datv") datvMenu()
        else if (k === "dsc") dscMenu()
        else if (k === "apps") appsMenu()
        else choose(k)
    }
    function pressItem(i) {
        if (tab === "lists") { if (i === rx.i) itemMenu(i); else hub.lcmd({cmd: "go", i: i}) }
        else if (tab === "rec") recMenu(i)
    }
    function pressButton(i) { if (i === 0) addFav(); else if (i === 1) hub.lcmd({cmd: "scan"}); else groupMenu() }
    function setTab(t, into) {
        tab = t
        zone = into ? "rows" : "tabs"; sel = into ? 0 : tabIndex(t)
        if (t === "lists") hub.reloadFavs()
        if (t === "rec") loadRecs()
        if (t === "set" && listening) hub.lcmd({cmd: "devs"})
    }
    function tabIndex(t) { for (var i = 0; i < tabs.length; i++) if (tabs[i][0] === t) return i; return 0 }
    function help() {
        dialogs.info("Listen: keys", "Digits type a frequency (MHz; 1250k for kHz). M mode, B or [ ] bandwidth, - + volume, Q squelch, G gain, Z zoom, "
            + "S scan, F or * adds a favorite, L locks a channel out of the scan, N snaps onto a signal, R records what you hear, PageUp/PageDown step the list, Tab the next tab. "
            + "D-pad: ▲▼ rows, ◀▶ change, A lists the choices (on a channel: tune it, A again to edit).")
    }
    function start() { asked = Date.now(); hub.act({a: "listen"}) }

    readonly property var keys: {
        if (!listening) return [["A", "start"], ["B", "back"], ["Y", "stop radio"]]
        if (zone === "tabs") return [["◀▶", "tab"], ["A", "into it"], ["B", "back"], ["Y", "stop radio"]]
        if (zone === "btns") return [["◀▶", "button"], ["A", "press"], ["▼", "channels"], ["B", "back"]]
        if (zone === "items") return tab === "lists" ? [["A", sel === rx.i ? "edit" : "tune"], ["▲▼", "channel"], ["◀▶", "other list"], ["F", "★ add"], ["S", "scan"], ["B", "back"]]
                                                     : [["A", "play · delete"], ["▲▼", "recording"], ["R", "record sound"], ["B", "back"]]
        var k = rows[Math.min(sel, rows.length - 1)][0]
        if (k === "f") return [["◀▶", "tune " + hzText(rx.step)], ["A", "snap"], ["0-9", "type MHz"], ["▲▼", "row"], ["B", "back"], ["?", "keys"]]
        if (k === "recau" || k === "reciq") return [["A", "start / stop"], ["▲▼", "row"], ["R", "record sound"], ["B", "back"]]
        return [["◀▶", "change"], ["A", "choices"], ["▲▼", "row"], ["B", "back"], ["?", "keys"]]
    }

    function key(name, text) {
        if (!listening) {
            if (name === "a") start()
            else if (name === "b" || name === "back") back()
            else if (name === "y") hub.act({a: "quiet"})
            return
        }
        if (name === "text") {
            if (/^[0-9.]$/.test(text)) { typeFreq(text); return }
            var lk = text.toLowerCase(), sh = text !== lk ? -1 : 1
            if (lk === "m") hub.lcmd({cmd: "adj", k: "mode", d: sh})
            else if (lk === "b") hub.lcmd({cmd: "adj", k: "bw", d: sh})
            else if (text === "[") hub.lcmd({cmd: "adj", k: "bw", d: -1})
            else if (text === "]") hub.lcmd({cmd: "adj", k: "bw", d: 1})
            else if (text === "-") hub.lcmd({cmd: "adj", k: "vol", d: -1})
            else if (text === "=" || text === "+") hub.lcmd({cmd: "adj", k: "vol", d: 1})
            else if (lk === "s") hub.lcmd({cmd: "scan"})
            else if (lk === "f" || text === "*") addFav()
            else if (lk === "l") hub.lcmd({cmd: "lock"})
            else if (lk === "n") hub.lcmd({cmd: "snap"})
            else if (lk === "z") hub.lcmd({cmd: "adj", k: "zoom", d: sh})
            else if (lk === "g") hub.lcmd({cmd: "adj", k: "gain", d: sh})
            else if (lk === "q") hub.lcmd({cmd: "adj", k: "sql", d: sh})
            else if (lk === "t") typeFreq("")
            else if (lk === "r") hub.lcmd({cmd: "rec", k: "audio"}, function () { loadRecs() })
            else if (text === "?") help()
            return
        }
        if (name === "tab") { var n = tabs.length, at = tabIndex(tab); setTab(tabs[(at + (text === "back" ? n - 1 : 1)) % n][0], true); return }
        if (name === "pgdn") { hub.lcmd({cmd: "next", d: 1}); return }
        if (name === "pgup") { hub.lcmd({cmd: "next", d: -1}); return }
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        var dx = name === "left" ? -1 : name === "right" ? 1 : 0, dy = name === "up" ? -1 : name === "down" ? 1 : 0
        if (zone === "tabs") {
            if (dx) setTab(tabs[Math.max(0, Math.min(tabs.length - 1, tabIndex(tab) + dx))][0], false)
            else if (dy > 0 || name === "a") { zone = "rows"; sel = 0 }
        } else if (zone === "rows") {
            var k = rows[Math.min(sel, rows.length - 1)][0]
            if (dx) adjust(k, dx)
            else if (dy < 0) { if (sel > 0) sel--; else { zone = "tabs"; sel = tabIndex(tab) } }
            else if (dy > 0) {
                if (sel < rows.length - 1) sel++
                else if (tab === "lists") { zone = "btns"; sel = 0 }
                else if (tab === "rec" && itemCount > 0) { zone = "items"; sel = 0 }
            }
            else if (name === "a") press(k)
        } else if (zone === "btns") {
            if (dx) sel = Math.max(0, Math.min(2, sel + dx))
            else if (dy < 0) { zone = "rows"; sel = rows.length - 1 }
            else if (dy > 0 && itemCount > 0) { zone = "items"; sel = Math.min(itemCount - 1, startItem()) }
            else if (name === "a") pressButton(sel)
        } else {
            if (dx && tab === "lists") groupStep(dx)
            else if (dy < 0) { if (sel > 0) sel--; else if (tab === "lists") { zone = "btns"; sel = 0 } else { zone = "rows"; sel = rows.length - 1 } }
            else if (dy > 0) sel = Math.min(itemCount - 1, sel + 1)
            else if (name === "a") pressItem(sel)
        }
    }
    onItemCountChanged: if (zone === "items") { if (itemCount === 0) { zone = "rows"; sel = rows.length - 1 } else if (sel >= itemCount) sel = itemCount - 1 }
    onRowsChanged: if (zone === "rows" && sel >= rows.length) sel = rows.length - 1
    onListeningChanged: if (!listening) { wf.clear(); zone = "rows"; sel = 0; tab = "tune" }

    // ================================================================ not listening: one button
    Rectangle {
        id: waitBox
        visible: !listen.listening
        anchors.centerIn: parent
        width: Theme.px(440); height: Theme.px(170); radius: Theme.px(5)
        color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        readonly property string busy: listen.mode !== "idle" && listen.mode !== "listen" ? listen.mode : ""
        readonly property bool stopped: listen.mode === "listen" && listen.rx !== null && !!listen.rx.err
        readonly property bool starting: !stopped && busy === "" && (listen.mode === "listen" || (Date.now() - listen.asked < 25000 && listen.st !== null))
        Column {
            anchors.centerIn: parent
            spacing: Theme.px(10)
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.lead; bold: true; letterSpacing: 1.5 * Theme.u }
                text: (!hub.online ? "The radio server is not running" : waitBox.stopped ? "The receiver stopped"
                    : waitBox.busy !== "" ? "The SDR is busy: " + (listen.busyName[waitBox.busy] || waitBox.busy)
                    : waitBox.starting ? "Starting the receiver…" : "The receiver is off").toUpperCase()
            }
            Text {
                width: Theme.px(390); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.body }
                text: !hub.online ? "Open Spectral first: this window is a second face on its radio server."
                    : waitBox.stopped ? listen.rx.err
                    : waitBox.busy !== "" ? "A stops it and starts listening."
                    : waitBox.starting ? "It opens where you left it. GNU Radio takes a few seconds to load." : "A starts it where you left it."
            }
            Rectangle {
                width: Theme.px(220); height: Theme.px(34); radius: Theme.px(5); anchors.horizontalCenter: parent.horizontalCenter
                color: Theme.panel2; border.width: Theme.px(2); border.color: Theme.amber
                Text {
                    anchors.centerIn: parent; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.lead; bold: true; letterSpacing: 1 * Theme.u }
                    text: (waitBox.stopped ? "Start again" : waitBox.busy !== "" ? "Stop it and listen" : "Start listening").toUpperCase()
                }
                MouseArea { anchors.fill: parent; onClicked: listen.start() }
            }
        }
    }

    // ================================================================ listening: the tabs and their pane
    Item {
        id: side
        visible: listen.listening
        x: Theme.px(10); y: Theme.px(8); width: Theme.px(257); height: parent.height - Theme.px(16)
        readonly property int pitch: Theme.px(31) + Theme.px(5)

        Row {
            id: tabBar
            spacing: Theme.px(4)
            Repeater {
                model: listen.tabs
                Rectangle {
                    readonly property bool chosen: listen.tab === modelData[0]
                    readonly property bool current: listen.zone === "tabs" && chosen
                    width: Math.floor((side.width - 3 * tabBar.spacing) * [0.2, 0.28, 0.2, 0.32][index]); height: Theme.px(24); radius: Theme.px(5)
                    color: chosen ? "#0c2424" : Theme.panel2
                    border.width: current ? Theme.px(2) : Theme.hair
                    border.color: current ? Theme.amber : chosen ? Theme.green2 : Theme.line
                    Text { anchors.centerIn: parent; text: modelData[1]; color: parent.chosen ? Theme.green : Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
                    MouseArea { anchors.fill: parent; onClicked: listen.setTab(modelData[0], true) }
                }
            }
        }

        // the rows: all of Tune and Settings (which scrolls), the first rows of Lists and Rec
        Flickable {
            id: rowsView
            y: tabBar.height + Theme.px(6); width: side.width
            height: listen.tab === "tune" || listen.tab === "set" ? side.height - y : rowsCol.height
            contentHeight: rowsCol.height + (note.visible ? note.height + Theme.px(8) : 0)
            clip: true; interactive: false
            contentY: {
                if (contentHeight <= height) return 0
                var at = listen.zone === "rows" ? listen.sel * side.pitch - (height - side.pitch) / 2 : 0
                return Math.round(Math.max(0, Math.min(contentHeight - height, at)))
            }
            Column {
                id: rowsCol
                width: parent.width; spacing: Theme.px(5)
                Repeater {
                    model: listen.rows
                    SetRow {
                        width: rowsCol.width
                        label: modelData[1]; value: listen.value(modelData[0])
                        plain: modelData[0] === "src"
                        current: listen.zone === "rows" && listen.sel === index
                        on: listen.listening && ((modelData[0] === "scan" && !!listen.rx.scan) || (modelData[0] === "recau" && !!(listen.rx.rec || {}).audio)
                                                 || (modelData[0] === "reciq" && !!(listen.rx.rec || {}).iq))
                        onPicked: { listen.zone = "rows"; listen.sel = index }
                        onStep: function (d) { listen.adjust(modelData[0], d) }
                    }
                }
            }
            Text {
                id: note
                visible: listen.tab === "tune" || listen.tab === "set"
                x: Theme.px(4); y: rowsCol.height + Theme.px(6); width: parent.width - Theme.px(8); wrapMode: Text.WordWrap
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: listen.tab === "tune" ? "Type a frequency on the keyboard (MHz, or 1250k). A on Frequency snaps onto the signal."
                    : !listen.listening ? "" : "Source: " + (listen.rx.src || "SDR") + " · centre " + listen.freqText(listen.rx.centre || 0)
                      + (listen.rx.direct ? " · direct sampling (below 24 MHz)" : "") + "\n◀▶ changes, A lists the choices. Antenna power feeds the SDR socket (bias tee); leave it "
                      + "off unless an amplifier needs it. Remote control and the sound stream start off and stop with the receiver."
            }
        }

        // Lists: the three buttons
        Row {
            id: btnBar
            visible: listen.tab === "lists"
            y: rowsView.y + rowsView.height + Theme.px(5); spacing: Theme.px(4)
            Repeater {
                model: ["★ Add", listen.listening && listen.rx.scan ? (listen.rx.holding ? "Hold" : "Scanning") : "Scan", "⋯ List"]
                Rectangle {
                    readonly property bool current: listen.zone === "btns" && listen.sel === index
                    readonly property bool lit: index === 1 && listen.listening && !!listen.rx.scan
                    width: Math.floor((side.width - 2 * btnBar.spacing) / 3); height: Theme.px(26); radius: Theme.px(5)
                    color: lit ? Theme.amber : Theme.panel2
                    border.width: current ? Theme.px(2) : Theme.hair
                    border.color: current ? Theme.amber : index === 0 ? Theme.green2 : Theme.line
                    Text { anchors.centerIn: parent; text: modelData; color: parent.lit ? Theme.onAccent : index === 0 ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                    MouseArea { anchors.fill: parent; onClicked: { listen.zone = "btns"; listen.sel = index; listen.pressButton(index) } }
                }
            }
        }
        Text {
            id: recNote
            visible: listen.tab === "rec"
            x: Theme.px(4); y: rowsView.y + rowsView.height + Theme.px(5); width: side.width - Theme.px(8); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: {
                if (!listen.listening) return ""
                var rec = listen.rx.rec || {}, rate = (listen.rx.srcfile ? listen.rx.srcfile.rate : listen.rx.rate) || 1024000
                var dir = ((listen.recs && listen.recs.dir) || "~/Recordings/Radio").replace(/^\/home\/[^/]+/, "~")
                return (rec.free !== undefined && rec.free !== null ? listen.mbText(rec.free) + " free · " : "") + "IQ takes " + (rate * 4 / 1e6).toFixed(1)
                    + " MB a second. Recordings stay on this kit (" + dir + ")."
            }
        }

        // Lists: the channels; Rec: the recordings
        Rectangle {
            visible: listen.tab === "lists" || listen.tab === "rec"
            y: (listen.tab === "lists" ? btnBar.y + btnBar.height : recNote.y + recNote.height) + Theme.px(5)
            width: side.width; height: side.height - y
            color: "transparent"
            Rectangle { width: parent.width; height: Theme.hair; color: Theme.line }
            Text {
                visible: listen.itemCount === 0
                x: Theme.px(8); y: Theme.px(6); width: parent.width - Theme.px(16); wrapMode: Text.WordWrap
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: listen.tab === "rec" ? (listen.recs ? "No recordings yet. A on \"Sound\" (or R) starts one." : "Loading…")
                    : !listen.groups.length ? "Loading the lists…" : listen.editable(listen.group(listen.groupId)) ? "Empty. ★ Add saves what you are tuned to." : "Nothing here."
            }
            ListView {
                id: items
                y: Theme.hair; width: parent.width; height: parent.height - y
                clip: true; interactive: false
                model: listen.tab === "lists" ? listen.channels : listen.tab === "rec" && listen.recs && listen.recs.items ? listen.recs.items : []
                readonly property int wanted: listen.zone === "items" ? listen.sel : listen.tab === "lists" ? listen.startItem() : 0
                onWantedChanged: positionViewAtIndex(wanted, listen.zone === "items" ? ListView.Contain : ListView.Center)
                onCountChanged: positionViewAtIndex(wanted, ListView.Center)
                delegate: Rectangle {
                    readonly property bool isList: listen.tab === "lists"
                    readonly property bool tuned: isList && listen.listening && listen.rx.i === index
                    readonly property bool playing: !isList && listen.recs && (listen.recs.playing === modelData.name || (listen.playingIq && listen.rx.srcfile.name === modelData.name))
                    readonly property bool current: listen.zone === "items" && listen.sel === index
                    readonly property bool out: isList && listen.locked.indexOf(index) >= 0
                    readonly property var level: isList ? listen.levels[index] : undefined
                    width: items.width; height: Theme.px(23)
                    color: current ? Theme.selBg : tuned ? "#1c1a0c" : "transparent"
                    opacity: out ? 0.5 : 1
                    Rectangle { width: Theme.px(3); height: parent.height; color: current || tuned ? Theme.amber : "transparent" }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: "#0f2530" }
                    Text {
                        id: glyph
                        visible: !isList
                        x: Theme.px(7); anchors.verticalCenter: parent.verticalCenter
                        text: !isList && modelData.kind === "iq" ? "≋" : "♪"; color: "#7ad8ff"; font { family: Theme.sans; pixelSize: Theme.small }
                    }
                    Row {
                        id: tail
                        anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                        spacing: Theme.px(6)
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small }
                            text: isList ? (modelData.n ? (modelData.f < 2e6 ? listen.trimNum(modelData.f / 1000, 1) + "k" : listen.fmtHz(modelData.f)) : "")
                                         : (modelData.secs !== undefined && modelData.secs !== null ? listen.mmss(modelData.secs) : "?")
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: isList ? Theme.px(30) : implicitWidth; horizontalAlignment: Text.AlignRight
                            color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
                            text: isList ? String(modelData.m || "").toUpperCase() : listen.mbText(modelData.bytes)
                        }
                        Rectangle {
                            visible: isList
                            anchors.verticalCenter: parent.verticalCenter
                            width: Theme.px(22); height: Theme.px(9); radius: Theme.px(2); color: Theme.panel3
                            Rectangle {
                                height: parent.height; radius: parent.radius
                                width: level === undefined ? 0 : Math.round(parent.width * Math.max(0, Math.min(40, level)) / 40)
                                color: level !== undefined && listen.listening && level >= Math.max(6, listen.rx.sql || 0) ? Theme.green : Theme.green2
                            }
                        }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        x: isList ? Theme.px(9) : Theme.px(24); width: tail.x - x - Theme.px(6); elide: Text.ElideRight
                        color: tuned ? Theme.amber : playing ? Theme.green : Theme.text
                        font { family: Theme.sans; pixelSize: Theme.body }
                        text: isList ? (modelData.n || listen.freqText(modelData.f)) + (out ? " ⊘" : "") : listen.recLabel(modelData)
                    }
                    MouseArea { anchors.fill: parent; onClicked: { listen.zone = "items"; listen.sel = index; listen.pressItem(index) } }
                }
            }
        }
    }

    // ================================================================ and the dial
    Rectangle {
        id: dial
        visible: listen.listening
        anchors { left: side.right; leftMargin: Theme.px(11); right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Row {
            x: Theme.px(11); y: Theme.px(2); spacing: Theme.px(6)
            Text { id: big; text: listen.freqMain; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.giant; bold: true } }
            Text { text: listen.freqRest; visible: text !== ""; color: Theme.green2; font { family: Theme.mono; pixelSize: Theme.display; bold: true } anchors.baseline: big.baseline }
            Text {
                text: listen.listening ? (listen.curF < 2e6 ? "kHz " : "MHz ") + (listen.modeName[listen.rx.mode] || "") + " " + listen.hzText(listen.rx.bw) : ""
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.body; bold: true } anchors.baseline: big.baseline
            }
        }
        Column {
            anchors { right: parent.right; rightMargin: Theme.px(11); top: parent.top; topMargin: Theme.px(9) }
            spacing: Theme.px(2)
            Text {
                anchors.right: parent.right
                text: !listen.listening || !listen.rx.g ? "" : (listen.rx.g.name || "") + (listen.rx.i !== undefined && listen.rx.i !== null ? " · " + (listen.rx.i + 1) + " of " + listen.rx.g.n : listen.rx.g.n ? " · off the list" : "")
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.body }
            }
            Text {
                anchors.right: parent.right
                text: listen.listening && listen.rx.i !== undefined && listen.rx.i !== null ? (listen.rx.name || listen.freqText(listen.curF)) : ""
                color: Theme.amber; font { family: Theme.sans; pixelSize: Theme.lead }
            }
        }

        // the badges, the meter, the level
        readonly property var badges: {
            if (!listen.listening) return []
            var L = listen.rx, b = [], rec = L.rec || {}, rem = L.remote || {}
            b.push(L.open ? ["OPEN", "hot"] : ["SQUELCHED", ""])
            if (L.scan) b.push([L.holding ? "SCAN · HOLD" : "SCANNING", "amb"])
            if (L.mode === "wfm" && L.set && L.set.stereo) b.push(L.stlock ? ["STEREO", "hot"] : ["STEREO · no pilot", ""])
            if (L.i !== undefined && L.i !== null && listen.locked.indexOf(L.i) >= 0) b.push(["LOCKED OUT", ""])
            if (rec.audio) b.push(["● REC " + listen.mmss(rec.audio.secs), "rec"])
            if (rec.iq) b.push(["● IQ " + listen.mmss(rec.iq.secs), "rec"])
            if (L.srcfile) b.push(["▶ IQ FILE", "amb"])
            if (rem.rig && rem.rig !== "off") b.push(["REMOTE", rem.rig === "net" ? "amb" : ""])
            if (rem.stream) b.push(["STREAM", "amb"])
            if (L.err) b.push([String(L.err), ""])
            return b
        }
        Row {
            id: meterLine
            x: Theme.px(11); y: Theme.px(52); height: Theme.px(18); spacing: Theme.px(6)
            Repeater {
                model: dial.badges
                Rectangle {
                    width: Math.min(badgeText.implicitWidth + Theme.px(12), Theme.px(210)); height: Theme.px(18); radius: Theme.px(4)
                    color: modelData[1] === "hot" ? Theme.green : modelData[1] === "amb" ? Theme.amber : modelData[1] === "rec" ? "#7a1420" : "transparent"
                    border.width: Theme.hair
                    border.color: modelData[1] === "hot" ? Theme.green : modelData[1] === "amb" ? Theme.amber : modelData[1] === "rec" ? Theme.red : Theme.line
                    Text {
                        id: badgeText
                        anchors.centerIn: parent; width: Math.min(implicitWidth, parent.width - Theme.px(8)); elide: Text.ElideRight
                        text: modelData[0]; font { family: Theme.mono; pixelSize: Theme.small }
                        color: modelData[1] === "hot" || modelData[1] === "amb" ? Theme.onAccent : modelData[1] === "rec" ? "#ffffff" : Theme.muted
                    }
                }
            }
        }
        Text {
            id: levelText
            anchors { right: parent.right; rightMargin: Theme.px(11); verticalCenter: meterLine.verticalCenter }
            text: !listen.listening || listen.rx.level === undefined || listen.rx.level === null ? "…" : listen.rx.level.toFixed(1) + " dB"
            color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.body }
        }
        Rectangle {
            id: meter
            anchors { left: meterLine.right; leftMargin: Theme.px(8); right: levelText.left; rightMargin: Theme.px(14); verticalCenter: meterLine.verticalCenter }
            height: Theme.px(12); radius: Theme.px(4); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            readonly property real level: listen.listening && listen.rx.level ? Math.max(0, Math.min(40, listen.rx.level)) : 0
            Rectangle {
                x: Theme.hair; y: Theme.hair; height: parent.height - 2 * Theme.hair; radius: Theme.px(3)
                width: Math.round((parent.width - 2 * Theme.hair) * meter.level / 40)
                gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.green2 } GradientStop { position: 1; color: Theme.green } }
            }
            Rectangle {
                width: Theme.px(2); y: -Theme.px(2); height: parent.height + 2 * Theme.px(2); color: Theme.amber
                x: Math.round((parent.width - Theme.px(2)) * (listen.listening ? Math.max(0, Math.min(40, listen.rx.sql)) : 0) / 40)
            }
        }

        // The strips over the spectrum: the station's own data, and whichever of the sound tools is on. They are
        // in a column so the spectrum and the waterfall give up exactly the room that is in use.
        Column {
        id: strips
        x: Theme.px(10); y: Theme.px(76); width: parent.width - Theme.px(20); spacing: Theme.px(5)

        // A STANDING WEATHER ALERT, above everything else on this screen, because a tornado warning outranks
        // the station name. Only while one is standing: with nothing standing it takes no height at all, so
        // the waterfall is the same size it has always been. The row is the watch's own state, so turning the
        // watch off takes it away.
        Rectangle {
            id: wxBox
            readonly property var w: listen.st.wx || ({})
            readonly property var a: (w.active && w.active.length) ? w.active[0] : null
            readonly property int more: w.active ? Math.max(0, w.active.length - 1) : 0
            readonly property bool bad: a !== null && a.kind === "warning"
            visible: a !== null
            width: parent.width; height: visible ? Theme.px(40) : 0
            radius: Theme.px(5); color: Theme.panel3
            border.width: Theme.hair; border.color: bad ? Theme.red : (a && a.kind === "watch" ? Theme.amber : Theme.line)
            Text {
                id: wxWhat
                x: Theme.px(8); y: Theme.px(3)
                // "heard once" belongs UP HERE, beside the name. It started on the detail line below, last of
                // four things, where the elide ate it - so the screen stated a tornado warning as fact and
                // dropped the one word saying SAME had only sent it once and the three bursts had not agreed.
                // A caveat that can be truncated away is worse than no caveat.
                text: wxBox.a ? ((wxBox.bad ? "⚠ " : "") + (wxBox.a.event_name || wxBox.a.event)
                                 + (wxBox.a.conf === "once" ? " (heard once, not confirmed)" : "")
                                 + (wxBox.more ? "  +" + wxBox.more + " more" : "")) : ""
                color: wxBox.bad ? Theme.red : (wxBox.a && wxBox.a.kind === "watch" ? Theme.amber : Theme.green)
                font { family: Theme.mono; pixelSize: Theme.lead; bold: true }
            }
            Text {
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: wxWhat.baseline }
                text: wxBox.a ? listen.wxWhen(wxBox.a) : ""
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Text {
                x: Theme.px(8); y: Theme.px(22); width: parent.width - Theme.px(16); elide: Text.ElideRight
                text: {
                    var a = wxBox.a
                    if (!a) return ""
                    var bits = [a.org_name || a.org]
                    if (a.states && a.states.length) bits.push(a.states.join(", "))
                    if (a.areas && a.areas.length) bits.push(a.areas.length + (a.areas.length === 1 ? " area" : " areas"))
                    if (a.station) bits.push("from " + a.station)
                    return bits.join(" · ")           // "heard once" is on the line above, where it cannot elide
                }
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
            }
        }

        // the station's own data (WFM with RDS on): there from the start, so the waterfall keeps its size
        Rectangle {
            id: rdsBox
            readonly property var r: listen.listening && listen.rx.rds ? listen.rx.rds : null
            readonly property bool has: r !== null && !!r.pi
            visible: r !== null
            width: parent.width; height: visible ? Theme.px(40) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            opacity: has ? 1 : 0.6
            Text {
                id: rdsPs
                x: Theme.px(8); y: Theme.px(3)
                text: rdsBox.has ? (rdsBox.r.ps || "        ") : "RDS"
                color: Theme.green; font { family: Theme.mono; pixelSize: Theme.lead; bold: true }
            }
            Text {
                id: rdsQ
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: rdsPs.baseline }
                text: rdsBox.r && rdsBox.r.q !== undefined && rdsBox.r.q !== null ? rdsBox.r.q + "%" : ""
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Text {
                anchors { left: rdsPs.right; leftMargin: Theme.px(10); right: rdsQ.left; rightMargin: Theme.px(8); baseline: rdsPs.baseline }
                elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: {
                    var R = rdsBox.r
                    if (!R) return ""
                    if (!rdsBox.has) return R.sync ? "reading the station's data…" : "listening for RDS…"
                    var parts = [R.pname || R.ptyn || "", R.call || "", "PI " + R.pi, R.tp ? "TP" : "", R.ta ? "TA" : "", R.ms || "", R.ct ? "clock " + String(R.ct).slice(11) : "",
                                 R.af && R.af.length ? "also on " + R.af.slice(0, 4).join(", ") : ""]
                    return parts.filter(function (x) { return !!x }).join(" · ")
                }
            }
            Text {
                x: Theme.px(8); y: Theme.px(22); width: parent.width - Theme.px(16); elide: Text.ElideRight
                text: rdsBox.has ? (rdsBox.r.rt || "") : ""; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
            }
        }


        // Fox hunt: the level as a direction finder - a big reading, a peak hold, and warmer or colder
        Rectangle {
            visible: listen.foxOn && listen.listening
            width: parent.width; height: visible ? Theme.px(46) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            Text {
                id: foxBig
                x: Theme.px(8); y: Theme.px(4)
                text: listen.foxLevel.toFixed(1) + " dB"; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.big; bold: true }
            }
            Text {
                anchors { left: foxBig.right; leftMargin: Theme.px(10); baseline: foxBig.baseline }
                text: listen.foxTrend
                color: listen.foxTrend === "warmer" ? Theme.green : listen.foxTrend === "colder" ? Theme.red : Theme.muted
                font { family: Theme.sans; pixelSize: Theme.body }
            }
            Text {
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: foxBig.baseline }
                text: "peak " + (listen.foxPeak === null ? "—" : listen.foxPeak.toFixed(1) + " dB")
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Rectangle {
                x: Theme.px(8); y: Theme.px(30); width: parent.width - Theme.px(16); height: Theme.px(8)
                radius: Theme.px(2); color: "#07140f"; border.width: Theme.hair; border.color: Theme.line
                Rectangle {
                    x: Theme.hair; y: Theme.hair; height: parent.height - 2 * Theme.hair; radius: Theme.px(2); color: Theme.green2
                    width: Math.max(0, Math.min(1, listen.foxLevel * 2.5 / 100)) * (parent.width - 2 * Theme.hair)
                }
                Rectangle {
                    visible: listen.foxPeak !== null
                    width: Theme.px(2); height: parent.height; color: Theme.amber
                    x: Math.max(0, Math.min(1, (listen.foxPeak || 0) * 2.5 / 100)) * (parent.width - Theme.px(2))
                }
            }
        }

        // Morse: the note it is listening on, the speed, and what it has read
        Rectangle {
            readonly property var c: listen.st.cw || ({})
            visible: !!c.on
            width: parent.width; height: visible ? Theme.px(48) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            Text {
                id: cwNote
                x: Theme.px(8); y: Theme.px(3)
                text: (parent.c.tone || "—") + " Hz" + (parent.c.fixed ? "" : " auto")
                color: Theme.cyan; font { family: Theme.mono; pixelSize: Theme.body }
            }
            Text {
                id: cwWpm
                anchors { left: cwNote.right; leftMargin: Theme.px(10); baseline: cwNote.baseline }
                text: parent.c.wpm ? parent.c.wpm + " wpm" : "—"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.body }
            }
            Text {
                anchors { left: cwWpm.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8); baseline: cwNote.baseline }
                elide: Text.ElideRight
                text: parent.c.err ? String(parent.c.err)
                    : (parent.c.signal ? "note heard" + (parent.c.snr >= 6 ? " · " + parent.c.snr + " dB over the noise" : "") : "no note")
                      + (parent.c.stream === false ? " · no sound reaching it" : "")
                color: parent.c.err || parent.c.stream === false ? Theme.red : parent.c.signal ? Theme.green : Theme.muted
                font { family: Theme.sans; pixelSize: Theme.small }
            }
            Text {
                x: Theme.px(8); y: Theme.px(24); width: parent.width - Theme.px(16); height: Theme.px(20)
                text: String(parent.c.text || "…").slice(-90); elide: Text.ElideLeft
                color: Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
            }
        }

        // DSC: shown only when a call has been heard. A distress alert is the loudest thing this kit can
        // report, so it sits at the top of the strips in red, above even a weather warning.
        Rectangle {
            id: dscBox
            readonly property var s: listen.st.dsc || ({})
            readonly property var c: (s.calls && s.calls.length) ? s.calls[0] : null
            readonly property bool bad: c !== null && c.distress === true
            visible: c !== null
            width: parent.width; height: visible ? Theme.px(40) : 0
            radius: Theme.px(5); color: Theme.panel3
            border.width: Theme.hair; border.color: bad ? Theme.red : Theme.line
            Text {
                id: dscWhat
                x: Theme.px(8); y: Theme.px(3)
                text: dscBox.c ? ((dscBox.bad ? "⚠ DISTRESS  " : "") + (dscBox.c.format_name || "DSC call")) : ""
                color: dscBox.bad ? Theme.red : Theme.cyan
                font { family: Theme.mono; pixelSize: Theme.body; bold: true }
            }
            Text {
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: dscWhat.baseline }
                text: dscBox.s.distress ? dscBox.s.distress + " distress" : ((dscBox.s.calls || []).length + " heard")
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Text {
                x: Theme.px(8); y: Theme.px(21); width: parent.width - Theme.px(16); elide: Text.ElideRight
                text: listen.dscLine(dscBox.c, false)
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
            }
        }

        // Digital TV: the standard and what the SIGNAL said about itself, the MER you aim by, the counts,
        // a verdict in words, and a still off the stream so the strip shows that a PICTURE is arriving
        // rather than only that bits are.
        Rectangle {
            id: datvBox
            readonly property var d: listen.st.datv || ({})
            // A whole picture, or nothing. The file name changes with each one,
            // so the Image reloads of its own accord and never shows a frame
            // that is still being written.
            readonly property string shot: d.still ? ("file://" + d.still) : ""
            // The third line: what was received, and whether it is being played.
            // Built here because the strip's height depends on whether there is
            // one, and a line placed below a box that did not grow for it is
            // a line nobody sees.
            readonly property string extra: {
                var D = d, bits = []
                var V = D.video
                if (shot !== "" && V) {
                    var f = (V.codec || "").toUpperCase()
                    if (V.width && V.height) f += "  " + V.width + "×" + V.height
                    if (V.fps) f += "  " + V.fps.toFixed(0) + " fps"
                    bits.push(f)
                }
                if (D.playing) bits.push("playing in " + (D.player || "a player"))
                return bits.join("   ·   ")
            }
            visible: !!d.on
            width: parent.width
            // The picture costs the waterfall some height, so it only takes it
            // when there IS a picture -- which is also when a person most wants
            // to look at this strip rather than the spectrum.
            height: visible ? (shot !== "" ? Theme.px(92)
                                           : (extra !== "" ? Theme.px(56) : Theme.px(40))) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair
            border.color: d.lock ? Theme.line : Theme.amber
            Image {
                id: datvShot
                visible: datvBox.shot !== ""
                x: Theme.px(6); y: Theme.px(6)
                height: visible ? Theme.px(80) : 0
                width: visible ? Math.round(height * 4 / 3) : 0
                source: datvBox.shot
                fillMode: Image.PreserveAspectFit
                asynchronous: true          // never block the screen on a decode
                cache: false                // every file is a different picture
                smooth: true
            }
            Rectangle {                     // a frame, so a dark picture still reads as one
                visible: datvShot.visible
                anchors.fill: datvShot
                color: "transparent"
                border.width: Theme.hair; border.color: Theme.line
            }
            Text {
                id: datvName
                x: datvShot.visible ? datvShot.x + datvShot.width + Theme.px(8) : Theme.px(8)
                y: Theme.px(3)
                text: {
                    var D = datvBox.d
                    var st = (D.standard || "").toUpperCase()
                    // The code rate goes here only when the SIGNAL gave it: that is
                    // news. A rate the person typed in is not news and is in the menu.
                    if (D.fec_from === "the signal" && D.fec)
                        return st + "  " + (D.modulation || "") + " " + D.fec
                    return st + "  " + listen.fmtSym(D.symrate)
                }
                color: datvBox.d.lock ? Theme.cyan : Theme.amber
                font { family: Theme.mono; pixelSize: Theme.body; bold: true }
            }
            Text {
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: datvName.baseline }
                // MER is the number a person turns the antenna by, so it gets the
                // right-hand slot; the packet count is below with the verdict.
                //
                // An exact zero without a lock is leansdr's placeholder for "not
                // measured yet", not a reading of zero. The words were fixed for
                // this and the NUMBER was left making the same false claim on the
                // same strip -- a strong carrier showing "0.0 dB" beside "waiting
                // for a reading". Show nothing rather than a measurement nobody took.
                text: {
                    var D = datvBox.d
                    if (D.mer === undefined || D.mer === null) return ""
                    if (D.mer === 0 && !D.lock) return ""
                    return D.mer.toFixed(1) + " dB"
                }
                color: datvBox.d.lock ? Theme.muted : Theme.amber
                font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            // The counts get their OWN item, laid out first and right-aligned, and
            // the verdict elides into whatever is left. Appending them to the
            // sentence looked tidier and meant the elide ate the bitrate -- which
            // this screen's own test caught, having been written for exactly that
            // fault after three other strips were fixed for it.
            Text {
                id: datvCounts
                anchors { right: parent.right; rightMargin: Theme.px(8) }
                y: Theme.px(21)
                text: {
                    var D = datvBox.d, bits = []
                    if (D.packets) bits.push(D.packets + " packets")
                    if (D.bitrate) bits.push((D.bitrate / 1e6).toFixed(2) + " Mbit/s")
                    return bits.join("  ·  ")
                }
                color: Theme.muted
                font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Text {
                x: datvName.x; y: Theme.px(21)
                width: parent.width - x - Theme.px(8) - datvCounts.width
                       - (datvCounts.width > 0 ? Theme.px(10) : 0)
                elide: Text.ElideRight
                text: datvBox.d.quality || ""
                color: datvBox.d.lock ? Theme.green : Theme.amber
                font { family: Theme.sans; pixelSize: Theme.small }
            }
            Text {
                // What was RECEIVED, from ffmpeg's description of the input --
                // not the thumbnail's own format, which is what reporting the
                // last Stream line it prints would have given -- and whether a
                // player has it. Both or either; see datvBox.extra.
                visible: datvBox.extra !== ""
                x: datvName.x; y: Theme.px(39)
                width: parent.width - x - Theme.px(8); elide: Text.ElideRight
                text: datvBox.extra
                color: Theme.cyan; font { family: Theme.mono; pixelSize: Theme.small }
            }
        }

        // HD Radio: the station, whether the audio can decode at this signal, and what it last said. The
        // audio sentence is the point - a decoder that is plainly locked and producing no sound is the
        // confusing case, and it was the MEASURED case on 104.1, so the screen says why rather than implying
        // the decoder is broken.
        Rectangle {
            id: hdBox
            readonly property var d: listen.st.hd || ({})
            visible: !!d.on
            width: parent.width; height: visible ? Theme.px(56) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair
            border.color: d.sync ? Theme.line : Theme.amber
            Text {
                id: hdName
                x: Theme.px(8); y: Theme.px(3)
                text: hdBox.d.station || (hdBox.d.nothing ? "nothing coming through" : "finding the sidebands…")
                color: hdBox.d.station ? Theme.cyan : Theme.amber
                font { family: Theme.mono; pixelSize: Theme.body; bold: true }
            }
            Text {
                id: hdStreams
                anchors { left: hdName.right; leftMargin: Theme.px(10); baseline: hdName.baseline }
                text: {
                    var ps = hdBox.d.programs || []
                    return ps.length ? ps.map(function (p) { return p.name || ("HD" + (p.number + 1)) }).join(" · ") : ""
                }
                color: Theme.green; font { family: Theme.mono; pixelSize: Theme.small }
            }
            Text {
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: hdName.baseline }
                // MER, and which feed. "radio off" is the one thing a listener needs to know at a glance,
                // so it is the word that gets the space when both want it.
                text: {
                    var D = hdBox.d, m = D.mer ? D.mer[0].toFixed(1) + "/" + D.mer[1].toFixed(1) + " dB" : ""
                    if (D.feed !== "tee") return m ? "radio off · " + m : "radio off"
                    return m
                }
                color: hdBox.d.feed === "tee" ? Theme.muted : Theme.amber
                font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Text {
                x: Theme.px(8); y: Theme.px(21); width: parent.width - Theme.px(16); elide: Text.ElideRight
                text: {
                    var D = hdBox.d, out = D.audio || ""
                    // The counts go BESIDE the verdict, not inside it: appended to one long sentence they were
                    // elided off the end and the claim stopped being checkable.
                    if (D.crc) out += "  ·  " + D.crc + " bad packets"
                    return out
                }
                // Amber rather than red: metadata-only is a signal report, not a fault.
                color: (hdBox.d.audio || "").indexOf("strong enough") >= 0 ? Theme.green : Theme.amber
                font { family: Theme.sans; pixelSize: Theme.small }
            }
            Text {
                x: Theme.px(8); y: Theme.px(37); width: parent.width - Theme.px(16); elide: Text.ElideRight
                text: hdBox.d.title ? (hdBox.d.title + (hdBox.d.artist ? "  —  " + hdBox.d.artist : "")) : ""
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small }
            }
        }

        // HF data: the mode, where it is in the slot, and the last few things it read. Three rows because that
        // is what fits beside the waterfall on this panel without taking from it - the rest are in the menu.
        Rectangle {
            id: hfBox
            readonly property var h: listen.st.hf || ({})
            readonly property var list: (h.decodes || []).slice(0, 3)
            visible: !!h.on
            width: parent.width; height: visible ? Theme.px(20 + 16 * 3) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            Text {
                id: hfName
                x: Theme.px(8); y: Theme.px(3)
                text: hfBox.h.name || "HF"
                color: Theme.cyan; font { family: Theme.mono; pixelSize: Theme.body; bold: true }
            }
            Text {
                id: hfWhere
                anchors { left: hfName.right; leftMargin: Theme.px(10); baseline: hfName.baseline }
                // The countdown is the thing worth watching: these modes only decode on their own boundary, so
                // "nothing yet" fifteen seconds in means something different from "nothing yet" two seconds in.
                text: hfBox.h.recording ? "recording" : (hfBox.h.next_in || 0) + " s"
                color: hfBox.h.recording ? Theme.green : Theme.amber
                font { family: Theme.mono; pixelSize: Theme.body }
            }
            Text {
                anchors { left: hfWhere.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8); baseline: hfName.baseline }
                elide: Text.ElideRight
                text: {
                    var h = hfBox.h
                    if (h.err) return String(h.err)
                    if (h.hearing === false) return "no sound reaching it"
                    if (h.busy) return "decoding " + h.busy + (h.busy === 1 ? " slot" : " slots")
                    if (h.why_not) return String(h.why_not)
                    return (h.slots || 0) + " slots · " + ((h.decodes || []).length) + " read"
                }
                color: hfBox.h.err || hfBox.h.hearing === false ? Theme.red
                     : hfBox.h.why_not ? Theme.amber : Theme.muted
                font { family: Theme.sans; pixelSize: Theme.small }
            }
            Column {
                x: Theme.px(8); y: Theme.px(21); width: parent.width - Theme.px(16); spacing: 0
                Repeater {
                    model: hfBox.list
                    Item {
                        width: parent.width; height: Theme.px(16)
                        Text {
                            id: hfMsg
                            width: Math.min(implicitWidth, parent.width * 0.62)
                            elide: Text.ElideRight
                            text: modelData.msg || ""
                            color: modelData.cq ? Theme.green : Theme.text
                            font { family: Theme.mono; pixelSize: Theme.small }
                        }
                        Text {
                            anchors { left: hfMsg.right; leftMargin: Theme.px(8); right: parent.right; baseline: hfMsg.baseline }
                            elide: Text.ElideRight
                            text: listen.hfWhen(modelData)
                            color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
                        }
                    }
                }
            }
        }

        // Sound shape: the level over time, the audio band in bars, or both
        Rectangle {
            visible: listen.scopeOn
            width: parent.width; height: visible ? Theme.px(64) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            Canvas {
                id: scopeCanvas
                anchors { fill: parent; margins: Theme.px(3) }
                visible: parent.visible
                onPaint: {
                    var g = getContext("2d"), w = width, h = height
                    g.clearRect(0, 0, w, h)
                    var d = listen.scopeData || ({}), FLOOR = -70, TOP = 0
                    var yOf = function (v) { return h - (Math.max(FLOOR, Math.min(TOP, v)) - FLOOR) / (TOP - FLOOR) * h }
                    g.strokeStyle = Theme.line; g.lineWidth = 1
                    g.beginPath(); g.moveTo(0, Math.round(yOf(-20)) + 0.5); g.lineTo(w, Math.round(yOf(-20)) + 0.5); g.stroke()
                    var both = listen.scView === "both", half = both ? h / 2 : h
                    if (listen.scView !== "bars") {
                        var env = d.env || []
                        g.strokeStyle = Theme.green; g.lineWidth = 1.2; g.beginPath()
                        for (var i = 0; i < env.length; i++) {
                            var px = env.length > 1 ? i / (env.length - 1) * w : 0
                            var py = both ? yOf(env[i]) / 2 : yOf(env[i])
                            if (i === 0) g.moveTo(px, py); else g.lineTo(px, py)
                        }
                        g.stroke()
                    }
                    if (listen.scView !== "trace") {
                        var bars = d.bars || [], n = bars.length || 1, bw = w / n, top = both ? half : 0, bh = both ? h - half : h
                        for (var k = 0; k < bars.length; k++) {
                            if (bars[k] === null || bars[k] === undefined) continue
                            var frac = (Math.max(FLOOR, Math.min(TOP, bars[k])) - FLOOR) / (TOP - FLOOR)
                            g.fillStyle = k > n * 0.75 ? Theme.amber : Theme.green2
                            g.fillRect(k * bw + 1, top + bh - frac * bh, Math.max(1, bw - 2), frac * bh)
                        }
                    }
                }
            }
            Text {
                visible: !listen.scopeData || (!(listen.scopeData.env || []).length && !(listen.scopeData.bars || []).length)
                x: Theme.px(8); y: Theme.px(4); text: "waiting for sound"; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
            }
        }

        // VOR: the radial from the station, and what it is reading it from
        Rectangle {
            readonly property var v: listen.st.vor || ({})
            readonly property var warn: {
                var L = listen.rx || ({}), w = []
                if (!listen.listening) return w
                var band = v.band || [108, 117.95], mhz = L.f ? L.f / 1e6 : null
                if (mhz !== null && (mhz < band[0] || mhz > band[1])) w.push("tuned outside 108–118 MHz")
                if (L.mode && L.mode !== "am") w.push("not in AM")
                if (listen.has(L.bw) && L.bw < 20000) w.push("filter is " + Math.round(L.bw / 1000) + " kHz: widen it past 22")
                return w
            }
            visible: !!v.on
            width: parent.width; height: visible ? Theme.px(46) : 0
            radius: Theme.px(5); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line
            Text {
                id: vorBig
                x: Theme.px(8); y: Theme.px(3)
                text: listen.has(parent.v.radial) ? parent.v.radial.toFixed(1) + "° radial" : "— radial"
                color: Theme.green; font { family: Theme.mono; pixelSize: Theme.title; bold: true }
            }
            Text {
                anchors { left: vorBig.right; leftMargin: Theme.px(10); baseline: vorBig.baseline }
                text: "to the station " + (listen.has(parent.v.to) ? parent.v.to.toFixed(1) + "°" : "—")
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            }
            Text {
                anchors { right: parent.right; rightMargin: Theme.px(8); baseline: vorBig.baseline }
                text: listen.has(parent.v.spread) ? "steady to ±" + parent.v.spread.toFixed(1) + "°"
                    : (parent.v.readings || 0) + " reading" + ((parent.v.readings || 0) === 1 ? "" : "s")
                color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
            }
            Text {
                x: Theme.px(8); y: Theme.px(26); width: parent.width - Theme.px(16); elide: Text.ElideRight
                text: {
                    var v = parent.v, parts = []
                    if (v.ident) parts.push("ident " + v.ident)
                    parts.push("reference " + (listen.has(v.ref_dev_hz) ? v.ref_dev_hz.toFixed(0) + " Hz" : "—"))
                    parts.push("variable " + (listen.has(v.var_db) ? v.var_db.toFixed(0) + " dB" : "—"))
                    parts.push((v.block_secs || 1) + " s a reading")
                    if (v.err) parts.push(String(v.err))
                    if (parent.warn.length) parts.push(parent.warn.join("; "))
                    return parts.join(" · ")
                }
                color: parent.v.err || parent.warn.length ? Theme.red : Theme.muted
                font { family: Theme.sans; pixelSize: Theme.small }
            }
        }
        }

        Rectangle {
            x: Theme.px(10); width: parent.width - Theme.px(20)
            y: strips.y + strips.height + (strips.height > 0 ? Theme.px(5) : 0); height: parent.height - y - Theme.px(10)
            radius: Theme.px(4); color: "#020604"; border.width: Theme.hair; border.color: Theme.line
            Waterfall {
                id: wf
                anchors { fill: parent; margins: Theme.hair }
                server: hub
                unit: Theme.u
                ramp: prefs.palette
                receiver: listen.listening ? listen.rx : ({})
                channels: listen.channels
                onTuneTo: function (hz) { hub.lcmd({cmd: "nudge", to: hz}) }
                onStepBy: function (steps) { if (listen.listening) hub.nudge(steps * (listen.rx.step || 1000)) }
            }
        }
    }
}
