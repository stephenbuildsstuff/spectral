// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// Mesh: MeshCore and Meshtastic on one screen. Two engines on the kit hold each mesh's history; one of them has
// the LoRa radio at a time (the button at the top switches). Chats lists both meshes' channels and direct
// messages; Nodes, Map and Packets show both.
// Repeaters logs in to MeshCore repeaters and room servers (a password is typed into a box that shows dots, goes to
// the repeater, and is kept only if asked). Settings holds every option of both meshes, within the kit's rules:
// the engines on the kit keep those rules (rows they lock say so), so the kit never sends its position over LoRa
// whatever is pressed here.
Item {
    id: mesh
    property var st: ({})
    property var dialogs: null
    property bool live: false
    signal back()
    signal say(string message, bool bad)

    readonly property var tabs: [["chats", "Chats"], ["nodes", "Nodes"], ["map", "Map"], ["packets", "Packets"], ["admin", "Repeaters"], ["set", "Settings"]]
    readonly property var meshName: ({mc: "MeshCore", mt: "Meshtastic"})
    property string tab: "chats"
    property string zone: "list"                 // "bar", "list", "msgs", "compose" (the last two: Chats only)
    property int barSel: 0                       // 0: the radio button, 1..: the tabs
    property var d: null                         // /api/mesh
    property var goodAt: ({})
    property bool busy: false
    // chats
    property string thread: ""                   // the conversation on show
    property int thSel: 0
    property var msgs: []
    property string msgFor: ""
    property var msgVer: null
    property int msgSel: -1
    property var reply: null                     // Meshtastic: {thread, pkt, name}
    property var drafts: ({})
    property string draft: ""
    property var readSent: ({})
    // nodes, packets
    property var nodes: ({mc: [], mt: []})
    property var nver: ({mc: -1, mt: -1})
    property string filter: "all"
    property string sort: "last"
    property int nodeSel: 0
    property string nodeKey: ""
    property var pk: ({mc: [], mt: []})
    property var pver: ({mc: -1, mt: -1})
    property string pkMesh: "both"
    property int pkSel: 0
    property int mapSel: 0
    property bool mapDone: false
    property var resN: ({mc: null, mt: null})
    // repeaters
    property string admNode: ""
    property var adm: null
    property int admSel: 0
    property int actSel: 0
    // settings
    property string sec: "mc"
    property int secSel: 0
    property var rowsData: null                  // the server's answer for the section on show
    property string rowsKey: ""
    property double rowsAt: 0
    property int rowSel: 0

    function has(v) { return v !== undefined && v !== null }
    function mOf(id) { return String(id || "").slice(0, 2) }
    function eng(m) { return d && d[m] && d[m].ok ? d[m] : null }
    function ago(s) {
        if (s === undefined || s === null || isNaN(s)) return ""
        s = Math.max(0, s)
        return s < 2 ? "now" : s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"
    }
    function mAgo(t) { return t ? ago(Date.now() / 1000 - t) : "" }
    function mAgoText(t) { var a = mAgo(t); return !a ? "" : a === "now" ? "just now" : a + " ago" }
    function human(v) { return typeof v === "string" && /^[A-Z0-9_]+$/.test(v) ? v.charAt(0) + v.slice(1).toLowerCase().replace(/_/g, " ") : String(v) }
    function two(n) { return (n < 10 ? "0" : "") + n }
    function hm(t) { var x = new Date(t * 1000); return two(x.getHours()) + ":" + two(x.getMinutes()) }
    function hms(t) { var x = new Date(t * 1000); return hm(t) + ":" + two(x.getSeconds()) }
    function bytes(s) { return unescape(encodeURIComponent(s)).length }
    function nameColor(name) { var h = 0, s = String(name); for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return Qt.hsla((h % 360) / 360, 0.7, 0.68, 1) }
    function join(a) { return a.filter(function (v) { return v }).join(" · ") }
    readonly property var kitPos: { var g = st.kit && st.kit.gps; return g && g.mode >= 2 && has(g.lat) ? [g.lat, g.lon] : null }
    function dist(n) {                           // km and bearing from the kit, when both positions are known
        var k = kitPos
        if (!k || !has(n.lat)) return null
        var r = Math.PI / 180, dl = (n.lat - k[0]) * r, dn = (n.lon - k[1]) * r
        var a = Math.pow(Math.sin(dl / 2), 2) + Math.cos(k[0] * r) * Math.cos(n.lat * r) * Math.pow(Math.sin(dn / 2), 2)
        var y = Math.sin(dn) * Math.cos(n.lat * r), x = Math.cos(k[0] * r) * Math.sin(n.lat * r) - Math.sin(k[0] * r) * Math.cos(n.lat * r) * Math.cos(dn)
        return {km: 12742 * Math.asin(Math.sqrt(a)), deg: (Math.atan2(y, x) / r + 360) % 360}
    }
    function distText(x) { return x ? (x.km < 10 ? x.km.toFixed(1) : Math.round(x.km)) + " km " + ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(x.deg / 45) % 8] : "" }
    function op(m, what, args, then) { var o = {a: "mesh_op", m: m, op: what}; for (var k in (args || {})) o[k] = args[k]; hub.act(o, then || function () {}) }

    // ---------------------------------------------------------------- fetching: once a second while the screen shows
    Timer { interval: 1000; repeat: true; running: mesh.live; triggeredOnStart: true; onTriggered: mesh.fetch() }
    Timer { id: soon; interval: 300; onTriggered: mesh.fetch() }
    function fetch() {
        if (busy) return
        busy = true
        hub.get("/api/mesh", function (x) {
            mesh.busy = false
            if (!x || (x.mc === undefined && x.mt === undefined)) return
            var now = Date.now(), g = mesh.goodAt, old = mesh.d
            ;["mc", "mt"].forEach(function (m) {     // an engine restarting (it ends to give the radio back): keep its last state a moment
                if (x[m] && x[m].ok) g[m] = now
                else if (old && old[m] && old[m].ok && now - (g[m] || 0) < 20000) { var k = {}; for (var f in old[m]) k[f] = old[m][f]; k.on = false; k.connecting = false; k.stale = true; x[m] = k }
            })
            mesh.d = x
            mesh.results()
            mesh.more()
        })
    }
    function results() {                         // background jobs finished (a traceroute, telemetry...): a toast each
        var n = resN
        ;["mc", "mt"].forEach(function (m) {
            var e = mesh.eng(m)
            if (!e) return
            if (n[m] === null) { n[m] = e.res_n; return }
            ;(e.results || []).forEach(function (r) { if (r.n > n[m]) mesh.say(mesh.meshName[m] + ": " + r.msg, !r.ok) })
            n[m] = e.res_n
        })
    }
    function more() {
        var th = thread
        if (tab === "chats" && th !== "") {
            var e = eng(mOf(th)), v = e ? e.ver.msgs : null
            if (v !== msgVer || msgFor !== th)
                hub.get("/api/mesh/msgs?thread=" + encodeURIComponent(th) + "&limit=200", function (r) { if (r && r.ok && th === mesh.thread) { mesh.msgs = r.msgs; mesh.msgVer = v; mesh.msgFor = th } })
        }
        if (tab === "nodes" || tab === "map" || tab === "admin" || (tab === "chats" && !nodes.mc.length && !nodes.mt.length)) ["mc", "mt"].forEach(function (m) {
            var e = mesh.eng(m)
            if (e && e.ver.nodes !== mesh.nver[m]) { var v = e.ver.nodes; hub.get("/api/mesh/nodes?m=" + m, function (r) {
                if (r && r.ok) { var n = {mc: mesh.nodes.mc, mt: mesh.nodes.mt}; n[m] = r.nodes; mesh.nodes = n; mesh.nver[m] = v } }) }
        })
        if (tab === "packets") ["mc", "mt"].forEach(function (m) {
            var e = mesh.eng(m)
            if (e && e.ver.pk !== mesh.pver[m]) { var v = e.ver.pk; hub.get("/api/mesh/packets?m=" + m + "&limit=200", function (r) {
                if (r && r.ok) { var p = {mc: mesh.pk.mc, mt: mesh.pk.mt}; p[m] = r.packets.map(function (q) { var c = {m: m}; for (var f in q) c[f] = q[f]; return c }); mesh.pk = p; mesh.pver[m] = v } }) }
        })
        if (tab === "admin" && admNode !== "") { var an = admNode; hub.get("/api/mesh/admin?node=" + encodeURIComponent(an), function (r) { if (r && r.ok && an === mesh.admNode) mesh.adm = r }) }
        if (tab === "set") {
            var sm = sec.slice(0, 2), se = eng(sm), key = sec + ":" + (se ? se.ver.cfg + ":" + se.on : "-")
            if (key !== rowsKey || Date.now() - rowsAt > 15000) fetchRows(key)
        }
    }
    function fetchRows(key) {
        var m = sec.slice(0, 2), part = sec.slice(3), want = sec
        rowsAt = Date.now()
        if (sec === "rules" || sec === "mc:channels" || sec === "mt:node") { rowsData = null; rowsKey = key; return }
        hub.get(sec === "mt:channels" ? "/api/mesh/channels?m=mt" : "/api/mesh/settings?m=" + m + (m === "mt" && part && part !== "user" ? "&section=" + part : ""), function (r) {
            if (want !== mesh.sec) return
            mesh.rowsData = r && r.ok ? r : null; mesh.rowsKey = key
        })
    }
    function again() { rowsKey = ""; soon.interval = 400; soon.restart() }
    onTabChanged: { zone = "list"; if (tab === "set") rowsKey = ""; if (live) fetch() }

    // ---------------------------------------------------------------- the top
    readonly property bool switching: { var mc = eng("mc"), mt = eng("mt"); return !!((mc && mc.connecting) || (mt && mt.connecting) || (mc && (mc.busy || []).indexOf("connect") >= 0)) }
    readonly property string airText: !d ? (hub.online ? "The mesh engines are starting…" : "Spectral's radio server is not running")
        : switching ? "Switching the radio…" : d.on === "meshcore" ? "On the air: MeshCore ●" : d.on === "meshtastic" ? "On the air: Meshtastic ●" : "Mesh radio: off"
    readonly property int unread: { var mc = eng("mc"), mt = eng("mt"); return (mc ? mc.unread || 0 : 0) + (mt ? mt.unread || 0 : 0) }
    function airMenu() {
        var on = d ? d.on : ""
        function o(to, t) { return {t: t, cls: on === to ? "cur" : "", fn: function () { hub.act({a: "mesh", to: to}, function () { soon.interval = 1500; soon.restart() }) }} }
        dialogs.menu("The mesh radio", "One LoRa radio: one mesh on the air at a time. The other keeps its history here.", [o("meshcore", "MeshCore"), o("meshtastic", "Meshtastic"), o("off", "Off (LoRa power off)")])
    }

    // ---------------------------------------------------------------- chats
    readonly property var threads: {
        var out = []
        ;["mc", "mt"].forEach(function (m) { var e = mesh.eng(m); if (e) out = out.concat(e.threads || []) })
        out.sort(function (a, b) { return (b.last || 0) - (a.last || 0) || (a.kind === b.kind ? 0 : a.kind === "channel" ? -1 : 1) || String(a.name).localeCompare(String(b.name)) })
        return out
    }
    onThreadsChanged: {
        if (thread === "" && threads.length) {   // the first one of the mesh on the air
            var want = d && d.on === "meshtastic" ? "mt" : "mc", pick = threads[0]
            for (var i = 0; i < threads.length; i++) if (threads[i].mesh === want) { pick = threads[i]; break }
            thread = pick.id; thSel = threads.indexOf(pick)
        }
        if (thSel >= threads.length) thSel = Math.max(0, threads.length - 1)
        var t = cur
        if (t && t.unread && live && tab === "chats" && readSent[t.id] !== t.last) { readSent[t.id] = t.last; op(t.mesh, "read", {thread: t.id}) }
    }
    readonly property var cur: { for (var i = 0; i < threads.length; i++) if (threads[i].id === thread) return threads[i]; return null }
    readonly property var curEng: eng(mOf(thread))
    readonly property var shown: msgFor === thread ? msgs : []
    function threadTitle(t) { return t.kind === "dm" ? String(t.name) : (String(t.name).charAt(0) === "#" || t.mesh === "mt" ? String(t.name) : "#" + t.name) }
    function openThread(id) {
        if (thread !== id) { drafts[thread] = draft; thread = id; msgs = []; msgFor = ""; msgSel = -1; draft = drafts[id] || ""; reply = null }
        fetch()
    }
    function send() {
        var text = draft.trim(), th = thread, m = mOf(th), e = eng(m)
        if (th === "" || text === "") return
        if (!e || !e.on) {
            dialogs.confirm("Put " + meshName[m] + " on the air?", "The radio switches to " + meshName[m] + " (one mesh at a time). Your message stays typed: press A again once it is on.",
                            function () { hub.act({a: "mesh", to: m === "mc" ? "meshcore" : "meshtastic"}, function () { soon.interval = 1500; soon.restart() }) })
            return
        }
        if (bytes(text) > e.max) { say("Too long for " + meshName[m] + ": " + bytes(text) + " bytes, at most " + e.max, true); return }
        var args = {thread: th, text: text}
        if (reply && reply.thread === th && m === "mt" && reply.pkt) args.reply = reply.pkt
        op(m, "send", args, function (r) { if (r && r.ok) { mesh.draft = ""; mesh.drafts[th] = ""; mesh.reply = null; mesh.msgSel = -1; soon.interval = 300; soon.restart() } })
    }
    function qr(m) {
        hub.get("/api/mesh/qr?m=" + m, function (r) {
            if (!r || !r.ok) { mesh.say(String((r && r.err) || "No QR code now"), true); return }
            mesh.dialogs.picture(m === "mc" ? "My MeshCore contact card" : "Meshtastic channels (with their keys)", String(r.svg || ""), String(r.text || ""))
        })
    }
    function opened(r) { if (r && r.ok && r.x && r.x.thread) { mesh.tab = "chats"; mesh.openThread(r.x.thread) } mesh.again() }
    function mtAdd(psk) { dialogs.prompt("New Meshtastic channel", "Its name (1-11 letters, digits, - or _):", "", function (v) { mesh.op("mt", "chan_add", {name: v.trim(), psk: psk}, mesh.opened) }) }
    function mtImport() { dialogs.prompt("Import Meshtastic channels", "Type a channel link (https://meshtastic.org/e/#…); its channels are added to yours.", "", function (v) { mesh.op("mt", "chan_import", {url: v.trim(), add_only: true}, mesh.again) }) }
    function mcAdd() { dialogs.prompt("New MeshCore channel", "Its #name (everyone using the same name hears it):", "", function (v) { mesh.op("mc", "chan_add", {name: v.trim()}, mesh.opened) }) }
    function mcPrivate() {
        dialogs.prompt("Private MeshCore channel", "Its name:", "", function (name) {
            mesh.dialogs.prompt("The key for " + name, "32 hex characters, the same on every node of the channel:", "", function (key) { mesh.op("mc", "chan_add", {name: name.trim(), secret: key.trim()}, mesh.opened) }) })
    }
    function newChannel() {
        var o = [{t: "MeshCore: hashtag channel (#name)", fn: mcAdd}, {t: "MeshCore: private channel (name and key)", fn: mcPrivate}]
        var mt = eng("mt")
        if (mt && mt.on) o.push({t: "Meshtastic: new channel (a random key)", fn: function () { mesh.mtAdd("random") }}, {t: "Meshtastic: new channel (the default key)", fn: function () { mesh.mtAdd("default") }}, {t: "Meshtastic: import a channel link", fn: mtImport})
        else o.push({t: "Meshtastic channels: put Meshtastic on the air first", fn: function () {}})
        dialogs.menu("New channel", "", o)
    }
    function threadMenu(which) {
        var t = which || cur
        if (!t) { newChannel(); return }
        var m = t.mesh, o = [{t: "Mark as read", fn: function () { mesh.op(m, "read", {thread: t.id}) }}]
        if (t.kind === "dm") {
            o.push({t: "Open the contact", fn: function () {
                var l = mesh.nodes[m] || [], n = null
                for (var i = 0; i < l.length; i++) if (l[i].name === t.name || l[i].id === m + ":" + (t.peer || "")) n = l[i]
                if (n) { mesh.nodeKey = n.id; mesh.tab = "nodes" } else mesh.say("Not in the node list yet", false) }})
            if (m === "mt") o.push({t: "Delete this history on the kit", cls: "bad", fn: function () {
                mesh.dialogs.confirm("Delete the messages with " + t.name + "?", "Only on this kit.", function () { mesh.op("mt", "forget", {thread: t.id}) }) }})
        } else if (m === "mc") {
            o.push({t: "Region scope…", fn: function () { mesh.dialogs.prompt("Region scope for " + t.name, "Flood packets on this channel stay in this region (empty: everywhere).", String(t.scope || ""), function (v) { mesh.op("mc", "chan_scope", {thread: t.id, scope: v.trim() || null}, mesh.again) }) }})
            if (!t.fixed) o.push({t: "Remove this channel", cls: "bad", fn: function () {
                mesh.dialogs.confirm("Remove " + t.name + "?", t.private ? "Its key is deleted too: you would need it again to rejoin." : "Its messages on this kit go too. You can add it again by its name.",
                                     function () { mesh.op("mc", "chan_remove", {thread: t.id}, function () { if (mesh.thread === t.id) mesh.thread = ""; mesh.again() }) }) }})
        } else {
            o.push({t: "Channel settings", fn: function () { mesh.pickSec("mt:channels"); mesh.tab = "set" }})
            o.push({t: "Show the channels as a QR code", fn: function () { mesh.qr("mt") }})
        }
        o.push({t: "New channel…", fn: newChannel})
        dialogs.menu(String(t.name), meshName[m] + " · " + (t.kind === "dm" ? "direct messages" : "channel"), o)
    }

    // ---------------------------------------------------------------- repeaters (MeshCore)
    readonly property var repeaters: (nodes.mc || []).filter(function (n) { return n.kind === "repeater" }).sort(function (a, b) { return (b.last || 0) - (a.last || 0) })
    onRepeatersChanged: if (admSel >= repeaters.length) admSel = Math.max(0, repeaters.length - 1)
    readonly property var admN: { for (var i = 0; i < repeaters.length; i++) if (repeaters[i].id === admNode) return repeaters[i]; return null }
    readonly property var admA: adm && adm.node === admNode ? adm : null
    readonly property var admLogin: admA ? (admA.login || null) : null
    readonly property bool admBusy: { var n = admN, b = (eng("mc") || {}).busy || []; if (!n) return false
        for (var i = 0; i < b.length; i++) { var x = String(b[i]); if (x.slice(-String(n.id).slice(3).length) === String(n.id).slice(3) || x.indexOf("login:") === 0 || x.indexOf("cmd:") === 0) return true } return false }
    readonly property var admActs: {             // [id, text, kind]
        if (!admN) return []
        var a = admA, o = []
        if (admLogin) o.push(["logout", "Log out", ""])
        else { o.push(["login", "Log in…", "go"]); if (a && a.saved) o.push(["saved", "Log in (saved password)", ""]); o.push(["guest", "Guest login", ""]) }
        if (a && a.saved) o.push(["forget", "Forget the password", ""])
        if (admLogin) { ["ver", "clock", "neighbors", "get repeat"].forEach(function (c) { o.push(["q:" + c, c, ""]) }); o.push(["cmd", "Command…", ""]); o.push(["reboot", "reboot", "stop"]) }
        return o
    }
    onAdmActsChanged: if (actSel >= admActs.length) actSel = Math.max(0, admActs.length - 1)
    function admDo(id) {
        var n = admN
        if (!n) return
        var node = n.id
        // The password: typed by the person at the kit into a box that shows dots. It goes to the kit's own server
        // (127.0.0.1) for the repeater, and is kept there only if "keep it" is chosen. This window stores nothing.
        if (id === "login") dialogs.secret("Log in to " + n.name, "Its password (admin or guest). It goes to the repeater only.", function (pw) {
            mesh.dialogs.menu("Keep the password on this kit?", "Saved passwords stay in the MeshCore database on this kit, by the repeater's key.", [
                {t: "Log in, keep it", fn: function () { mesh.op("mc", "login", {node: node, how: "password", password: pw, save: true}) }},
                {t: "Log in, do not keep it", fn: function () { mesh.op("mc", "login", {node: node, how: "password", password: pw, save: false}) }}]) })
        else if (id === "saved") op("mc", "login", {node: node, how: "saved"})
        else if (id === "guest") op("mc", "login", {node: node, how: "guest"})
        else if (id === "logout") op("mc", "logout", {node: node})
        else if (id === "forget") dialogs.confirm("Forget the saved password for " + n.name + "?", "", function () { mesh.op("mc", "forget_pw", {node: node}) })
        else if (id === "cmd") dialogs.prompt("Command for " + n.name, "A MeshCore CLI command, for example: get name, set tx 20, neighbors", "", function (v) { mesh.op("mc", "cmd", {node: node, command: v.trim()}) })
        else if (id === "reboot") dialogs.confirm("Reboot " + n.name + "?", "The repeater restarts; the mesh around it loses it for a minute.", function () { mesh.op("mc", "cmd", {node: node, command: "reboot"}) })
        else if (id.indexOf("q:") === 0) op("mc", "cmd", {node: node, command: id.slice(2)})
        soon.interval = 400; soon.restart()
    }

    // ---------------------------------------------------------------- settings
    readonly property var mtSecs: [["user", "You (names)"], ["lora", "LoRa (region, preset, hops)"], ["device", "Device (role)"], ["position", "Position"], ["power", "Power"], ["network", "Network"], ["display", "Display"],
        ["bluetooth", "Bluetooth"], ["security", "Security"], ["mqtt", "MQTT"], ["serial", "Serial"], ["external_notification", "External notification"], ["store_forward", "Store and forward"], ["range_test", "Range test"],
        ["telemetry", "Telemetry"], ["canned_message", "Canned messages"], ["audio", "Audio"], ["remote_hardware", "Remote hardware"], ["neighbor_info", "Neighbour info"], ["ambient_lighting", "Ambient lighting"],
        ["detection_sensor", "Detection sensor"], ["paxcounter", "Pax counter"]]
    readonly property var secs: [["mc", "MeshCore: settings"], ["mc:channels", "MeshCore: channels"]].concat(mtSecs.map(function (x) { return ["mt:" + x[0], "Meshtastic: " + x[1]] }))
        .concat([["mt:channels", "Meshtastic: channels"], ["mt:node", "Meshtastic: node actions"], ["rules", "Kit rules"]])
    function pickSec(k) { for (var i = 0; i < secs.length; i++) if (secs[i][0] === k) secSel = i; sec = k; rowsData = null; rowsKey = ""; rowSel = 0; if (live) fetch() }
    function rowVal(r) {
        if (r.type === "bool") return r.value ? "on" : "off"
        if (r.type === "mhz") return (r.value / 1e6).toFixed(3) + " MHz"
        if (r.type === "enum") { var i = (r.choices || []).indexOf(r.value); return r.names && i >= 0 ? String(r.names[i]) : r.unit === "Hz" ? (r.value >= 1000 ? r.value / 1000 + " kHz" : r.value + " Hz") : human(r.value) }
        if (r.value === "" || !has(r.value)) return String(r.empty || "(none)")
        return String(r.value)
    }
    readonly property var setRows: {             // {kind: "sub" | "hint" | "row" | "act", key, k, v, locked}
        var o = [], m = sec.slice(0, 2), e = eng(m), R = rowsData
        function act(key, k, v) { o.push({kind: "act", key: key, k: k, v: v || "", locked: false}) }
        function sub(t) { o.push({kind: "sub", key: "", k: t, v: "", locked: false}) }
        function hint(t) { o.push({kind: "hint", key: "", k: t, v: "", locked: false}) }
        if (sec === "rules") {
            sub("KIT RULES")
            hint("• MeshCore runs as a companion: it never repeats, its adverts carry no location, and it answers no telemetry.")
            hint("• Meshtastic sends no position: GPS off, no fixed position, channel position precision 0, no tracker roles.")
            hint("• What is heard is not passed on: MQTT, map reports and mesh-over-UDP stay off.")
            hint("• MeshCore stays off while a customer job network (job-...) is up; the switch refuses it.")
            hint("• One radio: one mesh on the air at a time; the other keeps its history here.")
            hint("These are kept by the engines on the kit, not only on this screen. Locked rows say so.")
        } else if (sec === "mc:channels") {
            sub("MESHCORE CHANNELS")
            ;((e && e.threads) || []).filter(function (t) { return t.kind === "channel" }).forEach(function (t) {
                o.push({kind: "row", key: "ch:" + t.id, k: String(t.name) + (t.private ? " (private)" : ""), v: t.fixed ? "always there" : (t.private ? "private key" : "hashtag") + (t.scope ? " · " + t.scope : ""), locked: false}) })
            act("chadd", "＋ Hashtag channel…", "#name"); act("chpriv", "＋ Private channel…", "name + 32-hex key")
            hint("Hashtag channels: anyone using the same #name hears them. Private ones need the same key on every node. A on a channel: region scope, remove.")
        } else if (sec === "mt:channels") {
            sub("MESHTASTIC CHANNELS")
            if (!(e && e.on)) hint("Meshtastic is off the air: put it on the air to change channels.")
            ;((R && R.channels) || []).forEach(function (c) { o.push({kind: "row", key: "mch:" + c.index, k: c.index + " · " + c.name + (c.role === "PRIMARY" ? " (primary)" : ""), v: "key " + c.psk + (c.muted ? " · muted" : ""), locked: false}) })
            act("mtadd", "＋ New channel (random key)…", ""); act("mtadd1", "＋ New channel (the default key)…", ""); act("mtimp", "Import a channel link…", "meshtastic.org/e/#…"); act("mtqr", "Show the channels as a QR code", "holds the keys: this screen only")
        } else if (sec === "mt:node") {
            sub("MESHTASTIC NODE")
            act("mthello", "Send my node info to everyone", "names and key; never a position"); act("mtreboot", "Restart Meshtastic", ""); act("mtreset", "Empty the node list…", "it fills again as nodes are heard")
            hint("The node runs on this kit (meshtasticd). Its web page and API are reachable from this kit only.")
        } else {
            var part = sec.slice(3), rows = R && R.rows ? R.rows.filter(function (r) { return m === "mc" || r.sec === part }) : []
            if (!e) hint("The " + meshName[m] + " engine does not answer yet.")
            else if (m === "mt" && !e.on) hint("Meshtastic is off the air: its settings live in the node, so put it on the air to read and change them.")
            if (m === "mc") {
                sub("MESHCORE · " + ((e && e.name) || ""))
                act("advf", "Send an advert (through repeaters)", e && e.on ? "" : "needs MeshCore on the air"); act("advd", "Send an advert (this area only)", ""); act("disc", "Find repeaters nearby", "")
                act("qr", "My contact card (QR)", e && e.key ? String(e.key).slice(0, 16) + "…" : "")
            }
            rows.forEach(function (r) { o.push({kind: "row", key: String(r.key), k: String(r.label), v: mesh.rowVal(r) + (r.locked ? "  (locked)" : ""), locked: !!r.locked}) })
            if (rows.length) hint("◀▶ changes, A lists the choices or asks for a value." + (m === "mt" ? " Some Meshtastic settings restart the node (a few seconds off the air)." : " Radio settings restart the radio."))
        }
        return o
    }
    readonly property var setPicks: { var p = []; for (var i = 0; i < setRows.length; i++) if (setRows[i].kind === "row" || setRows[i].kind === "act") p.push(i); return p }
    onSetPicksChanged: if (rowSel >= setPicks.length) rowSel = Math.max(0, setPicks.length - 1)
    function mtChanMenu(i) {
        var l = (rowsData && rowsData.channels) || [], c = null
        for (var j = 0; j < l.length; j++) if (l[j].index === i) c = l[j]
        if (!c) return
        function set(key, value) { mesh.op("mt", "chan_set", {index: i, key: key, value: value}, mesh.again) }
        var o = [{t: "Rename…", fn: function () { mesh.dialogs.prompt("Rename channel " + i, c.role === "PRIMARY" ? "Empty: the preset's name" : "1-11 letters, digits, - or _", String(c.name), function (v) { set("name", v.trim()) }) }},
                 {t: "New random key", fn: function () { mesh.dialogs.confirm("A new key for " + c.name + "?", "Others on this channel need the new key (share the QR code).", function () { set("psk", "random") }) }},
                 {t: "The default key", fn: function () { set("psk", "default") }},
                 {t: "Type a key (base64)…", fn: function () { mesh.dialogs.prompt("Key for " + c.name, "16 or 32 bytes in base64", "", function (v) { set("psk", v.trim()) }) }},
                 {t: c.muted ? "Unmute" : "Mute (no notifications on other apps)", fn: function () { set("muted", !c.muted) }},
                 {t: "Show the channels as a QR code", fn: function () { mesh.qr("mt") }}]
        if (i > 0) o.push({t: "Delete this channel", cls: "bad", fn: function () { mesh.dialogs.confirm("Delete channel " + c.name + "?", "Its messages on this kit stay in Chats.", function () { mesh.op("mt", "chan_del", {index: i}, mesh.again) }) }})
        dialogs.menu(c.index + " · " + c.name, "key " + c.psk + (c.role === "PRIMARY" ? " · primary" : ""), o)
    }
    function rowEdit(key, dx) {
        var m = sec.slice(0, 2), i
        if (key === "advf" || key === "advd") { op("mc", "advert", {route: key === "advd" ? "direct" : "flood"}); return }
        if (key === "disc") { op("mc", "discover"); return }
        if (key === "qr") { qr("mc"); return }
        if (key === "chadd") { dialogs.prompt("New MeshCore channel", "Its #name:", "", function (v) { mesh.op("mc", "chan_add", {name: v.trim()}, mesh.again) }); return }
        if (key === "chpriv") { mcPrivate(); return }
        if (key.indexOf("ch:") === 0) { var ts = threads; for (i = 0; i < ts.length; i++) if (ts[i].id === key.slice(3)) { threadMenu(ts[i]); return } return }
        if (key === "mtadd") { mtAdd("random"); return }
        if (key === "mtadd1") { mtAdd("default"); return }
        if (key === "mtimp") { mtImport(); return }
        if (key === "mtqr") { qr("mt"); return }
        if (key === "mthello") { op("mt", "hello"); return }
        if (key === "mtreboot") { dialogs.confirm("Restart Meshtastic?", "It is off the air for a few seconds.", function () { mesh.op("mt", "reboot") }); return }
        if (key === "mtreset") { dialogs.confirm("Empty the node list?", "Meshtastic forgets every node it has heard (they come back as they are heard). It restarts.", function () { mesh.op("mt", "reset_nodes") }); return }
        if (key.indexOf("mch:") === 0) { mtChanMenu(+key.slice(4)); return }
        var rs = (rowsData && rowsData.rows) || [], r = null
        for (i = 0; i < rs.length; i++) if (rs[i].key === key) r = rs[i]
        if (!r) return
        if (r.locked) { say(String(r.note || "kept off by a kit rule"), true); return }      // the engine on the kit refuses it too
        if (r.type === "info") { say(r.label + ": " + r.value, false); return }
        function set(v) { mesh.op(m, "set", {key: r.key, value: v}, mesh.again) }
        if (r.type === "bool") { set(!r.value); return }
        if (r.type === "enum") {
            var ch = r.choices || [], at = ch.indexOf(r.value)
            if (dx) { var j = at + dx; if (j >= 0 && j < ch.length) set(ch[j]); return }
            dialogs.menu(String(r.label), String(r.note || ""), ch.map(function (c, k) { var bad = (r.bad || []).indexOf(c) >= 0
                return {t: (r.names ? String(r.names[k]) : r.unit === "Hz" ? (c >= 1000 ? c / 1000 + " kHz" : c + " Hz") : mesh.human(c)) + (bad ? " (not with the kit rules)" : ""), cls: c === r.value ? "cur" : bad ? "bad" : "", fn: function () { set(c) }} }))
            return
        }
        if (r.type === "int" && dx) { set((+r.value || 0) + dx); return }
        if (dx) return
        var cur = r.type === "mhz" ? (r.value / 1e6).toFixed(4) : !has(r.value) ? "" : String(r.value)
        dialogs.prompt(String(r.label), r.type === "mhz" ? "MHz" : r.type === "text" ? "Up to " + (r.max || 60) + " characters" : "A number", cur, function (v) {
            if (r.type === "mhz") set(Math.round(parseFloat(v.replace(",", ".")) * 1e6))
            else if (r.type === "int") set(parseInt(v, 10))
            else if (r.type === "float") set(parseFloat(v.replace(",", ".")))
            else set(v) })
    }

    readonly property var reacts: [["👍", "thumbs up"], ["❤️", "heart"], ["😂", "laughing"], ["👀", "eyes"], ["✅", "done"], ["❗", "important"]]
    function msgMenu() {
        var x = shown[msgSel], m = mOf(thread), th = thread
        if (!x) return
        var o = [{t: "Reply", fn: function () {
            if (m === "mt") mesh.reply = {thread: th, pkt: x.pkt, name: x.out ? "me" : x.name}
            else if (!x.out) mesh.draft = "@[" + x.name + "] " + mesh.draft
            mesh.zone = "compose" }}]
        if (m === "mt" && x.pkt) o.push({t: "React…", fn: function () {
            mesh.dialogs.menu("React to “" + String(x.text).slice(0, 30) + "”", "", mesh.reacts.map(function (e) { return {t: e[0] + "  " + e[1], fn: function () { mesh.op("mt", "send", {thread: th, text: e[0], reply: x.pkt, emoji: true}) }} })) }})
        o.push({t: "Copy into the message line", fn: function () { mesh.draft = String(x.text); mesh.zone = "compose" }})
        var det = join([x.out ? "sent " + (x.status || "") : "from " + x.name, Qt.formatDateTime(new Date(x.t * 1000), "yyyy-MM-dd hh:mm:ss"), has(x.hops) ? "hops " + x.hops : "",
                        x.path && x.path.length ? "path " + x.path.join(" › ") : "", has(x.snr) ? "SNR " + x.snr : "", has(x.rssi) ? "RSSI " + x.rssi : ""])
        o.push({t: "Details: " + det, fn: function () {}})
        dialogs.menu("Message", String(x.text).slice(0, 80), o)
    }
    readonly property var byPkt: { var m = {}; for (var i = 0; i < shown.length; i++) if (shown[i].pkt) m[shown[i].pkt] = shown[i]; return m }

    // ---------------------------------------------------------------- nodes
    readonly property var filters: [["all", "All"], ["mc", "MeshCore"], ["mt", "Meshtastic"], ["fav", "★ Favourites"], ["rep", "Repeaters"]]
    readonly property var sorts: [["last", "Last heard"], ["name", "Name"], ["hops", "Hops"], ["dist", "Distance"]]
    function label(list, k) { for (var i = 0; i < list.length; i++) if (list[i][0] === k) return list[i][1]; return k }
    function next(list, k) { for (var i = 0; i < list.length; i++) if (list[i][0] === k) return list[(i + 1) % list.length][0]; return list[0][0] }
    readonly property var nodeList: {
        var ns = (nodes.mc || []).concat(nodes.mt || []), f = filter
        if (f === "mc" || f === "mt") ns = ns.filter(function (n) { return n.mesh === f })
        else if (f === "fav") ns = ns.filter(function (n) { return n.fav })
        else if (f === "rep") ns = ns.filter(function (n) { return /repeater|router/.test(n.kind) })
        var dm = {}
        ns.forEach(function (n) { dm[n.id] = mesh.dist(n) })
        var by = {last: function (a, b) { return (b.last || 0) - (a.last || 0) }, name: function (a, b) { return String(a.name).localeCompare(String(b.name)) },
                  hops: function (a, b) { return (mesh.has(a.hops) ? a.hops : 99) - (mesh.has(b.hops) ? b.hops : 99) },
                  dist: function (a, b) { return (dm[a.id] ? dm[a.id].km : 1e9) - (dm[b.id] ? dm[b.id].km : 1e9) }}[sort]
        return ns.slice().sort(function (a, b) { return ((b.fav ? 1 : 0) - (a.fav ? 1 : 0)) || by(a, b) })
    }
    onNodeListChanged: {                         // the selection stays on the same node while the list is refreshed
        var at = -1
        for (var i = 0; i < nodeList.length; i++) if (nodeList[i].id === nodeKey) at = i
        if (at >= 0) nodeSel = at                // (until a node has been picked, the top one shows)
        else { nodeSel = nodeKey === "" ? 0 : Math.min(nodeSel, Math.max(0, nodeList.length - 1)); nodeKey = "" }
    }
    readonly property var node: nodeList.length ? nodeList[Math.min(nodeSel, nodeList.length - 1)] : null
    function nodeMenu() {
        var n = node
        if (!n) return
        var m = n.mesh, o = []
        function again() { mesh.nver[m] = -1; soon.interval = 300; soon.restart() }
        o.push({t: "Message " + n.name, fn: function () { mesh.op(m, "dm", {node: n.id}, function (r) { if (r && r.ok && r.x) { mesh.tab = "chats"; mesh.openThread(r.x.thread); mesh.zone = "compose" } }) }})
        o.push({t: n.fav ? "☆ No longer a favourite" : "★ Favourite", fn: function () { mesh.op(m, "fav", {node: n.id, on: !n.fav}, again) }})
        if (m === "mt") {
            o.push({t: "Traceroute (once every 30 s)", fn: function () { mesh.op("mt", "trace", {node: n.id}) }})
            o.push({t: "Ask for telemetry", fn: function () { mesh.op("mt", "telem", {node: n.id}) }})
            o.push({t: "Ask for its position (the kit sends none)", fn: function () { mesh.op("mt", "pos", {node: n.id}) }})
            o.push({t: "Send my node info to it", fn: function () { mesh.op("mt", "hello", {node: n.id}) }})
            o.push({t: n.ignored ? "Stop ignoring" : "Ignore it", fn: function () { mesh.op("mt", "ignore", {node: n.id, on: !n.ignored}, again) }})
            o.push({t: "Remove from the node list", cls: "bad", fn: function () {
                mesh.dialogs.confirm("Remove " + n.name + "?", "It comes back when it is heard again.", function () { mesh.op("mt", "remove", {node: n.id}, again) }) }})
        } else o.push({t: "Ask for telemetry", fn: function () { mesh.op("mc", "telem", {node: n.id}) }})
        if (has(n.lat)) o.push({t: "Show on the map", fn: function () { mesh.tab = "map"; mesh.mapDone = true; map.setView(n.lat, n.lon, 13) }})
        dialogs.menu(String(n.name), meshName[m] + " · " + human(n.kind) + (n.last ? " · heard " + mAgo(n.last) + " ago" : ""), o)
    }
    readonly property var nodeRows: {
        var n = node
        if (!n) return []
        var dd = dist(n)
        var kv = [["Mesh", meshName[n.mesh]], ["Kind", human(n.kind) + (n.hw ? " · " + human(n.hw) : "")], ["Last heard", n.last ? mAgoText(n.last) : "not yet"],
                  ["Route", !has(n.hops) ? "—" : n.hops === 0 ? "direct" : n.hops + " hops" + (n.path && n.path.length ? " via " + n.path.join(" › ") : "")],
                  ["Signal", join([has(n.snr) ? "SNR " + (+n.snr).toFixed(1) + " dB" : "", has(n.rssi) ? n.rssi + " dBm" : ""]) || "—"],
                  ["Position", has(n.lat) ? n.lat.toFixed(4) + ", " + n.lon.toFixed(4) + (dd ? " · " + distText(dd) + " from the kit" : "") : "not shared"],
                  ["ID", n.mesh === "mt" ? String(n.id).slice(3) + (n.short ? " (" + n.short + ")" : "") : String(n.id).slice(3)], ["Key", n.key ? String(n.key).slice(0, 24) + "…" : "—"]]
        if (n.mesh === "mt") {
            kv.push(["Battery", has(n.battery) ? (n.battery > 100 ? "powered" : n.battery + "%") + (n.voltage ? " · " + (+n.voltage).toFixed(2) + " V" : "") : "—"])
            kv.push(["Air", has(n.chutil) ? "channel " + (+n.chutil).toFixed(1) + "% · own tx " + (+(n.airtx || 0)).toFixed(1) + "%" : "—"])
            kv.push(["Up", n.uptime ? Math.round(n.uptime / 3600) + " h" : "—"])
        }
        var ex = n.extra || {}
        if (ex.trace && ex.trace.data) kv.push(["Traceroute", ["me"].concat(ex.trace.data.towards || []).concat([n.name]).join(" → ") + " (" + mAgoText(ex.trace.t) + ")"])
        if (ex.telem && ex.telem.data) kv.push(["Telemetry", Object.keys(ex.telem.data).slice(0, 6).map(function (k) { var v = ex.telem.data[k]; return k + " " + (typeof v === "number" ? +v.toFixed(2) : v) }).join(" · ")])
        if (ex.pos && ex.pos.data && has(ex.pos.data.latitude)) kv.push(["Position (asked)", ex.pos.data.latitude.toFixed(4) + ", " + ex.pos.data.longitude.toFixed(4)])
        if (n.telem && n.telem.data) kv.push(["Telemetry", Object.keys(n.telem.data).filter(function (k) { return ["success", "contact", "requested"].indexOf(k) < 0 }).slice(0, 6).map(function (k) { return k + " " + JSON.stringify(n.telem.data[k]) }).join(" · ") || "none"])
        return kv
    }

    // ---------------------------------------------------------------- packets, map
    readonly property var pkList: (pkMesh === "both" ? (pk.mc || []).concat(pk.mt || []) : (pk[pkMesh] || [])).slice().sort(function (a, b) { return (b.t || 0) - (a.t || 0) }).slice(0, 250)
    onPkListChanged: if (pkSel >= pkList.length) pkSel = Math.max(0, pkList.length - 1)
    function pkName(m, id) {
        if (!id) return "?"
        if (m === "mt") { var l = nodes.mt || []; for (var i = 0; i < l.length; i++) if (l[i].id === "mt:" + id) return String(l[i].name) }
        return String(id).slice(0, 12)
    }
    readonly property var pkRows: {
        var p = pkList[pkSel], out = []
        if (!p) return out
        var all = {}, k
        for (k in p) all[k] = p[k]
        for (k in (p.info || {})) all[k] = p.info[k]
        for (k in all) { var v = all[k]; if (k !== "info" && k !== "m" && has(v) && v !== "" && typeof v !== "object") out.push([k, k === "t" ? Qt.formatDateTime(new Date(v * 1000), "yyyy-MM-dd hh:mm:ss") : String(v)]) }
        return out
    }
    readonly property var mapList: {
        var out = kitPos ? [{id: "kit", name: "This kit", l2: "GPS (on this screen only)", lat: kitPos[0], lon: kitPos[1], mesh: ""}] : []
        ;(nodes.mc || []).concat(nodes.mt || []).forEach(function (n) {
            if (mesh.has(n.lat)) out.push({id: n.id, name: String(n.name), l2: mesh.distText(mesh.dist(n)) || n.lat.toFixed(3) + ", " + n.lon.toFixed(3), lat: n.lat, lon: n.lon, mesh: n.mesh, t: n.pos_t || n.last}) })
        return out
    }
    onMapListChanged: { if (mapSel >= mapList.length) mapSel = Math.max(0, mapList.length - 1); if (!mapDone && mapList.length && tab === "map") fitTimer.restart() }
    Timer { id: fitTimer; interval: 60; onTriggered: if (map.fit(12)) mesh.mapDone = true }

    // ---------------------------------------------------------------- keys
    readonly property var keys: zone === "bar" ? [["◀▶", "move"], ["A", "press"], ["▼", "the list"], ["B", "back"]]
        : zone === "compose" ? [["keys", "type"], ["A", "send"], ["▲", "the messages"], ["B", "the list"]]
        : zone === "msgs" ? [["▲▼", "pick a message"], ["A", "reply · react · details"], ["▼", "write"], ["B", "the list"]]
        : tab === "chats" ? [["A", "open and write"], ["▶", "the conversation"], ["Y", "more"], ["Tab", "next tab"], ["B", "back"]]
        : tab === "nodes" ? [["▲▼", "nodes"], ["A", "actions"], ["◀", "show"], ["▶", "sort"], ["Tab", "next tab"], ["B", "back"]]
        : tab === "map" ? [["▲▼", "node"], ["A", "centre"], ["◀▶", "zoom"], ["Tab", "next tab"], ["B", "back"]]
        : tab === "packets" ? [["▲▼", "packets"], ["A", "which mesh"], ["Tab", "next tab"], ["B", "back"]]
        : zone === "acts" ? [["◀▶", "button"], ["A", "press"], ["B", "the list"]]
        : zone === "rows" ? [["▲▼", "move"], ["◀▶", "change"], ["A", "choices"], ["B", "the sections"]]
        : tab === "admin" ? [["▲▼", "repeater"], ["A", "pick"], ["Tab", "next tab"], ["B", "back"]]
        : [["▲▼", "section"], ["A", "open"], ["Tab", "next tab"], ["B", "back"]]
    function nextTab(dir) { var i = 0; for (var j = 0; j < tabs.length; j++) if (tabs[j][0] === tab) i = j; tab = tabs[(i + dir + tabs.length) % tabs.length][0] }
    function key(name, text) {
        if (name === "tab") { nextTab(text === "back" ? -1 : 1); return }
        if (zone === "compose") {
            if (name === "a" && text === " ") draft += " "
            else if (name === "a") send()
            else if (name === "text") { if (draft.length < 400) draft += text }
            else if (name === "back") draft = draft.slice(0, -1)
            else if (name === "b") zone = "list"
            else if (name === "up") { zone = "msgs"; msgSel = shown.length - 1 }
            else if (name === "left" && draft === "") zone = "list"
            return
        }
        if (zone === "msgs") {
            var n = shown.length
            if (name === "up") msgSel = msgSel < 0 ? n - 1 : Math.max(0, msgSel - 1)
            else if (name === "down") { if (msgSel < 0 || msgSel >= n - 1) { msgSel = -1; zone = "compose" } else msgSel++ }
            else if (name === "pgup") msgSel = Math.max(0, (msgSel < 0 ? n - 1 : msgSel) - 5)
            else if (name === "pgdn") msgSel = Math.min(n - 1, (msgSel < 0 ? n - 1 : msgSel) + 5)
            else if (name === "a") { if (msgSel < 0) msgSel = n - 1; msgMenu() }
            else if (name === "b" || name === "back" || name === "left") { msgSel = -1; zone = "list" }
            return
        }
        if (zone === "acts") {
            if (name === "left") { if (actSel > 0) actSel--; else zone = "list" }
            else if (name === "right") actSel = Math.min(admActs.length - 1, actSel + 1)
            else if (name === "a") { if (admActs[actSel]) admDo(admActs[actSel][0]) }
            else if (name === "b" || name === "back" || name === "up") zone = "list"
            return
        }
        if (zone === "rows") {
            var pk = setPicks.length ? setRows[setPicks[Math.min(rowSel, setPicks.length - 1)]] : null
            if (name === "up") { if (rowSel > 0) rowSel--; else zone = "list" }
            else if (name === "down") rowSel = Math.min(setPicks.length - 1, rowSel + 1)
            else if (name === "pgup") rowSel = Math.max(0, rowSel - 7)
            else if (name === "pgdn") rowSel = Math.min(setPicks.length - 1, rowSel + 7)
            else if ((name === "left" || name === "right") && pk && pk.kind === "row") rowEdit(pk.key, name === "left" ? -1 : 1)
            else if (name === "a" && pk) rowEdit(pk.key, 0)
            else if (name === "b" || name === "back") zone = "list"
            return
        }
        if (name === "b" || name === "back") { back(); return }
        if (zone === "bar") {
            if (name === "left") barSel = Math.max(0, barSel - 1)
            else if (name === "right") barSel = Math.min(tabs.length, barSel + 1)
            else if (name === "down") zone = "list"
            else if (name === "a") { if (barSel === 0) airMenu(); else { tab = tabs[barSel - 1][0]; zone = "bar" } }
            return
        }
        // the list of whichever tab
        if (tab === "chats") {
            if (name === "up") { if (thSel > 0) thSel--; else { zone = "bar"; barSel = 1 } }
            else if (name === "down") thSel = Math.min(threads.length - 1, thSel + 1)
            else if (name === "a") { if (threads[thSel]) { openThread(threads[thSel].id); zone = "compose" } }
            else if (name === "right") { if (threads[thSel]) { openThread(threads[thSel].id); zone = "msgs"; msgSel = -1 } }
            else if (name === "y") { if (threads[thSel]) { openThread(threads[thSel].id); threadMenu(threads[thSel]) } else newChannel() }
            else if (name === "text" && threads[thSel]) { openThread(threads[thSel].id); zone = "compose"; draft += text }
        } else if (tab === "nodes") {
            if (name === "up") { if (nodeSel > 0) nodeSel--; else { zone = "bar"; barSel = 2; return } }
            else if (name === "down") nodeSel = Math.min(nodeList.length - 1, nodeSel + 1)
            else if (name === "pgup") nodeSel = Math.max(0, nodeSel - 7)
            else if (name === "pgdn") nodeSel = Math.min(nodeList.length - 1, nodeSel + 7)
            else if (name === "left") { filter = next(filters, filter); return }
            else if (name === "right") { sort = next(sorts, sort); return }
            else if (name === "a") { nodeMenu(); return }
            if (nodeList[nodeSel]) nodeKey = nodeList[nodeSel].id
        } else if (tab === "map") {
            if (name === "up") { if (mapSel > 0) mapSel--; else { zone = "bar"; barSel = 3 } }
            else if (name === "down") mapSel = Math.min(mapList.length - 1, mapSel + 1)
            else if (name === "left") map.zoomBy(-0.5)
            else if (name === "right") map.zoomBy(0.5)
            else if (name === "a" && mapList[mapSel]) { mapDone = true; map.setView(mapList[mapSel].lat, mapList[mapSel].lon, 13) }
        } else if (tab === "packets") {
            if (name === "up") { if (pkSel > 0) pkSel--; else { zone = "bar"; barSel = 4 } }
            else if (name === "down") pkSel = Math.min(pkList.length - 1, pkSel + 1)
            else if (name === "pgup") pkSel = Math.max(0, pkSel - 7)
            else if (name === "pgdn") pkSel = Math.min(pkList.length - 1, pkSel + 7)
            else if (name === "a") pkMesh = {both: "mc", mc: "mt", mt: "both"}[pkMesh]
        } else if (tab === "admin") {
            if (name === "up") { if (admSel > 0) admSel--; else { zone = "bar"; barSel = 5 } }
            else if (name === "down") admSel = Math.min(repeaters.length - 1, admSel + 1)
            else if ((name === "a" || name === "right") && repeaters[admSel]) { if (admNode !== repeaters[admSel].id) { admNode = repeaters[admSel].id; adm = null } actSel = 0; zone = "acts"; fetch() }
        } else {
            if (name === "up") { if (secSel > 0) secSel--; else { zone = "bar"; barSel = 6 } }
            else if (name === "down") secSel = Math.min(secs.length - 1, secSel + 1)
            else if (name === "pgup") secSel = Math.max(0, secSel - 7)
            else if (name === "pgdn") secSel = Math.min(secs.length - 1, secSel + 7)
            else if (name === "a" || name === "right") { if (sec !== secs[secSel][0]) pickSec(secs[secSel][0]); if (setPicks.length) { zone = "rows"; rowSel = 0 } }
        }
    }

    // ================================================================ pieces
    component Badge: Rectangle {
        property string m: ""
        visible: m !== ""
        width: Theme.px(22); height: Theme.px(14); radius: Theme.px(3)
        color: m === "mc" ? "#08202c" : "#0a2418"; border.width: Theme.hair; border.color: m === "mc" ? "#1e5c6a" : "#1f6c48"
        Text { anchors.centerIn: parent; text: parent.m === "mc" ? "MC" : "MT"; color: parent.m === "mc" ? "#8ff3ff" : "#68ffe0"; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true } }
    }
    component Row2: Item {                       // a two-line row of a list: badge, name, a time on the right; a second line
        property string m: ""
        property string name: ""
        property string side: ""
        property string l2: ""
        property bool current: false
        property bool strong: false
        property int count: 0
        height: Theme.px(40)
        Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
        Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line2 }
        Badge { id: bd; m: parent.m; x: Theme.px(8); y: Theme.px(6) }
        Text { id: tm; anchors { right: parent.right; rightMargin: Theme.px(6) } y: Theme.px(5); text: parent.side; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny } }
        Rectangle {
            id: un
            visible: parent.count > 0
            anchors { right: tm.left; rightMargin: Theme.px(5) } y: Theme.px(5); width: ut.implicitWidth + Theme.px(10); height: Theme.px(15); radius: height / 2; color: Theme.amber
            Text { id: ut; anchors.centerIn: parent; text: parent.parent.count; color: "#190f00"; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true } }
        }
        Text {
            anchors { left: parent.left; leftMargin: parent.m !== "" ? Theme.px(36) : Theme.px(8); right: un.visible ? un.left : tm.left; rightMargin: Theme.px(6) } y: Theme.px(3)
            text: parent.name; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead; bold: parent.strong }
        }
        Text {
            x: Theme.px(8); width: parent.width - Theme.px(16); y: Theme.px(22)
            text: parent.l2; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
        }
    }
    component Pane: Rectangle { radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line }
    component KV: Item {
        property string k: ""
        property string v: ""
        height: vv.height + Theme.px(4)
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line2 }
        Text { width: Theme.px(92); text: parent.k; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
        Text { id: vv; x: Theme.px(98); width: parent.width - x; text: parent.v; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
    }

    // ================================================================ the bar
    Row {
        id: bar
        x: Theme.px(8); y: Theme.px(6); spacing: Theme.px(5)
        Rectangle {
            readonly property bool current: mesh.zone === "bar" && mesh.barSel === 0
            readonly property color ink: mesh.switching ? Theme.amber : mesh.d && mesh.d.on === "meshcore" ? "#8ff3ff" : mesh.d && mesh.d.on === "meshtastic" ? Theme.green : Theme.muted
            width: at.implicitWidth + Theme.px(20); height: Theme.px(26); radius: Theme.px(5); color: Theme.panel2
            border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : ink
            Text { id: at; anchors.centerIn: parent; text: mesh.airText; color: parent.ink; font { family: Theme.sans; pixelSize: Theme.body } }
            MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "bar"; mesh.barSel = 0; mesh.airMenu() } }
        }
        Repeater {
            model: mesh.tabs
            Rectangle {
                readonly property bool current: mesh.zone === "bar" && mesh.barSel === index + 1
                readonly property bool sel: mesh.tab === modelData[0]
                width: tt.implicitWidth + Theme.px(18); height: Theme.px(26); radius: Theme.px(5); color: sel ? "#0d2230" : Theme.panel2
                border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : sel ? Theme.green2 : Theme.line
                Text { id: tt; anchors.centerIn: parent; text: modelData[1] + (index === 0 && mesh.unread ? "  " + mesh.unread : ""); color: parent.sel ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                MouseArea { anchors.fill: parent; onClicked: { mesh.tab = modelData[0]; mesh.zone = "bar"; mesh.barSel = index + 1 } }
            }
        }
    }
    Item {
        id: body
        anchors { left: parent.left; right: parent.right; top: bar.bottom; bottom: parent.bottom; margins: Theme.px(8); topMargin: Theme.px(6) }

        // ---------------------------------------------------------------- Chats
        Item {
            anchors.fill: parent; visible: mesh.tab === "chats"
            Pane {
                id: thPane
                width: Theme.px(270); height: parent.height
                border.width: mesh.zone === "list" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "list" ? Theme.amber : Theme.line
                ListView {
                    id: thList
                    anchors { fill: parent; margins: Theme.px(3) }
                    clip: true; interactive: false; model: mesh.threads
                    currentIndex: mesh.thSel
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Row2 {
                        width: thList.width
                        m: modelData.mesh; name: mesh.threadTitle(modelData) + (modelData.private ? " (private)" : ""); side: mesh.mAgo(modelData.last)
                        l2: String(modelData.prev || (modelData.kind === "dm" ? "direct messages" : "no messages yet"))
                        current: mesh.thSel === index; strong: !!modelData.unread || modelData.id === mesh.thread; count: modelData.unread || 0
                        MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "list"; mesh.thSel = index; mesh.openThread(modelData.id) } }
                    }
                }
                Text { visible: !mesh.threads.length; x: Theme.px(10); y: Theme.px(10); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap; text: mesh.d ? "No conversation yet." : mesh.airText; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            }
            Pane {
                anchors { left: thPane.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
                Row {
                    id: ttl
                    x: Theme.px(10); y: Theme.px(7); spacing: Theme.px(6)
                    Badge { m: mesh.cur ? mesh.cur.mesh : ""; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: mesh.cur ? String(mesh.cur.name) + (mesh.cur.private ? " (private)" : "") + (mesh.cur.scope ? " · region " + mesh.cur.scope : "") : "Chats"; textFormat: Text.PlainText; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead; bold: true } }
                    Text {
                        anchors.baseline: parent.children[1].baseline; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                        text: { var t = mesh.cur, e = mesh.curEng, m = mesh.mOf(mesh.thread); return !t ? "" : e && e.on ? (t.kind === "dm" ? "direct · " : "channel · ") + mesh.meshName[m] + " on the air" : mesh.meshName[m] + " is off the air: history only" }
                    }
                }
                ListView {
                    id: ml
                    x: Theme.px(8); y: Theme.px(30); width: parent.width - Theme.px(16); height: comp.y - y - Theme.px(6)
                    clip: true; interactive: false; spacing: Theme.px(5)
                    model: mesh.shown
                    onCountChanged: if (mesh.msgSel < 0) positionViewAtEnd()
                    readonly property int want: mesh.msgSel
                    onWantChanged: if (want >= 0) positionViewAtIndex(want, ListView.Contain); else positionViewAtEnd()
                    delegate: Item {
                        readonly property var x_: modelData
                        readonly property var orig: x_.reply ? (mesh.byPkt[x_.reply] || null) : null
                        readonly property bool react: !!(x_.emoji && orig)
                        readonly property string who: x_.out ? "me" : String(x_.name || x_.from || "?")
                        width: ml.width; height: bub.height
                        Rectangle {
                            id: bub
                            x: parent.x_.out ? parent.width - width : 0
                            width: Math.min(parent.width * 0.82, Math.max(bc.implicitWidth, Theme.px(120)) + Theme.px(16)); height: bc.height + Theme.px(10); radius: Theme.px(6)
                            color: parent.x_.out ? "#0e1f2c" : "#0a1620"
                            border.width: mesh.msgSel === index ? Theme.px(2) : Theme.hair; border.color: mesh.msgSel === index ? Theme.amber : "#1e3e4c"
                            Column {
                                id: bc
                                x: Theme.px(8); y: Theme.px(5); width: parent.width - Theme.px(16); spacing: Theme.px(1)
                                Text { visible: !parent.parent.parent.x_.out && !parent.parent.parent.react; text: parent.parent.parent.who; textFormat: Text.PlainText; color: mesh.nameColor(text); font { family: Theme.sans; pixelSize: Theme.small; bold: true } }
                                Text {
                                    visible: !!parent.parent.parent.orig && !parent.parent.parent.react
                                    width: Math.min(implicitWidth, ml.width * 0.82 - Theme.px(16)); elide: Text.ElideRight; textFormat: Text.PlainText; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                                    text: parent.parent.parent.orig ? "↪ " + (parent.parent.parent.orig.name || "") + ": " + parent.parent.parent.orig.text : ""
                                }
                                Text {
                                    width: Math.min(implicitWidth, ml.width * 0.82 - Theme.px(16)); wrapMode: Text.Wrap; textFormat: Text.PlainText
                                    color: parent.parent.parent.react ? Theme.muted : Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                                    text: { var it = parent.parent.parent; return it.react ? it.who + " reacted " + it.x_.text + " to “" + String(it.orig.text).slice(0, 40) + "”" : String(it.x_.text) }
                                }
                                Text {
                                    visible: !parent.parent.parent.react
                                    color: { var s = String(parent.parent.parent.x_.status || ""); return s.indexOf("failed") === 0 ? Theme.red : Theme.muted } font { family: Theme.mono; pixelSize: Theme.tiny }
                                    text: {
                                        var x = parent.parent.parent.x_, s = String(x.status || "")
                                        var mark = !x.out ? "" : s === "sending" ? "…" : s === "delivered" ? "✓✓" : s === "heard" ? "✓·" : s.indexOf("failed") === 0 ? "✗ " + (s.slice(7) || "failed") : "✓"
                                        var route = x.out || !mesh.has(x.hops) ? "" : x.hops === 0 ? "direct" : x.hops + " hop" + (x.hops === 1 ? "" : "s")
                                        return mesh.join([mesh.hm(x.t), route, !x.out && mesh.has(x.snr) ? "SNR " + (+x.snr).toFixed(1) : ""]) + (mark ? " " + mark : "")
                                    }
                                }
                            }
                        }
                    }
                }
                Text {
                    visible: !mesh.shown.length
                    x: Theme.px(12); y: Theme.px(40); width: parent.width - Theme.px(24); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                    text: { var t = mesh.cur, e = mesh.curEng, m = mesh.mOf(mesh.thread)
                        return !t ? (mesh.d ? "No conversation yet." : "") : (t.kind === "dm" ? "No messages with " + t.name + " yet." : "No messages on " + t.name + " yet.")
                            + (e && e.on ? " A on the conversation, then type; A sends." : " " + mesh.meshName[m] + " is off the air: switch it on with the button at the top.") }
                }
                Rectangle {
                    id: comp
                    x: Theme.px(8); width: parent.width - Theme.px(16); height: Theme.px(30); y: parent.height - height - Theme.px(8); radius: Theme.px(5); color: Theme.panel3
                    border.width: mesh.zone === "compose" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "compose" ? Theme.amber : Theme.line
                    Text {
                        id: rp
                        x: Theme.px(8); anchors.verticalCenter: parent.verticalCenter; color: Theme.amber; font { family: Theme.sans; pixelSize: Theme.small }
                        text: mesh.reply && mesh.reply.thread === mesh.thread ? "↪ " + mesh.reply.name + " " : ""
                    }
                    Text {
                        id: cnt
                        anchors { right: parent.right; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                        readonly property int n: mesh.bytes(mesh.draft)
                        readonly property int max: mesh.curEng ? mesh.curEng.max : 200
                        text: mesh.thread !== "" ? n + "/" + max : ""; color: n > max ? Theme.red : Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
                    }
                    Text {
                        anchors { left: rp.right; right: cnt.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                        elide: Text.ElideLeft; textFormat: Text.PlainText; font { family: Theme.sans; pixelSize: Theme.lead }
                        color: mesh.draft !== "" || mesh.zone === "compose" ? Theme.text : Theme.muted
                        text: { var t = mesh.cur, e = mesh.curEng, m = mesh.mOf(mesh.thread)
                            if (mesh.draft !== "" || mesh.zone === "compose") return mesh.draft + (mesh.zone === "compose" ? "▏" : "")
                            return !t ? "Pick a conversation" : e && e.on ? "Message " + t.name + " · A sends" : "A sends after putting " + mesh.meshName[m] + " on the air" }
                    }
                }
            }
        }

        // ---------------------------------------------------------------- Nodes
        Item {
            anchors.fill: parent; visible: mesh.tab === "nodes"
            Pane {
                id: ndPane
                width: Theme.px(330); height: parent.height
                border.width: mesh.zone === "list" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "list" ? Theme.amber : Theme.line
                Text { x: Theme.px(10); y: Theme.px(7); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny } text: "◀ SHOW: " + mesh.label(mesh.filters, mesh.filter).toUpperCase() + " (" + mesh.nodeList.length + ")" }
                Text { anchors { right: parent.right; rightMargin: Theme.px(10) } y: Theme.px(7); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny } text: "BY: " + mesh.label(mesh.sorts, mesh.sort).toUpperCase() + " ▶" }
                ListView {
                    id: ndList
                    x: Theme.px(3); y: Theme.px(26); width: parent.width - Theme.px(6); height: parent.height - y - Theme.px(4)
                    clip: true; interactive: false; model: mesh.nodeList
                    currentIndex: mesh.nodeSel
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Row2 {
                        width: ndList.width
                        m: modelData.mesh; name: (modelData.fav ? "★ " : "") + modelData.name + (modelData.ignored ? " ⊘" : ""); side: mesh.mAgo(modelData.last)
                        l2: mesh.join([mesh.human(modelData.kind), !mesh.has(modelData.hops) ? "" : modelData.hops === 0 ? "direct" : modelData.hops + " hops", mesh.has(modelData.snr) ? "SNR " + (+modelData.snr).toFixed(1) : "", mesh.distText(mesh.dist(modelData))])
                        current: mesh.nodeSel === index
                        MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "list"; mesh.nodeSel = index; mesh.nodeKey = modelData.id } }
                    }
                }
                Text {
                    visible: !mesh.nodeList.length
                    x: Theme.px(10); y: Theme.px(32); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                    text: mesh.filter === "all" ? "No nodes heard yet. MeshCore nodes appear when they advert; Meshtastic ones with their node info." : "None with this filter."
                }
            }
            Pane {
                anchors { left: ndPane.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
                Column {
                    x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); spacing: Theme.px(2)
                    Row {
                        visible: !!mesh.node; spacing: Theme.px(6)
                        Badge { m: mesh.node ? mesh.node.mesh : ""; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: mesh.node ? (mesh.node.fav ? "★ " : "") + mesh.node.name : ""; textFormat: Text.PlainText; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead; bold: true } }
                    }
                    Repeater { model: mesh.nodeRows; KV { width: parent.width; k: modelData[0]; v: String(modelData[1]) } }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; topPadding: Theme.px(6); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                        text: !mesh.node ? "▲▼ moves through the nodes; their details show here. A: message, favourite, telemetry and more."
                            : "A on the node: message, favourite, " + (mesh.node.mesh === "mt" ? "traceroute, telemetry, position, ignore, remove." : "telemetry.")
                    }
                }
            }
        }

        // ---------------------------------------------------------------- Map
        Item {
            anchors.fill: parent; visible: mesh.tab === "map"
            Pane {
                id: mpPane
                width: Theme.px(250); height: parent.height
                border.width: mesh.zone === "list" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "list" ? Theme.amber : Theme.line
                ListView {
                    id: mpList
                    anchors { fill: parent; margins: Theme.px(3) }
                    clip: true; interactive: false; model: mesh.mapList
                    currentIndex: mesh.mapSel
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Row2 {
                        width: mpList.width
                        m: modelData.mesh; name: modelData.name; side: modelData.t ? mesh.mAgo(modelData.t) : ""; l2: modelData.l2; current: mesh.mapSel === index
                        MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "list"; mesh.mapSel = index; mesh.mapDone = true; map.setView(modelData.lat, modelData.lon, 13) } }
                    }
                }
                Text { visible: !mesh.mapList.length; x: Theme.px(10); y: Theme.px(10); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap; text: "No node has shared a position yet."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            }
            Pane {
                anchors { left: mpPane.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
                MapView {
                    id: map
                    anchors { fill: parent; margins: Theme.hair }
                    server: hub.address
                    unit: Theme.u
                    marks: mesh.tab !== "map" ? [] : mesh.mapList.map(function (n, i) {
                        return {key: n.id, lat: n.lat, lon: n.lon, shape: n.id === "kit" ? "diamond" : "dot", rot: 0, color: n.id === "kit" ? "#ffb21e" : n.mesh === "mc" ? "#4fc3ff" : "#4dff88", label: n.name, sel: i === mesh.mapSel} })
                    onPicked: function (key) { for (var i = 0; i < mesh.mapList.length; i++) if (mesh.mapList[i].id === key) mesh.mapSel = i }
                }
            }
        }

        // ---------------------------------------------------------------- Packets
        Item {
            anchors.fill: parent; visible: mesh.tab === "packets"
            Pane {
                id: pkPane
                width: Theme.px(360); height: parent.height
                border.width: mesh.zone === "list" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "list" ? Theme.amber : Theme.line
                Text { x: Theme.px(10); y: Theme.px(7); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny } text: "SHOW: " + ({both: "BOTH MESHES", mc: "MESHCORE", mt: "MESHTASTIC"}[mesh.pkMesh]) + " (" + mesh.pkList.length + ")" }
                ListView {
                    id: pkLv
                    x: Theme.px(3); y: Theme.px(26); width: parent.width - Theme.px(6); height: parent.height - y - Theme.px(4)
                    clip: true; interactive: false; model: mesh.pkList
                    currentIndex: mesh.pkSel
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Row2 {
                        width: pkLv.width
                        m: modelData.m; name: mesh.human(String(modelData.type || modelData.port || "?").replace(/_APP$/, "")); side: modelData.t ? mesh.hms(modelData.t) : ""
                        l2: mesh.join([(modelData.from ? mesh.pkName(modelData.m, modelData.from) : "") + (modelData.to && modelData.to !== "^all" ? " → " + mesh.pkName(modelData.m, modelData.to) : modelData.to === "^all" ? " → all" : ""),
                                       modelData.route ? mesh.human(String(modelData.route)) : "", mesh.has(modelData.hops) ? modelData.hops + " hops" : "", mesh.has(modelData.snr) ? "SNR " + (+modelData.snr).toFixed(1) : "", mesh.has(modelData.rssi) ? modelData.rssi + " dBm" : ""])
                        current: mesh.pkSel === index
                        MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "list"; mesh.pkSel = index } }
                    }
                }
                Text { visible: !mesh.pkList.length; x: Theme.px(10); y: Theme.px(32); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap; text: "No packets yet. The mesh on the air lists what its radio hears here."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            }
            Pane {
                anchors { left: pkPane.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
                clip: true
                Column {
                    x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); spacing: Theme.px(2)
                    Row {
                        visible: mesh.pkRows.length > 0; spacing: Theme.px(6)
                        Badge { m: mesh.pkList[mesh.pkSel] ? mesh.pkList[mesh.pkSel].m : ""; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: { var p = mesh.pkList[mesh.pkSel]; return p ? mesh.human(String(p.type || p.port || "?")) : "" } textFormat: Text.PlainText; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead; bold: true } }
                    }
                    Repeater { model: mesh.pkRows; KV { width: parent.width; k: modelData[0]; v: modelData[1] } }
                    Text {
                        visible: !mesh.pkRows.length
                        width: parent.width; wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                        text: "Everything the radio decodes, newest first: adverts, messages (encrypted ones as such), ACKs, routes. ▲▼ for the details."
                    }
                }
            }
        }

        // ---------------------------------------------------------------- Repeaters
        Item {
            anchors.fill: parent; visible: mesh.tab === "admin"
            Pane {
                id: adPane
                width: Theme.px(300); height: parent.height
                border.width: mesh.zone === "list" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "list" ? Theme.amber : Theme.line
                ListView {
                    id: adList
                    anchors { fill: parent; margins: Theme.px(3) }
                    clip: true; interactive: false; model: mesh.repeaters
                    currentIndex: mesh.admSel
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Row2 {
                        width: adList.width
                        m: "mc"; name: modelData.name + (modelData.admin ? " · logged in" : ""); side: mesh.mAgo(modelData.last); strong: modelData.id === mesh.admNode
                        l2: mesh.join([!mesh.has(modelData.hops) ? "" : modelData.hops === 0 ? "direct" : modelData.hops + " hops", mesh.has(modelData.snr) ? "SNR " + (+modelData.snr).toFixed(1) : "", mesh.distText(mesh.dist(modelData))])
                        current: mesh.admSel === index
                        MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "list"; mesh.admSel = index; mesh.admNode = modelData.id; mesh.adm = null; mesh.fetch() } }
                    }
                }
                Text {
                    visible: !mesh.repeaters.length
                    x: Theme.px(10); y: Theme.px(10); width: parent.width - Theme.px(20); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                    text: "No MeshCore repeaters or room servers heard yet. With MeshCore on the air, Settings › MeshCore › “Find repeaters nearby” asks them to answer."
                }
            }
            Pane {
                anchors { left: adPane.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height; clip: true
                Text {
                    visible: !mesh.admN
                    x: Theme.px(12); y: Theme.px(12); width: parent.width - Theme.px(24); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                    text: "Pick a repeater or room server on the left. Log in with its password (or as a guest) to read its status and send it commands. Passwords stay on this kit."
                }
                Column {
                    id: adCol
                    visible: !!mesh.admN
                    x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); spacing: Theme.px(4)
                    Row { spacing: Theme.px(6); Badge { m: "mc"; anchors.verticalCenter: parent.verticalCenter } Text { text: mesh.admN ? String(mesh.admN.name) : ""; textFormat: Text.PlainText; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead; bold: true } } }
                    KV { width: parent.width; k: "Login"; v: mesh.admLogin ? (mesh.admLogin.admin ? "admin" : mesh.admLogin.guest ? "guest" : "user") + " · since " + mesh.mAgoText(mesh.admLogin.since) : "not logged in" }
                    KV { width: parent.width; k: "Saved password"; v: mesh.admA && mesh.admA.saved ? "yes (kept on this kit)" : "no" }
                    Flow {
                        width: parent.width; spacing: Theme.px(5); topPadding: Theme.px(3)
                        Repeater {
                            model: mesh.admActs
                            Rectangle {
                                readonly property bool current: mesh.zone === "acts" && mesh.actSel === index
                                width: al.implicitWidth + Theme.px(18); height: Theme.px(26); radius: Theme.px(5); color: Theme.panel2
                                border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : modelData[2] === "stop" ? Theme.red : modelData[2] === "go" ? Theme.green2 : Theme.line
                                Text { id: al; anchors.centerIn: parent; text: modelData[1]; color: modelData[2] === "stop" ? Theme.red : modelData[2] === "go" ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                                MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "acts"; mesh.actSel = index; mesh.admDo(modelData[0]) } }
                            }
                        }
                    }
                    Text { visible: mesh.admBusy; text: "Waiting for the repeater…"; color: Theme.amber; font { family: Theme.sans; pixelSize: Theme.small } }
                    Text { visible: !(mesh.eng("mc") && mesh.eng("mc").on); text: "MeshCore is off the air: switch it on to log in."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                    Rectangle {
                        width: parent.width; height: Math.max(Theme.px(60), adCol.parent.height - y - Theme.px(18)); radius: Theme.px(4); color: Theme.panel3; border.width: Theme.hair; border.color: Theme.line2; clip: true
                        Text {
                            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Theme.px(6) }
                            wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small }
                            text: { var l = mesh.admA && mesh.admA.log ? mesh.admA.log : []
                                return l.length ? l.slice(-30).map(function (x) { return "> " + x.cmd + "\n" + (x.reply || (x.ok ? "ok" : "no answer")) }).join("\n") : "The console shows each command and its answer." }
                        }
                    }
                }
            }
        }

        // ---------------------------------------------------------------- Settings
        Item {
            anchors.fill: parent; visible: mesh.tab === "set"
            Pane {
                id: sePane
                width: Theme.px(270); height: parent.height
                border.width: mesh.zone === "list" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "list" ? Theme.amber : Theme.line
                ListView {
                    id: seList
                    anchors { fill: parent; margins: Theme.px(3) }
                    clip: true; interactive: false; model: mesh.secs
                    currentIndex: mesh.secSel
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Item {
                        width: seList.width; height: Theme.px(25)
                        Rectangle { anchors.fill: parent; visible: mesh.secSel === index; color: Theme.selBg }
                        Rectangle { width: Theme.px(3); height: parent.height; color: mesh.secSel === index ? Theme.amber : "transparent" }
                        Text { x: Theme.px(10); width: parent.width - Theme.px(16); anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; text: modelData[1]
                               color: modelData[0] === mesh.sec ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.body; bold: modelData[0] === mesh.sec } }
                        MouseArea { anchors.fill: parent; onClicked: { mesh.zone = "list"; mesh.secSel = index; mesh.pickSec(modelData[0]) } }
                    }
                }
            }
            Pane {
                anchors { left: sePane.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
                border.width: mesh.zone === "rows" ? Theme.px(2) : Theme.hair; border.color: mesh.zone === "rows" ? Theme.amber : Theme.line
                ListView {
                    id: rowLv
                    anchors { fill: parent; margins: Theme.px(6) }
                    clip: true; interactive: false; spacing: Theme.px(3); model: mesh.setRows
                    readonly property int want: mesh.setPicks.length ? mesh.setPicks[Math.min(mesh.rowSel, mesh.setPicks.length - 1)] : 0
                    onWantChanged: positionViewAtIndex(mesh.rowSel === 0 ? 0 : want, ListView.Contain)
                    delegate: Item {
                        readonly property bool pick: modelData.kind === "row" || modelData.kind === "act"
                        readonly property bool current: mesh.zone === "rows" && rowLv.want === index && pick
                        width: rowLv.width; height: pick ? Theme.px(27) : ht.height + Theme.px(4)
                        Rectangle {
                            visible: parent.pick; anchors.fill: parent; radius: Theme.px(5); color: Theme.panel2
                            border.width: parent.current ? Theme.px(2) : Theme.hair; border.color: parent.current ? Theme.amber : modelData.kind === "act" ? Theme.green2 : Theme.line
                        }
                        Text { id: rv; visible: parent.pick; anchors { right: parent.right; rightMargin: Theme.px(9); verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, parent.width * 0.55); elide: Text.ElideRight; textFormat: Text.PlainText
                               text: modelData.v; color: modelData.locked ? Theme.muted : parent.current ? Theme.amber : Theme.text; font { family: Theme.mono; pixelSize: Theme.body } }
                        Text { visible: parent.pick; anchors { left: parent.left; leftMargin: Theme.px(9); right: rv.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter } elide: Text.ElideRight; textFormat: Text.PlainText
                               text: modelData.k; color: modelData.kind === "act" ? Theme.green : Theme.muted; font { family: Theme.sans; pixelSize: Theme.body } }
                        Text { id: ht; visible: !parent.pick; x: Theme.px(4); width: parent.width - Theme.px(8); wrapMode: Text.WordWrap; textFormat: Text.PlainText; text: modelData.k
                               color: modelData.kind === "sub" ? Theme.amber : Theme.muted; font { family: modelData.kind === "sub" ? Theme.mono : Theme.sans; pixelSize: modelData.kind === "sub" ? Theme.tiny : Theme.small; letterSpacing: modelData.kind === "sub" ? 1.2 * Theme.u : 0 } }
                        MouseArea { anchors.fill: parent; enabled: parent.pick; onClicked: { var at = mesh.setPicks.indexOf(index); if (at >= 0) { mesh.zone = "rows"; mesh.rowSel = at; mesh.rowEdit(modelData.key, 0) } } }
                    }
                }
            }
        }
    }
}
