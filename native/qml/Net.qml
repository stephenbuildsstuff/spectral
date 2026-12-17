// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Network: what is on the link this kit is on. Four scans, from a quick look to a deep one, the devices they
// found with what each is and why it is flagged, and the draft report the kit writes from them.
// netscan.py on the kit keeps the rules, not this screen: at most 500 packets a second (half that on Speed:
// gentle), no sign-in tries, no weakness tests, the never-touch list and this kit itself left out. Every scan
// asks first, in the page's own words, and the box opens on Cancel. Nothing is sent before that.
Item {
    id: net
    property var st: ({})
    property var dialogs: null
    property bool live: false
    signal back()
    signal say(string message, bool bad)

    readonly property var n: st.net || null
    readonly property var run: n && n.run && n.run.state === "running" ? n.run : null
    property string sel: ""                      // the link being looked at
    readonly property var link: { var l = n ? (n.links || []) : []; for (var i = 0; i < l.length; i++) if (l[i].iface === sel) return l[i]; return null }
    readonly property var kase: n && n.sel === sel ? n.case : null
    property var found: null                     // /api/net/case: the devices it holds
    property string caseId: ""
    property double rev: -1
    property bool busy: false
    property bool gentle: false
    property int reach: 1
    property string also: ""
    property var marks: []                       // devices marked for the deep scan
    property var auto_: []                       // flagged ones are marked once, and not again if unmarked by hand
    property var deepSeen: []
    property string zone: "rows"                 // "rows", "list", "detail" or "report"
    property string rowId: "quick"
    property int sel_: 0
    property string selKey: ""
    property var devCache: ({})
    property string report: ""

    readonly property var tiers: ({quick: "Quick scan", profile: "Profile scan", deep: "Deep scan", others: "Other subnets", inside: "Look inside"})
    function has(v) { return v !== undefined && v !== null }
    function two(x) { return (x < 10 ? "0" : "") + x }
    function clock(t) { var d = new Date(t * 1000), h = d.getHours(); return (h % 12 || 12) + ":" + two(d.getMinutes()) + (h < 12 ? " AM" : " PM") }
    function plural(x, w) { return (x || 0) + " " + w + ((x || 0) === 1 ? "" : "s") }
    function ipNum(a) { var p = String(a).split("."), v = 0; for (var i = 0; i < p.length; i++) v = v * 256 + (+p[i]); return v }
    function marked(ip) { return marks.indexOf(ip) >= 0 }
    function rateNow() { return n ? (gentle ? n.rate[1] : n.rate[0]) : 0 }
    function reachText() { return reach === 1 ? "The probes pass this network's own router and no other." : "The probes may pass " + reach + " routers: only if every router on the way belongs to the site." }

    onNChanged: {
        if (!n) return
        if (sel === "" || !(n.links || []).some(function (l) { return l.iface === net.sel })) sel = n.sel || ""
        if (!live) return
        var c = kase
        if (!c) { if (found) { found = null; rev = -1; caseId = ""; devCache = ({}) } return }
        if ((c.id !== caseId || c.rev > rev) && !busy) {
            busy = true
            var want = sel
            hub.get("/api/net/case?iface=" + encodeURIComponent(want), function (d) {
                net.busy = false
                if (!d || !d.devices || want !== net.sel) return
                if (d.id !== net.caseId) { net.marks = []; net.auto_ = []; net.deepSeen = []; net.selKey = ""; net.devCache = ({}) }
                net.found = d; net.rev = d.rev; net.caseId = d.id
                net.syncMarks()
            })
        }
    }
    function syncMarks() {                       // a flagged device is marked for the deep scan once; a finished one is unmarked once
        var d = found, max = (n && n.max_deep) || 16, i
        if (!d) return
        var ok = {}, m = marks.slice(), a = auto_.slice(), seen = deepSeen.slice()
        ;(d.devices || []).forEach(function (x) { if (!x.kit) ok[x.ip] = true })
        m = m.filter(function (ip) { return ok[ip] })
        var byFlags = (d.devices || []).slice().sort(function (p, q) { return q.flags - p.flags })
        for (i = 0; i < byFlags.length; i++) {
            var x = byFlags[i]
            if (x.deep) { if (seen.indexOf(x.ip) < 0) { seen.push(x.ip); var at = m.indexOf(x.ip); if (at >= 0) m.splice(at, 1) } continue }
            if (x.flags && !x.kit && a.indexOf(x.ip) < 0) { a.push(x.ip); if (m.length < max) m.push(x.ip) }
        }
        marks = m; auto_ = a; deepSeen = seen
    }

    // ---------------------------------------------------------------- the rows
    readonly property var rows: {
        var L = link, c = kase, d = found, r = run, out = []
        var kind = !L ? "Network" : L.kind === "lab" ? "Lab range" : L.kind === "wifi" ? "Wi-Fi" : "Ethernet"
        out.push({id: "link", k: kind, v: L ? String(L.scope) : "not connected", cls: ""})
        var txt = ({quick: c ? c.counts.devices + " found" : "A ▶", profile: c && c.counts.flagged ? c.counts.flagged + " flagged" : "A ▶",
                    deep: marks.length ? marks.length + " marked" : "none marked", others: d && d.others ? d.others.answering.length + " answer" : "A ▶"})
        ;[["quick", "1 · Quick scan"], ["profile", "2 · Profile scan"], ["deep", "3 · Deep scan"], ["others", "4 · Other subnets"]].forEach(function (t) {
            var mine = !!r && (r.kind === t[0] || (t[0] === "others" && r.kind === "inside"))
            out.push({id: t[0], k: t[1], v: mine ? "■ " + Math.round(r.pct || 0) + "%" : txt[t[0]],
                      cls: mine ? "run" : !L || (!!r) ? "dim" : (t[0] === "profile" && !!(c && c.counts.flagged)) || (t[0] === "deep" && marks.length) ? "hot" : ""})
        })
        out.push({id: "speed", k: "Speed", v: n ? (gentle ? "gentle · " + n.rate[1] + "/s" : "normal · " + n.rate[0] + "/s") : "", cls: ""})
        out.push({id: "reach", k: "Reach", v: reach === 1 ? "own router" : "past " + reach + " routers", cls: reach > 1 ? "hot" : ""})
        out.push({id: "report", k: "Report", v: c ? "A shows the draft" : "after a scan", cls: c ? "" : "dim"})
        var held = n ? (n.held || 0) : 0
        out.push({id: "vault", k: "Job vault", v: !n ? "" : n.vault === "none" ? "none" : n.vault === "closed" ? "closed · A unlocks" : held ? "open · A keeps " + held : "open",
                  cls: n && n.vault === "open" && held ? "hot" : ""})
        if (n && has(n.lab)) out.push({id: "lab", k: "Lab link", v: n.lab ? "ON · A unlinks" : "off · A links", cls: n.lab ? "hot" : ""})
        return out
    }
    readonly property int rowAt: { for (var i = 0; i < rows.length; i++) if (rows[i].id === rowId) return i; return 0 }

    // ---------------------------------------------------------------- the status lines
    readonly property var status: {              // [one, two, bad, warn, pct]
        var L = link, c = kase, r = run
        if (!n) return [hub.meta.net === false ? "The Network tools are not installed on this kit." : st.net_err ? "The Network screen has a problem: " + st.net_err : "Looking at the links…", "", false, false, -1]
        var kept = c ? (c.where === "vault" ? "results kept in the job vault" : "results in memory only: gone at power off") : ""
        if (n.never_err) return [String(n.never_err), "No scan starts until that is fixed.", true, false, -1]
        if (!L) return ["Not connected. Join a Wi-Fi network or plug in Ethernet, then scan.", "", false, false, -1]
        if (r) return [(tiers[r.kind] || r.kind).toUpperCase() + (r.steps > 1 ? " · step " + r.step + " of " + r.steps : "") + " · " + (r.label || "starting"),
                       [r.task, Math.round(r.pct || 0) + "%", has(r.found) ? r.found + " found" : "", "at most " + (r.rate || n.rate[0]) + " packets a second"].filter(function (x) { return x }).join(" · "),
                       false, false, Math.max(1, Math.min(100, r.pct || 0))]
        var last = n.run && n.run.net === L.net ? n.run : null
        var where = L.label + (L.name ? " “" + L.name + "”" : "") + " · " + L.scope + (L.capped ? " (part of " + L.net + ")" : "") + " · this kit " + L.addr
        if (last && last.state === "failed") return [(tiers[last.kind] || last.kind) + " not done: " + (last.err || "it stopped"), where, true, false, -1]
        if (last && last.ended) {
            var notes = (last.notes || []).join(" ")
            return [(tiers[last.kind] || last.kind) + (last.state === "stopped" ? " stopped " : " finished ") + clock(last.ended)
                    + (c ? ": " + plural(c.counts.devices, "device") + ", " + c.counts.flagged + " flagged" + (c.counts.deep ? ", " + c.counts.deep + " deep-scanned" : "") : ""),
                    [notes, kept].filter(function (x) { return x }).join(" · ") || where, false, !!notes, -1]
        }
        return [where, c ? plural(c.counts.devices, "device") + ", " + c.counts.flagged + " flagged · " + kept
                : "A on a scan starts it. Nothing is sent before that. " + n.never + (n.never === 1 ? " address" : " addresses") + " on the never-touch list.", false, false, -1]
    }

    // ---------------------------------------------------------------- the devices
    readonly property var items: {               // {key, kind: "dev" | "head" | "net", a, b, c, flag, ip, net}
        var d = found, out = []
        if (!d) return out
        function order(p, q) { return (q.flags - p.flags) || (net.ipNum(p.ip) - net.ipNum(q.ip)) }
        function dev(x) { return {key: "nd-" + x.ip, kind: "dev", a: String(x.ip), b: String(x.label), c: (net.marked(x.ip) ? "◆ " : "") + (x.deep ? "✓ " : "") + (x.flags ? "⚑" + x.flags : ""), flag: !!x.flags, ip: String(x.ip), net: ""} }
        ;(d.devices || []).filter(function (x) { return !x.other }).sort(order).forEach(function (x) { out.push(dev(x)) })
        var o = d.others
        if (o) {
            out.push({key: "h-others", kind: "head", a: "", b: "OTHER NETWORKS THAT ANSWER FROM HERE" + ((o.answering || []).length ? "" : ": NONE"), c: "", flag: false, ip: "", net: ""})
            ;(o.answering || []).forEach(function (a) {
                var cnt = a.inside ? (a.inside.hosts || []).length : null
                out.push({key: "nn-" + a.net, kind: "net", a: String(a.net), b: "", c: cnt === null ? "A looks inside" : net.plural(cnt, "device"), flag: false, ip: "", net: String(a.net)})
                ;(d.devices || []).filter(function (x) { return x.other && x.net === a.net }).sort(order).forEach(function (x) { out.push(dev(x)) })
            })
        }
        if ((d.left_out || []).length) out.push({key: "h-left", kind: "head", a: "", b: "Left out: " + d.left_out.join(", ") + " (never-touch list)", c: "", flag: false, ip: "", net: ""})
        return out
    }
    readonly property var picks: { var p = []; for (var i = 0; i < items.length; i++) if (items[i].kind !== "head") p.push(i); return p }
    onPicksChanged: {
        var at = -1
        for (var i = 0; i < picks.length; i++) if (items[picks[i]].key === selKey) at = i
        if (at >= 0) sel_ = at; else { sel_ = Math.min(sel_, Math.max(0, picks.length - 1)); if (picks.length && zone !== "rows") selKey = items[picks[sel_]].key }
        if (!picks.length && zone !== "rows" && zone !== "report") zone = "rows"
    }
    readonly property var item: picks.length ? items[picks[Math.min(sel_, picks.length - 1)]] : null
    readonly property string wantIp: item && item.kind === "dev" ? item.ip : ""
    onWantIpChanged: {
        var ip = wantIp
        if (ip === "" || devCache[caseId + "|" + rev + "|" + ip]) return
        hub.get("/api/net/dev?iface=" + encodeURIComponent(sel) + "&ip=" + ip, function (p) {
            if (!p || !p.ip) return
            var c = net.devCache, k = net.caseId + "|" + net.rev + "|" + p.ip
            c[k] = p; net.devCache = c
            net.devCacheRev++
        })
    }
    property int devCacheRev: 0
    readonly property var detail: {              // [[kind, text]]
        var o = [], it = item, d = found
        devCacheRev                              // this is read again when an answer arrives
        if (!d) return [["h4", "The scans"], ["t", "1 Quick finds the devices and checks 100 common ports."], ["t", "2 Profile looks at each device and flags the ones that deserve a closer look."],
                        ["t", "3 Deep checks every port of the marked devices."], ["t", "4 Other subnets shows which other networks answer from here."], ["h4", "Always"],
                        ["small", "At most 500 packets a second. No sign-in tries and no weakness tests. The addresses on the never-touch list and this kit itself are left out. Other subnets: the probes pass this network's own router only, unless Reach is raised."]]
        if (!it) return [["small", "▶ goes to the devices; ▶ again to these details."]]
        if (it.kind === "net") {
            var a = null, ans = (d.others && d.others.answering) || []
            for (var j = 0; j < ans.length; j++) if (ans[j].net === it.net) a = ans[j]
            o.push(["h3", it.net])
            o.push(["t", a && a.inside ? net.plural((a.inside.hosts || []).length, "device") + " answered inside it" : "Answers from here. A looks inside it (it asks first)."])
            if (a && (a.answered || []).length) o.push(["small", "answered: " + a.answered.join(", ")])
            return o
        }
        var p = devCache[caseId + "|" + rev + "|" + it.ip]
        if (!p) return [["h3", it.ip], ["small", "reading…"]]
        var x = null
        ;(d.devices || []).forEach(function (v) { if (v.ip === p.ip) x = v })
        var what = String(p.guess || "not identified") + (p.confidence === "likely" ? " (likely)" : p.confidence === "guess" ? " (a guess)" : "")
        var facts = [p.router ? "the router of this network" : "", p.maker ? "maker: " + p.maker : "", (p.names || []).length ? "names itself: " + p.names.join(", ") : "",
                     p.model ? "model: " + p.model : "", p.firmware ? "firmware: " + p.firmware : "", p.os ? "system (a guess): " + p.os : "", p.other ? "in another network: " + p.net : ""].filter(function (v) { return v })
        o.push(["h3", String(p.ip)], ["t", what])
        if (facts.length) o.push(["small", facts.join(" · ")])
        if ((p.flags || []).length) { o.push(["h4", "Why it is flagged"]); p.flags.forEach(function (f) { o.push(["flag", "⚑ " + f]) }) }
        o.push(["h4", "Open ports"])
        if ((p.ports || []).length) p.ports.forEach(function (q) { o.push(["mono", q.port + "/" + q.proto + "  " + (q.name || "") + "  " + ((q.product || "") + " " + (q.version || "")).trim()]) })
        else o.push(["small", x && x.looked ? "none seen" : "not checked yet"])
        if ((p.says || []).length) { o.push(["h4", "Says about itself"]); p.says.forEach(function (v) { o.push(["small", String(v)]) }) }
        o.push(["h4", "Deep scan"], ["small", p.deep ? "done" : net.marked(p.ip) ? "marked ◆: start “3 · Deep scan”" : "A marks this device for it"])
        return o
    }

    // ---------------------------------------------------------------- pressing
    function start(t) {
        var L = link
        if (!L) { say("Not connected to a network.", true); return }
        if (n.never_err) { say(String(n.never_err), true); return }
        var cap = "At most " + rateNow() + " packets a second. No sign-in tries, no weakness tests."
        var where = L.scope + (L.capped ? " (the part of " + L.net + " around this kit)" : "")
        function go(extra) { var o = {a: "net_scan", kind: t, iface: L.iface, gentle: net.gentle}; for (var k in (extra || {})) o[k] = extra[k]; hub.act(o) }
        if (t === "quick") dialogs.confirm("Quick scan of " + where + "?", "Finds the devices and checks their 100 most common ports. " + cap + " Under a minute for a small network.", function () { go() })
        else if (t === "profile") dialogs.confirm("Profile scan of " + where + "?", "Finds the devices, then looks at each: 1,000 ports, what software answers, a system guess. " + cap + " A few minutes for 20 devices.", function () { go() })
        else if (t === "deep") {
            var list = marks.slice().sort(function (a, b) { return net.ipNum(a) - net.ipNum(b) })
            if (!list.length) { say("No device is marked. A on a device in the list marks it; flagged ones are marked for you.", true); return }
            dialogs.confirm("Deep scan of " + plural(list.length, "device") + "?", list.join(", ") + ". All 65,535 ports, a full version check and safe scripts on each. " + cap + " About 4 to 6 minutes per device.", function () { go({targets: list}) })
        } else {
            if (!L.gw) { say("This link has no router: there are no other networks to try from here.", true); return }
            dialogs.prompt("Look for other networks from here?", "Tries the usual router addresses of about 1,800 private ranges. " + reachText() + " " + cap
                           + " About 3 minutes. Ranges to look into as well can be typed, for example 10.20.30.0/24.", also, function (v) {
                net.also = String(v || "").trim()
                go({reach: net.reach, also: net.also === "" ? [] : net.also.split(/[\s,;]+/).filter(function (x) { return x })}) })
        }
    }
    function inside(range) {
        var L = link
        if (!L) return
        if (run) { say("A scan is running: stop it first.", true); return }
        dialogs.confirm("Look inside " + range + "?", "Searches it for devices and checks 32 telling ports on those found. Only if this range belongs to the site. " + reachText() + " At most " + rateNow() + " packets a second.",
                        function () { hub.act({a: "net_scan", kind: "inside", iface: L.iface, gentle: net.gentle, reach: net.reach, range: range}) })
    }
    function mark(ip) {
        var d = found, x = null, max = (n && n.max_deep) || 16
        ;((d && d.devices) || []).forEach(function (v) { if (v.ip === ip) x = v })
        if (!x || x.kit) return
        var m = marks.slice(), at = m.indexOf(ip)
        if (at >= 0) m.splice(at, 1)
        else if (m.length >= max) { say("At most " + max + " devices in one deep run.", true); return }
        else m.push(ip)
        marks = m
        if (auto_.indexOf(ip) < 0) auto_ = auto_.concat([ip])
    }
    function showReport() {
        if (!kase) { say("Nothing to report yet: run a scan first.", true); return }
        var want = sel
        hub.act({a: "net_report", iface: want}, function (r) {
            if (!r || !r.ok) return
            hub.getText("/api/net/report?iface=" + encodeURIComponent(want), function (html) {
                if (!html) { net.say("The draft could not be read.", true); return }
                net.report = html; net.zone = "report"; rep.contentY = 0
            })
        })
    }
    function press(id) {
        var r = run
        if (id === "link") {
            var l = (n && n.links) || []
            if (l.length > 1) {
                var at = -1
                for (var i = 0; i < l.length; i++) if (l[i].iface === sel) at = i
                sel = l[(at + 1) % l.length].iface
                found = null; caseId = ""; rev = -1; selKey = ""; marks = []; auto_ = []; deepSeen = []; devCache = ({})
            } else say(l.length ? "This is the only connected network." : "Not connected to a network.", false)
        }
        else if (id === "quick" || id === "profile" || id === "deep" || id === "others") {
            var mine = !!r && (r.kind === id || (id === "others" && r.kind === "inside"))
            if (mine) hub.act({a: "net_stop"})
            else if (r) say("A scan is running: stop it first (A on its red row).", true)
            else start(id)
        }
        else if (id === "speed") gentle = !gentle
        else if (id === "reach") { reach = reach % 3 + 1; say(reach === 1 ? "Other subnets: the probes pass this network's own router only." : "Other subnets: the probes may pass " + reach + " routers. Only if they all belong to the site.", reach > 1) }
        else if (id === "report") showReport()
        else if (id === "vault") {
            if (n.vault === "open") { if (n.held) hub.act({a: "net_keep"}); else say("The job vault is open: results are kept there.", false) }
            else if (n.vault === "closed") hub.act({a: "net_vault"})
            else say("No job vault on this kit yet: results stay in memory until power off. To make one, in a terminal: sudo digi-jobvault create", false)
        }
        else if (id === "lab") {
            if (n.lab) hub.act({a: "net_lab", on: false})
            else dialogs.confirm("Link to the practice range?", "Opens the tunnel to the shop's lab targets (10.78.0.0/24). It works on the shop's own network only, and refuses while a customer job network is active.", function () { hub.act({a: "net_lab", on: true}) })
        }
    }
    function aOn(id) {                           // what A does on the row in hand
        if (id === "quick" || id === "profile" || id === "deep" || id === "others") {
            var r = run
            return !!r && (r.kind === id || (id === "others" && r.kind === "inside")) ? "stop this scan" : r ? "a scan is running" : "start (asks first)"
        }
        return aWord[id] || "press"
    }
    readonly property var aWord: ({link: "next link", speed: "gentle or normal", reach: "how far the probes may go", report: "show the draft", vault: "open it, or keep the results", lab: "link or unlink (asks)"})
    readonly property var keys: zone === "report" ? [["▲▼", "scroll"], ["B", "close"], ["", "also saved as report.html in the case folder"]]
        : zone === "rows" ? [["A", aOn(rowId)], ["▲▼", "move"], ["▶", "devices"], ["B", "back"]]
        : zone === "list" ? [["A", item && item.kind === "net" ? "look inside it (asks)" : "mark for the deep scan"], ["▲▼", "move"], ["◀", "rows"], ["▶", "details"], ["B", "back"]]
        : [["▲▼", "scroll"], ["◀", "the list"], ["B", "back"]]
    function key(name, text) {
        if (zone === "report") {
            if (name === "up" || name === "down") rep.scrollBy(name === "down" ? 90 : -90)
            else if (name === "pgup" || name === "pgdn") rep.scrollBy(name === "pgdn" ? 260 : -260)
            else if (name === "a" || name === "b" || name === "back") { zone = "rows"; report = "" }
            return
        }
        if (name === "b" || name === "back") { back(); return }
        if (zone === "rows") {
            if (name === "up") rowId = rows[Math.max(0, rowAt - 1)].id
            else if (name === "down") rowId = rows[Math.min(rows.length - 1, rowAt + 1)].id
            else if (name === "a") press(rowId)
            else if (name === "right") { if (picks.length) { zone = "list"; selKey = items[picks[sel_]].key } else zone = "detail" }
        } else if (zone === "list") {
            if (name === "up") sel_ = Math.max(0, sel_ - 1)
            else if (name === "down") sel_ = Math.min(picks.length - 1, sel_ + 1)
            else if (name === "pgup") sel_ = Math.max(0, sel_ - 8)
            else if (name === "pgdn") sel_ = Math.min(picks.length - 1, sel_ + 8)
            else if (name === "left") { zone = "rows"; return }
            else if (name === "right") { zone = "detail"; return }
            else if (name === "a") { if (item && item.kind === "net") inside(item.net); else if (item) mark(item.ip); return }
            if (item) { selKey = item.key; det.contentY = 0 }
        } else {
            if (name === "up" || name === "down") det.scrollBy(name === "down" ? 60 : -60)
            else if (name === "pgup" || name === "pgdn") det.scrollBy(name === "pgdn" ? 220 : -220)
            else if (name === "left") zone = picks.length ? "list" : "rows"
        }
    }

    // ================================================================ the rows
    Column {
        id: rowsCol
        x: Theme.px(8); y: Theme.px(8); width: Theme.px(250); spacing: Theme.px(4)
        Repeater {
            model: net.rows
            Rectangle {
                readonly property bool current: net.zone === "rows" && net.rowId === modelData.id
                width: rowsCol.width; height: Theme.px(27); radius: Theme.px(5)
                opacity: modelData.cls === "dim" ? 0.55 : 1
                color: modelData.cls === "run" ? "#2a1014" : Theme.panel2
                border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : modelData.cls === "run" ? Theme.red : Theme.line
                Text { id: rk; x: Theme.px(9); anchors.verticalCenter: parent.verticalCenter; text: String(modelData.k).toUpperCase(); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small; letterSpacing: 0.6 * Theme.u } }
                Text {
                    anchors { left: rk.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(9); verticalCenter: parent.verticalCenter }
                    horizontalAlignment: Text.AlignRight; elide: Text.ElideRight; textFormat: Text.PlainText; text: modelData.v
                    color: modelData.cls === "hot" || modelData.cls === "run" ? Theme.amber : Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                }
                MouseArea { anchors.fill: parent; onClicked: { net.zone = "rows"; net.rowId = modelData.id; net.press(modelData.id) } }
            }
        }
    }

    // ================================================================ the top line and the bar
    Rectangle {
        id: top_
        anchors { left: rowsCol.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8) }
        y: Theme.px(8); height: Theme.px(52)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Text { id: s1; x: Theme.px(10); y: Theme.px(5); width: parent.width - Theme.px(20); elide: Text.ElideRight; textFormat: Text.PlainText; text: net.status[0]
               color: net.status[2] ? Theme.red : Theme.text; font { family: Theme.sans; pixelSize: Theme.lead } }
        Rectangle {
            id: bar
            visible: net.status[4] >= 0
            x: Theme.px(10); y: Theme.px(25); width: parent.width - Theme.px(20); height: Theme.px(5); radius: Theme.px(3); color: Theme.line2
            Rectangle { height: parent.height; radius: parent.radius; color: Theme.green2; width: Math.round(parent.width * net.status[4] / 100) }
        }
        Text { x: Theme.px(10); y: bar.visible ? Theme.px(33) : Theme.px(26); width: parent.width - Theme.px(20); elide: Text.ElideRight; textFormat: Text.PlainText; text: net.status[1]
               color: net.status[2] ? Theme.red : net.status[3] ? Theme.amber : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
    }

    // ================================================================ the devices and the one in hand
    Item {
        anchors { left: top_.left; right: top_.right; top: top_.bottom; topMargin: Theme.px(6); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        Rectangle {
            id: listBox
            width: Math.round((parent.width - Theme.px(6)) * 0.5); height: parent.height
            radius: Theme.px(5); color: Theme.panel; border.width: net.zone === "list" ? Theme.px(2) : Theme.hair; border.color: net.zone === "list" ? Theme.amber : Theme.line
            Text {
                x: Theme.px(8); y: Theme.px(6); width: parent.width - Theme.px(16); elide: Text.ElideRight; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.8 * Theme.u }
                text: { var d = net.found; return (!d ? "DEVICES" : net.plural(d.counts.devices, "device") + (d.counts.flagged ? " · " + d.counts.flagged + " flagged" : "")).toUpperCase() }
            }
            Text {
                visible: !net.found
                x: Theme.px(8); y: Theme.px(28); width: parent.width - Theme.px(16); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: "No scan of this network yet. Pick a scan on the left and press A."
            }
            ListView {
                id: lv
                x: Theme.px(4); y: Theme.px(24); width: parent.width - Theme.px(8); height: parent.height - y - Theme.px(6)
                clip: true; interactive: false; model: net.items
                readonly property int want: net.picks.length ? net.picks[Math.min(net.sel_, net.picks.length - 1)] : 0
                onWantChanged: positionViewAtIndex(want, ListView.Contain)
                delegate: Item {
                    readonly property bool head: modelData.kind === "head"
                    readonly property bool current: net.zone !== "rows" && !head && lv.want === index
                    width: lv.width; height: head ? Theme.px(20) : Theme.px(22)
                    Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                    Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                    Text {
                        visible: parent.head
                        x: Theme.px(8); width: parent.width - Theme.px(12); anchors { bottom: parent.bottom; bottomMargin: Theme.px(2) } elide: Text.ElideRight; textFormat: Text.PlainText
                        text: modelData.b; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.6 * Theme.u }
                    }
                    Text { id: ia; visible: !parent.head; x: Theme.px(8); width: Theme.px(96); anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText
                           text: modelData.a; color: modelData.kind === "net" ? Theme.cyan : Theme.green; font { family: Theme.mono; pixelSize: Theme.small } }
                    Text { id: ic; visible: !parent.head; anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } textFormat: Text.PlainText
                           text: modelData.c; color: modelData.flag ? Theme.amber : Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny } }
                    Text { visible: !parent.head; anchors { left: ia.right; leftMargin: Theme.px(4); right: ic.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } elide: Text.ElideRight; textFormat: Text.PlainText
                           text: modelData.b; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.small } }
                    MouseArea { anchors.fill: parent; enabled: !parent.head; onClicked: { net.zone = "list"; var at = net.picks.indexOf(index); if (at >= 0) { net.sel_ = at; net.selKey = modelData.key } } }
                }
            }
        }
        Rectangle {
            anchors { left: listBox.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
            radius: Theme.px(5); color: Theme.panel; border.width: net.zone === "detail" ? Theme.px(2) : Theme.hair; border.color: net.zone === "detail" ? Theme.amber : Theme.line
            Flickable {
                id: det
                anchors { fill: parent; margins: Theme.px(8) }
                clip: true; interactive: false; contentHeight: dcol.height
                function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
                Column {
                    id: dcol
                    width: det.width; spacing: Theme.px(2)
                    Repeater {
                        model: net.detail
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

    // ================================================================ the draft report, over the screen
    Rectangle {
        visible: net.zone === "report"
        anchors { fill: parent; margins: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.px(2); border.color: Theme.amber
        MouseArea { anchors.fill: parent }
        Flickable {
            id: rep
            anchors { fill: parent; margins: Theme.px(10) }
            clip: true; interactive: false; contentHeight: repText.height
            function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
            Text {
                id: repText
                width: rep.width
                text: net.report                 // the kit's own server made it, with every value escaped
                textFormat: Text.RichText; wrapMode: Text.WordWrap
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
            }
        }
    }
}
