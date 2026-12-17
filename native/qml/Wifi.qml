// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Wi-Fi: monitor mode and the sniffers (lab only: the practice range and our own networks). The sniffers run as
// root in a program of their own (digi-sniff: airodump-ng, tcpdump or Kismet), which only listens and notes each
// start and stop in the kit's journal. This screen starts them after a yes/no box (it opens on Cancel), steers
// the Wi-Fi sniffer (channels, view, saving) and shows what it hears.
// The Audit rows transmit (deauth, handshake capture, Wifite, mdk4 deauth, beacon flood): lab / permission only.
// Each one picks its target from the Wi-Fi scan (the beacon flood takes a typed name instead) and then its length,
// and that length choice IS the confirm to transmit, as on the page. Stop ends a run at once.
// The job vault's passphrase is typed into a box that shows dots (`Dialogs.secret`): it goes to the kit's vault
// tool through the kit's own server and is kept nowhere. This window never stores or shows it.
Item {
    id: wifi
    property var st: ({})
    property var dialogs: null
    property bool live: false
    signal back()
    signal say(string message, bool bad)
    signal openView(string name)

    readonly property var s: st.sniff || ({})
    readonly property var w: (st.kit && st.kit.wifi) || ({})
    readonly property var wd: st.wd || ({})
    readonly property var wa: st.wa || ({})
    readonly property bool none: hub.meta.sniff === false
    readonly property string mode: s.running ? String(s.mode) : s.kismet ? "kismet" : ""
    property var heard: null                      // /api/sniff: what the sniffer has heard
    property double dataT: 0
    property bool busy: false
    property int view: 0
    property string linkPick: ""
    property string asked: ""
    property double msgT: 0
    property string zone: "rows"                 // "rows", "list" or "detail"
    property string rowId: "sniff"
    property int sel: 0
    property string selKey: ""
    readonly property string last: mode === "" && heard ? String(heard.mode) : ""
    readonly property string shows: mode === "wifi" || mode === "net" ? mode : mode === "kismet" ? "" : last

    readonly property var views: [["aps", "signal", "networks · signal"], ["aps", "name", "networks · name"], ["aps", "channel", "networks · channel"],
                                  ["aps", "clients", "networks · most clients"], ["clients", "signal", "clients · signal"], ["clients", "network", "clients · network"]]
    readonly property var bands: ({abg: "2.4 and 5 GHz", bg: "2.4 GHz", a: "5 GHz"})
    readonly property var waLabel: ({deauth: "Deauth", handshake: "Handshake capture", wifite: "Wifite", mdk4_deauth: "mdk4 deauth", mdk4_beacon: "Beacon flood"})
    readonly property var waRows: [["deauth", "Deauth"], ["handshake", "Handshake capture"], ["wifite", "Wifite"], ["mdk4_deauth", "mdk4 deauth"], ["mdk4_beacon", "Beacon flood"]]
    readonly property var waDur: [["1 min", 60], ["2 min", 120], ["5 min", 300], ["until I stop", 900]]
    function has(v) { return v !== undefined && v !== null }
    function two(n) { return (n < 10 ? "0" : "") + n }
    function nfmt(n) { return String(Math.round(n || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function dur(x) { x = Math.max(0, Math.round(x || 0)); var h = Math.floor(x / 3600), m = Math.floor(x / 60) % 60, c = x % 60; return (h ? h + ":" + two(m) : m) + ":" + two(c) }
    function mb(b) { b = b || 0; return b >= 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.max(0, Math.round(b / 1024)) + " kB" }
    function kb(b) { b = b || 0; return b < 1024 ? b + "B" : b < 1048576 ? Math.round(b / 1024) + "k" : (b / 1048576).toFixed(1) + "M" }
    function dbm(p) { return !has(p) || p === -1 ? "—" : String(p) }
    function ago(x) { if (!has(x) || isNaN(x)) return ""; x = Math.max(0, x); return x < 2 ? "now" : x < 90 ? Math.round(x) + " s" : x < 5400 ? Math.round(x / 60) + " min" : Math.round(x / 3600) + " h" }
    function agoText(x) { var t = ago(x); return !t ? "?" : t === "now" ? "now" : t + " ago" }
    function clock(t) { var x = new Date(t * 1000), h = x.getHours(); return (h % 12 || 12) + ":" + two(x.getMinutes()) + (h < 12 ? " AM" : " PM") }
    function plural(n, word) { return (n || 0) + " " + word + (n === 1 ? "" : "s") }
    function chOk(c) { return Math.floor(c) === c && ((c >= 1 && c <= 14) || (c >= 32 && c <= 177)) }
    function fileName(f) { return f ? String(f).split("/").pop() : "" }
    function savedLabel(f) {                     // wifi-20261116-210644-01.cap -> "Wi-Fi 9:06 PM"
        var m = /^(wifi|net)-\d{8}-(\d\d)(\d\d)\d\d/.exec(f || "")
        if (!m) return f || "nothing saved yet"
        var h = +m[2]
        return (m[1] === "wifi" ? "Wi-Fi " : "capture ") + ((h % 12) || 12) + ":" + m[3] + (h < 12 ? " AM" : " PM")
    }
    function secText(a) {
        var e = String(a.enc || "").trim(), au = String(a.auth || "").trim()
        if (e === "OPN") return au.indexOf("OWE") >= 0 ? "open (OWE)" : "open"
        return (e.replace("WPA2 WPA3", "WPA3/2").replace("WPA WPA2", "WPA2/1") || "?") + (au.indexOf("MGT") >= 0 ? " ent." : "")
    }
    function apFlags(a) {
        var e = String(a.enc || "").trim(), out = []
        if (e === "OPN" && String(a.auth || "").indexOf("OWE") < 0) out.push("open: no password, and what is sent can be read by anyone nearby")
        if (e.indexOf("WEP") >= 0) out.push("WEP: its encryption is broken")
        if (/(^| )WPA( |$)/.test(e)) out.push("WPA version 1 still allowed (old)")
        if (String(a.cipher || "").indexOf("TKIP") >= 0) out.push("TKIP still allowed (an old cipher)")
        if (a.hidden) out.push("hides its name (devices that join still show it)")
        return out
    }
    readonly property var link: {
        var ls = s.links || [], i
        for (i = 0; i < ls.length; i++) if (ls[i].iface === linkPick) return ls[i]
        for (i = 0; i < ls.length; i++) if (ls[i].kind !== "lab") return ls[i]
        return ls.length ? ls[0] : null
    }
    readonly property string runFor: s.running ? "■ " + dur((s.t || 0) - (s.started || 0)) : ""
    readonly property bool starting: !!s.starting && mode === ""

    // ---------------------------------------------------------------- the rows that show now: [id, name, value, kind]  kind: "" | "run" | "hot" | "lab"
    readonly property var rows: {
        var r = [], m = mode
        r.push(["wifi", "Wi-Fi", w.monitor ? (m === "wifi" || m === "kismet" ? "monitor · A gives back" : "MONITOR · A gives back") : String(w.conn || "not connected"), w.monitor ? "hot" : ""])
        if (m === "") r.push(["survey", "Survey", "listen only · A opens", ""])
        r.push(["wardrive", "Survey log", !wd.ok ? "not installed" : wd.on ? "▶ " + dur(wd.secs || 0) + " · " + (wd.placed || 0) + " placed" + (wd.fix ? "" : " · NO FIX") : "A opens", wd.on ? "run" : ""])
        if (m === "") r.push(["radar", "Radar", "A opens", ""])
        if (!none && (m === "" || m === "wifi")) r.push(["sniff", "Wi-Fi sniffer", m === "wifi" ? runFor : starting && asked === "wifi" ? "starting…" : "A ▶", m === "wifi" ? "run" : "lab"])
        if (!none && (m === "" || m === "net")) r.push(["cap", "Packet capture", m === "net" ? runFor : link ? "A ▶" : "not connected", m === "net" ? "run" : "lab"])
        if (!none && m === "" && (s.links || []).length > 1) r.push(["link", "Link", link ? link.label + " · " + link.iface : "", ""])
        if (!none && (m === "" || m === "kismet")) r.push(["kis", "Kismet", m === "kismet" ? "■ on" : starting && asked === "kismet" ? "starting…" : "A ▶", m === "kismet" ? "run" : "lab"])
        if (m === "kismet") r.push(["kpage", "Kismet page", "A opens", ""])
        if (m === "wifi") r.push(["band", "Channels", s.channel ? "ch " + s.channel + " · A sweeps" : String(bands[s.band] || ""), s.channel ? "hot" : ""])
        if (m === "wifi" || last === "wifi") r.push(["view", "View", views[view][2], ""])
        if (m === "wifi" || m === "net") r.push(["save", "Save packets", s.saving ? "ON · " + mb(s.size) + (s.where === "vault" ? " · vault" : " · memory") : "off", s.saving ? "hot" : ""])
        if (!none && m !== "kismet") r.push(["shark", "Wireshark", savedLabel(s.saved), "lab"])
        if (wa.installed) {
            r.push(["sep", "Audit · transmit · lab / permission only", "", "sep"])
            var run = wa.run
            waRows.forEach(function (x) {
                var going = !!(run && run.action === x[0])
                r.push(["wa:" + x[0], x[1], going ? "● " + (run.left || 0) + "s" : run ? "—" : "A ▶", going ? "run" : "lab"])
            })
            if (run) r.push(["wastop", "Stop audit", "● " + (waLabel[run.action] || run.action) + " · " + (run.left || 0) + "s · A stops", "run"])
            var L = wa.last || ({})
            r.push(["wasave", "Save capture", run ? "—" : L.action === "handshake" && /captured/i.test(String(L.result || "")) ? "handshake ready · A ▶" : "A ▶", "lab"])
            r.push(["wavault", "Job vault", s.vault === "open" ? "open · A closes" : s.vault === "closed" ? "closed · A opens" : s.vault === "none" ? "none on this kit" : "", "lab"])
        } else if (wa.run) r.push(["wastop", "Stop audit", "■ " + (waLabel[wa.run.action] || wa.run.action), "run"])
        return r
    }
    readonly property var picks: { var p = []; for (var i = 0; i < rows.length; i++) if (rows[i][3] !== "sep") p.push(i); return p }
    readonly property int rowAt: { for (var i = 0; i < picks.length; i++) if (rows[picks[i]][0] === rowId) return i; return -1 }
    onRowsChanged: if (rowAt < 0) rowId = mode === "net" ? "cap" : mode === "kismet" ? "kis" : none ? "wifi" : "sniff"      // a row that went away hands the highlight to what runs now

    // ---------------------------------------------------------------- the status lines
    readonly property var status: {              // [line 1, line 2, hot, bad]
        var c = s.counts || {}, m = mode, D = heard
        if (!hub.online) return ["Spectral's radio server is not running", "", false, false]
        if (wa.run) return ["▶ " + (waLabel[wa.run.action] || wa.run.action) + " · " + (wa.run.left || 0) + "s left", String(wa.run.note || "transmitting…") + " (started in Spectral's own window)", true, false]
        if (wa.last && wa.last.result && (st.now || 0) - (wa.last.ended || 0) < 20) return [(waLabel[wa.last.action] || wa.last.action) + " — done", String(wa.last.result), false, /error/i.test(String(wa.last.result))]
        if (none) return ["The sniffers are not installed on this kit.", "Monitor mode, the survey and the radar work.", false, false]
        var saving = s.saving ? "saving " + mb(s.size) + " to " + (s.where === "vault" ? "the job vault" : "memory") : "nothing saved"
        if (m === "wifi") return ["WI-FI SNIFFER · " + (s.channel ? "locked on channel " + s.channel : "sweeping " + (bands[s.band] || "")) + " · " + dur(s.t - s.started),
            [plural(c.aps || 0, "network"), plural(c.clients || 0, "client") + " (" + (c.assoc || 0) + " on a network, " + (c.probing || 0) + " searching)", c.open ? c.open + " open" : "", c.hidden ? c.hidden + " hidden" : "", saving]
                .filter(function (x) { return x }).join(" · "), false, false]
        if (m === "net") return ["PACKET CAPTURE on " + (s.iface || "") + " · " + dur(s.t - s.started), [nfmt(s.packets) + " packets", (s.pps || 0) + " a second", saving].join(" · "), false, false]
        if (m === "kismet") return ["KISMET is listening (nothing is logged to disk)", "A on “Kismet page” opens it on the kit. The first visit asks you to make a Kismet login. The Wi-Fi is off its network until it is given back.", false, false]
        if (starting) return ["Starting " + (asked === "kismet" ? "Kismet" : "the Wi-Fi sniffer") + ": monitor mode first…", "The Wi-Fi leaves its network now; Stop gives it back.", false, false]
        var one = w.monitor ? "Monitor mode is on: the Wi-Fi is off its network" : "Wi-Fi: " + (w.conn ? "on " + w.conn : "not connected")
        if (s.err) return [one, "The last sniffer stopped by itself: " + s.err, false, true]
        if (D && D.t) return [one, "Last " + (D.mode === "wifi" ? "Wi-Fi sniffer" : "packet capture") + ", stopped " + clock(D.t) + ": "
            + (D.mode === "wifi" ? plural((D.counts || {}).aps, "network") + ", " + plural((D.counts || {}).clients, "client") : nfmt(D.packets) + " packets") + (D.file ? " · saved " + fileName(D.file) : ""), false, false]
        return [one, "The sniffers are lab only: the practice range and our own networks. They only listen.", false, false]
    }
    onSChanged: {
        if (msgT === 0) msgT = s.msg ? s.msg[0] : Date.now() / 1000 - 1          // the sniffer's own words, once each
        if (s.msg && s.msg[0] > msgT) { msgT = s.msg[0]; if (Date.now() / 1000 - s.msg[0] < 8) say(String(s.msg[1]), false) }
        if (!live) return
        if (s.t && s.t > dataT && !busy) {
            busy = true
            hub.get("/api/sniff?t=" + dataT, function (d) {
                wifi.busy = false
                if (!d || d.mode === undefined) return           // 204: nothing new
                if (!wifi.heard || wifi.heard.started !== d.started || wifi.heard.mode !== d.mode) { wifi.selKey = ""; wifi.sel = 0 }
                wifi.heard = d; wifi.dataT = d.t || 0
            })
        } else if (!s.t && heard) { heard = null; dataT = 0 }
    }

    // ---------------------------------------------------------------- the list: networks or clients, as the View row asks
    readonly property bool listed: mode !== "kismet" && heard !== null && heard.mode === "wifi"
    readonly property var items: {
        if (!listed) return []
        var D = heard, kind = views[view][0], sort = views[view][1]
        var list = (kind === "aps" ? (D.aps || []) : (D.clients || [])).slice()
        function sig(x) { return !wifi.has(x.pwr) || x.pwr === -1 ? -999 : x.pwr }
        function nm(x) { return String((kind === "aps" ? x.essid : x.net) || "￿") }
        var by = {signal: function (a, b) { return sig(b) - sig(a) }, name: function (a, b) { return nm(a).localeCompare(nm(b)) || sig(b) - sig(a) },
                  channel: function (a, b) { return a.ch - b.ch || sig(b) - sig(a) }, clients: function (a, b) { return b.clients - a.clients || sig(b) - sig(a) },
                  network: function (a, b) { return nm(a).localeCompare(nm(b)) || sig(b) - sig(a) }}[sort]
        return list.sort(by).slice(0, 150).map(function (x) {
            if (!x.mac) { var fl = wifi.apFlags(x).length
                return {key: "wa-" + x.bssid, a: wifi.dbm(x.pwr), b: x.essid ? String(x.essid) : "(hidden)", dimName: !x.essid,
                        c: x.ch + " · " + wifi.secText(x) + (x.clients ? " · " + x.clients : "") + (fl ? " ⚑" : ""), flag: fl > 0, old: x.age > 120, lock: !!(D.channel && x.ch === D.channel), ch: x.ch} }
            var who = x.maker && String(x.maker).indexOf("private") !== 0 ? String(x.maker) : String(x.mac)
            return {key: "wc-" + x.mac, a: wifi.dbm(x.pwr), b: who, dimName: false, c: x.bssid ? String(x.net || "(hidden)") : "searching" + ((x.probes || []).length ? " · " + x.probes.length : ""), flag: false, old: x.age > 120, lock: false, ch: -1}
        })
    }
    onItemsChanged: {                            // the selection stays on the same network or client
        var at = -1
        for (var i = 0; i < items.length; i++) if (items[i].key === selKey) at = i
        if (at >= 0) sel = at; else { sel = Math.min(sel, Math.max(0, items.length - 1)); if (zone !== "rows" && items.length) selKey = items[sel].key }
        if (!items.length && zone !== "rows") zone = "rows"
    }
    function find(list, field, v) { for (var i = 0; i < (list || []).length; i++) if (list[i][field] === v) return list[i]; return null }
    readonly property var detail: {              // [[kind, text]]  kind: h3 | h4 | t | small | mono | flag
        var D = heard, o = [], run = mode === "wifi", key = zone === "rows" ? "" : selKey
        if (!listed) return [["h4", "Wi-Fi sniffer"], ["small", "airodump-ng on the monitor interface: the networks around (name, channel, security, signal) and the devices talking to them, on 2.4 and 5 GHz. A on a network locks the sniffer on its channel."],
                             ["h4", "Packet capture"], ["small", "tcpdump on the connected link: packets a second, protocols, services and the busiest addresses. Wireshark opens a saved capture."],
                             ["h4", "Kismet"], ["small", "Kismet with its own page, in a window on this kit. It logs nothing to disk."],
                             ["h4", "Always"], ["small", "Lab only: the practice range and our own networks. They only listen; nothing is sent. Each asks first and is noted in the kit's journal. Nothing is written to disk unless “Save packets” is on: then to the job vault when it is open, otherwise to memory (gone at power off). The Wi-Fi sniffer and Kismet need monitor mode: the Wi-Fi leaves its network while they run."]]
        var a = key.indexOf("wa-") === 0 ? find(D.aps, "bssid", key.slice(3)) : null, c = key.indexOf("wc-") === 0 ? find(D.clients, "mac", key.slice(3)) : null
        if (a) {
            var cl = (D.clients || []).filter(function (x) { return x.bssid === a.bssid })
            o.push(["h3", a.essid ? String(a.essid) : "(hidden name)"], ["mono", String(a.bssid)], ["small", String(a.maker || "maker unknown")], ["h4", "Radio"], ["t", "channel " + a.ch + " · " + a.band + " · signal " + dbm(a.pwr) + " dBm"],
                   ["h4", "Security"], ["t", [a.enc, a.cipher, a.auth].filter(function (x) { return x }).join(" · ") || "not known yet"])
            apFlags(a).forEach(function (f) { o.push(["flag", "⚑ " + f]) })
            o.push(["h4", "Heard"], ["small", nfmt(a.beacons) + " beacons · " + nfmt(a.data) + " data packets · since " + (a.first ? clock(a.first) : "?") + " · last " + agoText(a.age)], ["h4", "Clients (" + cl.length + ")"])
            if (cl.length) cl.slice(0, 24).forEach(function (x) { o.push(["mono", x.mac + " " + wifi.dbm(x.pwr) + " " + (x.maker || "")]) }); else o.push(["small", "none heard"])
            o.push(["h4", "A"], ["small", !run ? "the sniffer is stopped" : D.channel === a.ch ? "sweeps all channels again" : chOk(a.ch) ? "locks the sniffer on channel " + a.ch + ": it then hears this network all the time" : "its channel is not known yet"])
        } else if (c) {
            var ap = c.bssid ? find(D.aps, "bssid", c.bssid) : null
            o.push(["h3", String(c.mac)], ["small", String(c.maker || "maker unknown")], ["h4", "Radio"], ["t", "signal " + dbm(c.pwr) + " dBm · " + nfmt(c.packets) + " packets"],
                   ["small", "since " + (c.first ? clock(c.first) : "?") + " · last " + agoText(c.age)], ["h4", "Network"])
            if (c.bssid) o.push(["t", String(c.net || "(hidden name)")], ["mono", c.bssid + (ap ? " · channel " + ap.ch : "")]); else o.push(["t", "not on a network: searching"])
            o.push(["h4", "Looked for"])
            if ((c.probes || []).length) c.probes.forEach(function (n) { o.push(["t", String(n)]) }); else o.push(["small", "no names heard"])
            o.push(["h4", "A"], ["small", !run ? "the sniffer is stopped" : ap && chOk(ap.ch) ? (D.channel === ap.ch ? "sweeps all channels again" : "locks the sniffer on channel " + ap.ch + ", its network's") : "nothing: it is not on a network that was heard"])
        } else {
            var per = {}, sec = {}, fl = 0
            ;(D.aps || []).forEach(function (x) { if (wifi.chOk(x.ch)) per[x.ch] = (per[x.ch] || 0) + 1; var t = wifi.secText(x); sec[t] = (sec[t] || 0) + 1; if (wifi.apFlags(x).length) fl++ })
            var chs = Object.keys(per).map(Number).sort(function (p, q) { return p - q })
            function line(f) { return chs.filter(f).map(function (ch) { return ch + ": " + per[ch] }).join(" · ") || "none" }
            o.push(["h4", "Channels in use (networks)"], ["small", "2.4 GHz · " + line(function (ch) { return ch <= 14 })], ["small", "5 GHz · " + line(function (ch) { return ch > 14 })], ["h4", "Security"],
                   ["small", Object.keys(sec).sort(function (p, q) { return sec[q] - sec[p] }).map(function (t) { return t + ": " + sec[t] }).join(" · ") || "none"])
            if (fl) o.push(["flag", "⚑ " + plural(fl, "network") + " with a weak point (⚑ in the list)"])
            o.push(["h4", "The list"], ["small", "▶ goes to it; ▶ again to these details. The View row switches between networks and clients and how they are sorted. A on a network locks the sniffer on its channel; A again sweeps."])
        }
        return o
    }

    // ---------------------------------------------------------------- pressing
    readonly property string lab: "Lab only: the practice range and our own networks. "
    readonly property string mon: "Monitor mode comes on, so the Wi-Fi leaves its network: the internet and any remote session over Wi-Fi drop until Stop gives it back. "
    function start(kind) {
        var L = link
        if (s.starting) { say("Still starting: a moment.", false); return }
        if (mode !== "") { say("A sniffer is running: stop it first (one at a time).", true); return }
        function go(o) { wifi.asked = kind; hub.act(o) }
        if (kind === "wifi") dialogs.confirm("Start the Wi-Fi sniffer?", lab + mon + "airodump-ng only listens: the networks around and the devices talking to them, on 2.4 and 5 GHz. Nothing is saved unless “Save packets” is switched on. Noted in the kit's journal.",
                                             function () { go({a: "sniff", mode: "wifi"}) })
        else if (kind === "net") {
            if (!L) { say("Not connected: the packet capture needs a connected Wi-Fi or Ethernet link.", true); return }
            dialogs.confirm("Start a packet capture on " + L.label + " (" + L.iface + ")?", lab + "tcpdump only listens to what this link carries" + (L.kind === "wifi" ? " (on Wi-Fi that is mostly this kit's own traffic and broadcasts)" : "")
                            + ". Counts, protocols and the busiest addresses show here; nothing is saved unless “Save packets” is switched on. Noted in the kit's journal.", function () { go({a: "sniff", mode: "net", iface: L.iface}) })
        } else dialogs.confirm("Start Kismet?", lab + mon + "Kismet only listens and logs nothing to disk. Its page opens in a window on this kit only; the first visit asks you to make a Kismet login.", function () { go({a: "kismet", on: true}) })
    }
    function press(id) {
        var m = mode
        if (id === "wifi") {
            if (m === "wifi" || m === "kismet") hub.act({a: "sniff_stop", back: true})
            else if (w.monitor) hub.act({a: "monitor", on: false})
            else if (m === "net" && /^wl/.test(String(s.iface || ""))) say("The packet capture uses the Wi-Fi: stop it first.", true)
            else dialogs.confirm("Switch Wi-Fi monitor mode on?", "The built-in Wi-Fi leaves its network: the internet and any remote session over Wi-Fi drop until it is switched off again. A USB or phone connection keeps working.",
                                 function () { hub.act({a: "monitor", on: true}) })
        }
        else if (id === "survey") hub.act({a: "launch", id: "dw-wifi-survey"})
        else if (id === "wardrive") openView("wardrive")
        else if (id === "radar") openView("radar")
        else if (id === "sniff") { if (m === "wifi") hub.act({a: "sniff_stop", back: true}); else start("wifi") }
        else if (id === "cap") { if (m === "net") hub.act({a: "sniff_stop"}); else start("net") }
        else if (id === "kis") { if (m === "kismet") hub.act({a: "sniff_stop", back: true}); else start("kismet") }
        else if (id === "kpage") hub.act({a: "kismet_page"})
        else if (id === "link") { var ls = s.links || [], at = -1; for (var i = 0; i < ls.length; i++) if (link && ls[i].iface === link.iface) at = i; if (ls.length) linkPick = ls[(at + 1) % ls.length].iface }
        else if (id === "band") { if (s.channel) hub.act({a: "sniff_cmd", c: {cmd: "channel", ch: null}}); else hub.act({a: "sniff_cmd", c: {cmd: "band", band: {abg: "bg", bg: "a", a: "abg"}[s.band] || "abg"}}) }
        else if (id === "view") { view = (view + 1) % views.length; selKey = ""; sel = 0 }
        else if (id === "save") {
            if (s.saving) { hub.act({a: "sniff_cmd", c: {cmd: "save", on: false}}); return }
            var where = s.vault === "open" ? "the job vault (its sniff folder)" : "memory only: gone at power off" + (s.vault === "closed" ? " (the job vault is closed)" : "")
            dialogs.confirm("Save the packets to a file?", "From now on, to " + where + ". At most 500 MB a file. " + (m === "wifi" ? "The sniffer starts again with saving on (a second's gap). " : "") + "Lab only. Wireshark opens it from here.",
                            function () { hub.act({a: "sniff_cmd", c: {cmd: "save", on: true}}) })
        }
        else if (id === "shark") { var f = s.saved
            dialogs.confirm(f ? "Open " + f + " in Wireshark?" : "Open Wireshark?", "Lab only. Wireshark opens in its own window over this one (the trackball and keyboard work there); close it to come back."
                            + (f ? "" : " Nothing is saved yet: switch “Save packets” on while a sniffer runs."), function () { hub.act({a: "wireshark"}) }) }
        else if (id === "wastop") dialogs.confirm("Stop the audit action?", "Stops transmitting at once and gives the Wi-Fi back.", function () { hub.act({a: "wa_stop", back: true}) })
        else if (id === "wasave") {
            if (s.vault === "closed")            // the vault is shut: its passphrase opens it, then the capture is copied in
                dialogs.secret("Save the capture: job vault passphrase?", "The job vault is closed. Type its passphrase: the vault opens, then the newest handshake capture is copied into it so it survives a restart. The passphrase is kept nowhere.",
                               function (pw) { hub.act({a: "wa_save", pass: pw}) })
            else dialogs.confirm("Save the handshake capture?", "Copies the newest handshake capture from memory into the job vault (its sniff folder), so it survives a restart.", function () { hub.act({a: "wa_save"}) })
        }
        else if (id === "wavault") {
            if (s.vault === "open") dialogs.confirm("Close the job vault?", "Locks its files away until the passphrase is typed again. Close anything that has a file in it open first.", function () { hub.act({a: "vault_close"}) })
            else if (s.vault === "closed") dialogs.secret("Open the job vault?", "Type its passphrase. It goes to the kit's vault tool and is kept nowhere.", function (pw) { hub.act({a: "vault_open", pass: pw}) })
            else say("There is no job vault on this kit.", false)
        }
        else if (id.indexOf("wa:") === 0) waRun(id.slice(3))
    }
    // ---------------------------------------------------------------- the audit actions: these TRANSMIT
    // Each one names its target and then asks how long for, and that length choice is the confirm to transmit:
    // the words say what goes on the air and against what, exactly as the page does. Lab / permission only.
    readonly property var waAPs: {               // the networks from the last or current scan, strongest first
        if (!heard || !heard.aps) return []
        return (heard.aps || []).filter(function (a) { return a.bssid }).slice().sort(function (a, b) {
            function sig(x) { return !wifi.has(x.pwr) || x.pwr === -1 ? -999 : x.pwr }
            return sig(b) - sig(a) })
    }
    function waPickDuration(title, note, go) { dialogs.menu(title, note, waDur.map(function (d) { return {t: d[0], cls: "bad", fn: function () { go(d[1]) }} })) }
    function waRun(action) {
        if (!wa.installed) { say("The Wi-Fi audit tools are not installed.", true); return }
        if (wa.run) { say("An audit action is already running — stop it first.", false); return }
        if (action === "mdk4_beacon") {          // a beacon flood makes up access points: it needs a name, not a scanned target
            dialogs.prompt("Beacon flood — ESSID?", "Fabricates fake access points with this name. Lab / permission only. Monitor mode comes on (the Wi-Fi leaves its network).", "SPECTRAL-TEST", function (v) {
                var essid = String(v || "").trim()
                if (essid === "") { wifi.say("Give an ESSID.", true); return }
                wifi.waPickDuration("Beacon flood “" + essid + "” for…", "Transmits until the time is up or you press Stop.",
                                    function (secs) { hub.act({a: "wa_run", action: action, essid: essid, secs: secs}) }) })
            return
        }
        var aps = waAPs
        if (!aps.length) { say("No networks seen yet — run the Wi-Fi sniffer first, then pick a target.", true); return }
        dialogs.menu("Target for " + waLabel[action], "From the Wi-Fi scan, strongest first. The sniffer stops and this TRANSMITS against the one you pick. Lab / permission only.",
            aps.map(function (a) {
                return {t: (a.essid ? String(a.essid) : "(hidden)") + " · " + a.bssid + " · ch " + a.ch + " · " + wifi.dbm(a.pwr) + " dBm", fn: function () {
                    wifi.waPickDuration(wifi.waLabel[action] + " → " + (a.essid || a.bssid) + " for…", "Transmits against " + a.bssid + ". Monitor mode comes on, the Wi-Fi leaves its network, and Stop ends it.",
                        function (secs) {
                            var o = {a: "wa_run", action: action, bssid: a.bssid, secs: secs}
                            if (a.essid) o.essid = a.essid
                            if (wifi.chOk(a.ch)) o.channel = a.ch
                            hub.act(o) }) }} }))
    }
    function pressItem() {
        var it = items[sel], D = heard
        if (!it) return
        if (mode !== "wifi" || !listed) { say("The Wi-Fi sniffer is stopped: start it to lock on a channel.", false); return }
        var ch = it.ch
        if (it.key.indexOf("wc-") === 0) { var c = find(D.clients, "mac", it.key.slice(3)), ap = c && c.bssid ? find(D.aps, "bssid", c.bssid) : null; ch = ap ? ap.ch : -1 }
        if (!chOk(ch)) { say("No channel to lock on: its network was not heard.", false); return }
        hub.act({a: "sniff_cmd", c: {cmd: "channel", ch: s.channel === ch ? null : ch}})
    }
    readonly property var aWord: ({wifi: mode === "wifi" || mode === "kismet" ? "stop, give the Wi-Fi back" : w.monitor ? "give the Wi-Fi back" : "monitor mode on (asks)", survey: "open the survey", wardrive: "open the survey log", radar: "open the radar",
        sniff: mode === "wifi" ? "stop, give the Wi-Fi back" : "start (asks first)", cap: mode === "net" ? "stop" : "start (asks first)", kis: mode === "kismet" ? "stop, give the Wi-Fi back" : "start (asks first)", kpage: "open its page",
        link: "next link", band: s.channel ? "sweep all channels" : "next band", view: "next view", save: s.saving ? "stop saving" : "save to a file (asks)", shark: "open in Wireshark (asks)", wastop: "stop the run (asks)",
        "wa:deauth": "pick a target from the scan", "wa:handshake": "pick a target from the scan", "wa:wifite": "pick a target from the scan", "wa:mdk4_deauth": "pick a target from the scan",
        "wa:mdk4_beacon": "set an ESSID to flood", wasave: "save to the job vault (asks)", wavault: "open or close it (asks)"})
    readonly property var keys: zone === "rows" ? (shows === "net" ? [["A", aWord[rowId] || "press"], ["▲▼", "move"], ["B", "back"]] : [["A", aWord[rowId] || "press"], ["▲▼", "move"], ["▶", "list"], ["B", "back"]])
        : zone === "list" ? [["A", mode !== "wifi" ? "nothing (stopped)" : items[sel] && items[sel].lock ? "sweep all channels again" : "lock on its channel"], ["▲▼", "move"], ["◀", "rows"], ["▶", "details"], ["B", "back"]]
        : [["▲▼", "scroll"], ["◀", "the list"], ["B", "back"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (zone === "rows") {
            var at = Math.max(0, rowAt)
            if (name === "up") rowId = rows[picks[Math.max(0, at - 1)]][0]
            else if (name === "down") rowId = rows[picks[Math.min(picks.length - 1, at + 1)]][0]
            else if (name === "a") press(rowId)
            else if (name === "right" && shows !== "net") { if (items.length) { zone = "list"; selKey = items[sel].key } else zone = "detail" }
        } else if (zone === "list") {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(items.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(items.length - 1, sel + 8)
            else if (name === "left") { zone = "rows"; return }
            else if (name === "right") { zone = "detail"; return }
            else if (name === "a") { pressItem(); return }
            if (items[sel]) { selKey = items[sel].key; det.contentY = 0 }
        } else {
            if (name === "up" || name === "down") det.scrollBy(name === "down" ? 60 : -60)
            else if (name === "pgup" || name === "pgdn") det.scrollBy(name === "pgdn" ? 220 : -220)
            else if (name === "left") zone = items.length ? "list" : "rows"
        }
    }

    // ================================================================ the rows
    // There are more rows than fit the kit's screen once the audit block is there, so they scroll: the one in
    // hand is always brought into view.
    Flickable {
        id: rowsBox
        x: Theme.px(8); y: Theme.px(8); width: Theme.px(250); height: parent.height - Theme.px(16)
        clip: true; interactive: false; contentHeight: rowsCol.height
        function show(top, h) {
            if (top < contentY) contentY = Math.max(0, top - Theme.px(2))
            else if (top + h > contentY + height) contentY = Math.min(Math.max(0, contentHeight - height), top + h - height + Theme.px(2))
        }
    }
    Column {
        id: rowsCol
        parent: rowsBox.contentItem
        width: rowsBox.width; spacing: Theme.px(4)
        Repeater {
            model: wifi.rows
            Item {
                readonly property bool current: wifi.zone === "rows" && wifi.rowId === modelData[0]
                readonly property string kind: modelData[3]
                width: rowsCol.width; height: kind === "sep" ? Theme.px(22) : Theme.px(27)
                onCurrentChanged: if (current) rowsBox.show(y, height)
                Text {                           // the audit block's heading, where the page puts its line
                    visible: parent.kind === "sep"
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: Theme.px(3) }
                    horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                    text: String(modelData[1]).toUpperCase(); color: "#ff8f8f"; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.6 * Theme.u }
                }
                Rectangle {
                    visible: parent.kind !== "sep"
                    anchors.fill: parent; radius: Theme.px(5)
                    color: parent.kind === "run" ? "#2a1014" : Theme.panel2
                    border.width: parent.current ? Theme.px(2) : Theme.hair
                    border.color: parent.current ? Theme.amber : parent.kind === "run" ? Theme.red : parent.kind === "lab" ? "#6e2a2a" : Theme.line
                    Text { id: rk; x: Theme.px(9); anchors.verticalCenter: parent.verticalCenter; text: String(modelData[1]).toUpperCase()
                           color: parent.parent.kind === "lab" || parent.parent.kind === "run" ? "#ff8f8f" : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small; letterSpacing: 0.6 * Theme.u } }
                    Text {
                        anchors { left: rk.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(9); verticalCenter: parent.verticalCenter }
                        horizontalAlignment: Text.AlignRight; elide: Text.ElideRight; textFormat: Text.PlainText; text: modelData[2]
                        color: parent.parent.kind === "hot" || parent.parent.kind === "run" ? Theme.amber : Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                    }
                    MouseArea { anchors.fill: parent; onClicked: { wifi.zone = "rows"; wifi.rowId = modelData[0]; wifi.press(modelData[0]) } }
                }
            }
        }
        Text {
            width: parent.width; wrapMode: Text.WordWrap; topPadding: Theme.px(3); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
            text: wifi.wa.installed ? "The Audit rows transmit: each names its target and then how long for, and that is the confirm. Lab / permission only; every run is noted in the kit's journal."
                                    : "The Wi-Fi audit tools are not installed on this kit."
        }
    }
    Rectangle {
        id: top_
        anchors { left: rowsBox.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8) }
        y: Theme.px(8); height: Theme.px(46)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: wifi.status[2] ? Theme.amber : Theme.line
        Text { x: Theme.px(10); y: Theme.px(6); width: parent.width - Theme.px(20); elide: Text.ElideRight; textFormat: Text.PlainText; text: wifi.status[0]; color: wifi.status[2] ? Theme.amber : Theme.text; font { family: Theme.sans; pixelSize: Theme.lead } }
        Text { x: Theme.px(10); y: Theme.px(25); width: parent.width - Theme.px(20); elide: Text.ElideRight; textFormat: Text.PlainText; text: wifi.status[1]; color: wifi.status[3] ? Theme.red : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
    }

    // ================================================================ networks and clients
    Item {
        id: split
        visible: wifi.shows !== "net"
        anchors { left: top_.left; right: top_.right; top: top_.bottom; topMargin: Theme.px(6); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        Rectangle {
            id: listBox
            width: Math.round((parent.width - Theme.px(6)) * 0.56); height: parent.height
            radius: Theme.px(5); color: Theme.panel; border.width: wifi.zone === "list" ? Theme.px(2) : Theme.hair; border.color: wifi.zone === "list" ? Theme.amber : Theme.line
            Text {
                x: Theme.px(8); y: Theme.px(6); width: parent.width - Theme.px(16); elide: Text.ElideRight; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.8 * Theme.u }
                text: { var c = wifi.listed ? (wifi.heard.counts || {}) : {}
                    return (wifi.mode === "kismet" ? "Kismet" : !wifi.listed ? "Wi-Fi sniffer" : wifi.views[wifi.view][0] === "aps" ? wifi.plural(c.aps, "network") + " · dBm · ch · security · clients" : wifi.plural(c.clients, "client") + " · dBm · maker · network").toUpperCase() }
            }
            Text {
                visible: !wifi.listed
                x: Theme.px(8); y: Theme.px(28); width: parent.width - Theme.px(16); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: wifi.mode === "kismet" ? "Kismet shows what it hears on its own page: A on “Kismet page”." : "Nothing heard yet. Pick a sniffer on the left and press A; it asks first."
            }
            ListView {
                id: lv
                x: Theme.px(4); y: Theme.px(24); width: parent.width - Theme.px(8); height: parent.height - y - Theme.px(6)
                clip: true; interactive: false; model: wifi.items
                currentIndex: wifi.sel
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Item {
                    readonly property bool current: wifi.zone !== "rows" && wifi.sel === index
                    width: lv.width; height: Theme.px(23); opacity: modelData.old ? 0.55 : 1
                    Rectangle { anchors.fill: parent; visible: parent.current || modelData.lock; color: modelData.lock ? "#0c2424" : Theme.selBg }
                    Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                    Text { id: ia; x: Theme.px(8); width: Theme.px(34); anchors.verticalCenter: parent.verticalCenter; text: modelData.a; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.small } }
                    Text { id: ic; anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, parent.width * 0.5); elide: Text.ElideRight; textFormat: Text.PlainText
                           text: modelData.c; color: modelData.flag ? Theme.amber : Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny } }
                    Text { anchors { left: ia.right; leftMargin: Theme.px(4); right: ic.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } elide: Text.ElideRight; textFormat: Text.PlainText
                           text: modelData.b; color: modelData.dimName ? Theme.muted : Theme.text; font { family: Theme.sans; pixelSize: Theme.body; italic: modelData.dimName } }
                    MouseArea { anchors.fill: parent; onClicked: { wifi.zone = "list"; wifi.sel = index; wifi.selKey = modelData.key } }
                }
            }
        }
        Rectangle {
            anchors { left: listBox.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
            radius: Theme.px(5); color: Theme.panel; border.width: wifi.zone === "detail" ? Theme.px(2) : Theme.hair; border.color: wifi.zone === "detail" ? Theme.amber : Theme.line
            Flickable {
                id: det
                anchors { fill: parent; margins: Theme.px(8) }
                clip: true; interactive: false; contentHeight: dcol.height
                function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
                Column {
                    id: dcol
                    width: det.width; spacing: Theme.px(2)
                    Repeater {
                        model: wifi.detail
                        Text {
                            readonly property string k: modelData[0]
                            width: dcol.width; wrapMode: k === "mono" ? Text.WrapAnywhere : Text.WordWrap; textFormat: Text.PlainText
                            topPadding: k === "h4" ? Theme.px(5) : 0
                            text: k === "h4" ? String(modelData[1]).toUpperCase() : modelData[1]
                            color: k === "h4" || k === "small" ? Theme.muted : k === "flag" ? Theme.amber : Theme.text
                            font { family: k === "mono" || k === "h3" ? Theme.mono : Theme.sans; bold: k === "h3"; pixelSize: k === "h3" ? Theme.lead : k === "h4" ? Theme.tiny : k === "t" ? Theme.body : Theme.small; letterSpacing: k === "h4" ? 0.8 * Theme.u : 0 }
                        }
                    }
                }
            }
        }
    }

    // ================================================================ the packet capture's counts
    Grid {
        visible: wifi.shows === "net"
        anchors { left: top_.left; right: top_.right; top: top_.bottom; topMargin: Theme.px(6); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        columns: 2; spacing: Theme.px(6)
        readonly property var d: wifi.heard && wifi.heard.mode === "net" ? wifi.heard : ({})
        readonly property int cw: Math.floor((width - spacing) / 2)
        readonly property int ch: Math.floor((height - spacing) / 2)
        readonly property double tot: { var n = 0; (d.proto || []).forEach(function (x) { n += x[1] }); return Math.max(1, n) }
        readonly property var mine: (wifi.s.links || []).map(function (l) { return l.addr })
        component Bars: Rectangle {
            property string title: ""
            property var list: []
            property double tot: 1
            radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
            Text { x: Theme.px(8); y: Theme.px(6); text: parent.title.toUpperCase(); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.8 * Theme.u } }
            Text { visible: !parent.list.length; x: Theme.px(8); y: Theme.px(26); text: "nothing yet"; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            Column {
                x: Theme.px(8); y: Theme.px(26); width: parent.width - Theme.px(16); spacing: Theme.px(3)
                Repeater {
                    model: parent.parent.list.slice(0, 6)
                    Item {
                        width: parent.width; height: Theme.px(18)
                        Text { id: bn; width: Theme.px(84); elide: Text.ElideRight; textFormat: Text.PlainText; text: String(modelData[0]); color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
                        Text { id: bcnt; anchors.right: parent.right; text: wifi.nfmt(modelData[1]); color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small } }
                        Rectangle { anchors { left: bn.right; leftMargin: Theme.px(6); right: bcnt.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter } height: Theme.px(7); radius: Theme.px(3); color: Theme.line2
                            Rectangle { height: parent.height; radius: parent.radius; color: Theme.green2; width: Math.max(Theme.px(2), Math.round(parent.width * modelData[1] / parent.parent.parent.parent.tot)) } }
                    }
                }
            }
        }
        Bars { width: parent.cw; height: parent.ch; title: "Protocols"; list: parent.d.proto || []; tot: parent.tot }
        Bars { width: parent.cw; height: parent.ch; title: "Services"; list: parent.d.apps || []; tot: parent.tot }
        Rectangle {
            width: parent.cw; height: parent.ch; radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line; clip: true
            Text { x: Theme.px(8); y: Theme.px(6); text: "BUSIEST ADDRESSES"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.8 * Theme.u } }
            Column {
                x: Theme.px(8); y: Theme.px(26); width: parent.width - Theme.px(16); spacing: Theme.px(2)
                Repeater {
                    model: (parent.parent.parent.d.talkers || []).slice(0, 6)
                    Item {
                        width: parent.width; height: Theme.px(18)
                        Text { id: tc; anchors.right: parent.right; text: wifi.nfmt(modelData[1]) + " · " + wifi.kb(modelData[2]); color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small } }
                        Text { anchors { left: parent.left; right: tc.left; rightMargin: Theme.px(8) } elide: Text.ElideRight; textFormat: Text.PlainText; text: String(modelData[0])
                               color: split.parent && parent.parent.parent.parent.mine.indexOf(modelData[0]) >= 0 ? Theme.green : Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
                    }
                }
            }
            Text { visible: !(parent.parent.d.talkers || []).length; x: Theme.px(8); y: Theme.px(26); text: "nothing yet"; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
        }
        Rectangle {
            width: parent.cw; height: parent.ch; radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line; clip: true
            Text { x: Theme.px(8); y: Theme.px(6); text: "LATEST PACKETS"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.8 * Theme.u } }
            Column {
                x: Theme.px(8); y: Theme.px(26); width: parent.width - Theme.px(16)
                Repeater { model: (parent.parent.parent.d.recent || []).slice(0, 12); Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: String(modelData); color: Theme.text; font { family: Theme.mono; pixelSize: Theme.tiny } } }
            }
            Text { visible: !(parent.parent.d.recent || []).length; x: Theme.px(8); y: Theme.px(26); text: "waiting for packets…"; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
        }
    }
}
