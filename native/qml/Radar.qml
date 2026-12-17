// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// Radar: what is near the kit. Trackers (AirTags and the like), Bluetooth devices, Wi-Fi access points, the
// Flock option, and movement near the kit. Left: the scope. Right: the lines, the buttons, the list; A on a row
// opens its details over the right side.
// It listens. Three things here send anything, and each asks first, in the page's own words: Beep a tag and
// Ring all tags (Bluetooth: one command to a tracker), and Boost (pings to the kit's own router). The Flock probe
// watch, Monitor and Sensing take the built-in Wi-Fi off its network, so they ask first too.
// Sound, as the page has it, off until you turn it on: a beep while a tracker is in range, faster the nearer it
// is; a falling chirp while something is moving; two falling tones twice on a HIGH Flock match. The window makes
// these itself (src/beeper.cpp), and shares the kit's speaker rather than taking it.
Item {
    id: radar
    property var st: ({})
    property var dialogs: null
    property bool live: false                    // the sweep turns only while the screen shows and the window is awake
    readonly property var r: st.radar || null
    readonly property var tg: st.tags || ({})
    readonly property var mon: r ? (r.mon || null) : null
    readonly property var motion: r ? (r.motion || null) : null
    readonly property var csi: r ? (r.csi || null) : null
    readonly property var flock: r ? (r.flock || null) : null
    readonly property var devs: {
        if (!r) return []
        var d = r.devs || []
        return mon && mon.on && (mon.devs || []).length ? d.concat(mon.devs).sort(function (a, b) { return a.m - b.m }) : d
    }
    property bool optTags: false
    property bool optWifi: false
    property bool optWeak: true
    property bool optSound: false                // off at the start, as the page has it
    property string zone: "btns"                 // "btns" or "list"
    property int sel: 0
    property string picked: ""                   // the row the D-pad last sat on: which tracker the Beep button means
    property var det: null                       // the details on show: {key, p (the server's answer, or null), gone}
    property bool detBusy: false
    property var flockSeen: ({})
    property string homeLine: ""                 // Home's tile: what the radar last saw
    property double homeAt: 0
    signal back()
    signal say(string message, bool bad)

    readonly property var kindName: ({"find-my": "FIND MY TAG", apple: "APPLE DEVICE", beacon: "BEACON", ble: "BLUETOOTH", wifi: "WI-FI AP", "wifi-dev": "WI-FI DEVICE"})
    readonly property var fsrc: ({probe: "Wi-Fi probe", beacon: "Wi-Fi network", hidden: "hidden Wi-Fi network", answer: "answered by an access point", traffic: "Wi-Fi traffic"})
    readonly property var mname: ({wifi: "Link", ble: "Bluetooth", csi: "Sensing"})
    readonly property var mlet: ({w: "wifi", b: "ble", c: "csi"})
    readonly property var mcol: ({wifi: "#ff6b6b", ble: "#8b9dff", csi: "#e879f9"})
    function isWifi(d) { return d.k === "wifi" || d.k === "wifi-dev" }
    function hiddenName(n) { return /^(\\x00|\x00|\s)*$/.test(n || "") }
    function ago(s) {
        if (s === undefined || s === null || isNaN(s)) return ""
        s = Math.max(0, s)
        return s < 2 ? "now" : s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"
    }
    function clock(t) { var d = new Date(t * 1000), h = d.getHours(), m = d.getMinutes(); return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? " AM" : " PM") }
    function has(v) { return v !== undefined && v !== null }

    // ---------------------------------------------------------------- Flock matches
    function flockItems(weak) {                  // strongest first: probable and high; with weak, the low ones only
        var F = flock, out = []
        if (!F || !F.on) return out
        function want(lv) { return weak ? lv === "low" : lv !== "low" }
        var hits = (F.probe && F.probe.hits) || []
        for (var i = 0; i < hits.length; i++) {
            var h = hits[i]
            if (want(h.lv)) out.push({key: h.key, id: h.id, s: h.s, lv: h.lv, m: has(h.m) ? h.m : null, r: h.r, p: h.p, what: (fsrc[h.src] || "Wi-Fi") + (h.n ? " · " + h.n : "")})
        }
        for (var j = 0; j < devs.length; j++) {
            var d = devs[j]
            if (d.fl && want(d.fl.lv)) {
                var hid = d.k === "wifi" && hiddenName(d.n)
                out.push({key: d.key, id: d.id, s: d.fl.s, lv: d.fl.lv, m: d.m, r: d.r, p: d.fl.p,
                          what: (hid ? "hidden Wi-Fi network" : kindName[d.k] + (d.n ? " · " + d.n : d.h ? " · " + d.h : "")) + (d.md ? " · " + d.md : "")})
            }
        }
        return out.sort(function (a, b) { return b.s - a.s || (a.m === null ? 99 : a.m) - (b.m === null ? 99 : b.m) })
    }
    readonly property var flStrong: flockItems(false)
    readonly property var flWeak: flockItems(true)
    readonly property var flShown: flStrong.concat(optWeak ? flWeak.slice(0, 10) : [])
    readonly property bool routerOn: !!(csi && csi.state === "on" && csi.router)

    // ---------------------------------------------------------------- the list
    readonly property var rows: {                // {key, a, acol, pre, precol, text, c, dim}
        var out = [], fk = {}, i
        if (!r) return out
        for (i = 0; i < flShown.length; i++) {   // Flock matches first: red for HIGH; weak ones dimmed, with their address prefix
            var f = flShown[i], wk = f.lv === "low"
            fk[f.key] = true
            out.push({key: f.key, a: f.m !== null ? f.m.toFixed(1) + " m" : "—", acol: Theme.red, pre: "FLOCK? " + String(f.lv).toUpperCase(),
                      precol: f.lv === "high" ? Theme.red : wk ? Theme.muted : Theme.amber, text: " · " + f.what + (f.p ? " · " + String(f.p).toUpperCase() : ""),
                      c: has(f.r) ? f.r + " dBm" : "", dim: wk})
        }
        if (routerOn) out.push({key: "router", a: csi.router.m.toFixed(1) + " m", acol: mcol.csi, pre: "", precol: Theme.text, text: "ROUTER · Sensing listens to it", c: csi.router.r + " dBm", dim: false})
        var seen = {}, n = 0
        for (i = 0; i < devs.length && n < 60; i++) {
            var d = devs[i]
            if (fk[d.key] || (optTags && d.k !== "find-my") || (!optWifi && isWifi(d))) continue
            n++
            var key = d.key || d.k + "-" + d.id
            seen[key] = (seen[key] || 0) + 1
            if (seen[key] > 1) key += "-" + seen[key]
            // SEPARATED is what a planted tag looks like, so it is in the row and not only in the details.
            out.push({key: key, a: d.m.toFixed(1) + " m", acol: d.tag && d.tag.sep ? Theme.red : d.k === "find-my" ? Theme.amber : isWifi(d) ? Theme.cyan : Theme.blue,
                      pre: d.tag ? (d.tag.sep ? "SEPARATED" : "with owner") : "", precol: d.tag && d.tag.sep ? Theme.red : Theme.muted,
                      text: (d.tag ? (d.tag.bw ? " · batt " + d.tag.bw : "") + " · " : "") + kindName[d.k] + (d.n ? " · " + d.n : d.h ? " · " + d.h : "")
                          + (d.md ? " · " + d.md : d.k === "wifi" && d.n && d.h ? " · " + d.h : ""),
                      c: d.r + " dBm", dim: false})
        }
        return out
    }
    onRowsChanged: {
        var at = -1
        for (var i = 0; i < rows.length; i++) if (rows[i].key === picked) at = i
        if (picked !== "" && at < 0) picked = ""     // a tag that left the list is no longer the selection
        if (zone === "list") { if (at >= 0) sel = at; else if (!rows.length) { zone = "btns"; sel = 0 } else { sel = Math.min(sel, rows.length - 1); picked = rows[sel].key } }
    }
    onRChanged: {
        if (!r) return
        var tags = devs.filter(function (d) { return d.k === "find-my" }).length
        homeLine = tags + " tags · " + devs.length + " devices"; homeAt = Date.now()
        var F = flock
        if (!F || !F.ok || !F.on) { flockSeen = ({}); }
        else {                                   // a toast for each new match, the strongest of them
            var best = null, seen = flockSeen
            for (var i = 0; i < flStrong.length; i++) {
                var f = flStrong[i], rank = f.lv === "high" ? 2 : 1
                if (rank > (seen[f.key] || 0)) { seen[f.key] = rank; if (!best || f.s > best.s) best = f }
            }
            if (best) {
                say("Flock? " + best.lv.toUpperCase() + ": " + best.what + (best.m !== null ? ", about " + Math.round(best.m) + " m" : "") + " (a hint, not proof)", best.lv === "high")
                if (best.lv === "high" && soundOn) beeper.flock()
            }
        }
        if (det) loadDetail()
    }
    onVisibleChanged: if (!visible && det) det = null

    // ---------------------------------------------------------------- Sound
    // The sound device is held only while the option is on and this screen is awake, so nothing else on the kit
    // loses the speaker when the radar is not in front.
    readonly property bool soundOn: optSound && live && visible
    onSoundOnChanged: { beeper.setEnabled(soundOn); kickBeep() }
    Component.onDestruction: beeper.setEnabled(false)
    readonly property double nearTag: {          // how far the nearest tracker is, or -1 with none in range
        var best = -1
        for (var i = 0; i < devs.length; i++)
            if (devs[i].k === "find-my" && (best < 0 || devs[i].m < best)) best = devs[i].m
        return best
    }
    onNearTagChanged: kickBeep()
    function kickBeep() { if (soundOn && nearTag >= 0 && !tagBeep.running) { tagBeep.interval = 150; tagBeep.restart() } }
    // The page worked out the gap at the moment it beeped, from the distance then - so the distance jittering in
    // between never resets the clock. Same here: the timer reschedules itself rather than repeating.
    Timer {
        id: tagBeep
        repeat: false
        interval: 150
        onTriggered: {
            if (!radar.soundOn) return
            var n = radar.nearTag
            if (n < 0) return
            beeper.beep()
            interval = Math.max(150, Math.min(2000, n * 120))
            restart()
        }
    }
    Timer {                                      // the one beep that says Sound is on (the device opens first)
        id: hello
        repeat: false
        interval: 120
        onTriggered: beeper.beep()
    }
    Timer {                                      // something moving: a chirp, at once and then every 1.6 s
        running: radar.soundOn && !!radar.motion && radar.motion.state === "moving"
        repeat: true
        interval: 1600
        triggeredOnStart: true
        onTriggered: beeper.ping()
    }

    // ---------------------------------------------------------------- the lines
    readonly property var tagDevs: devs.filter(function (d) { return d.k === "find-my" })
    readonly property string sumLine: {
        if (!r) return hub.online ? "Starting the listener…" : ""
        var odd = r.info && !/^listening/.test(r.info) ? " · " + r.info : "", mst = mon ? mon.state : "off"
        var m = mon && mon.on ? " · monitor " + (mst === "on" ? Math.round(mon.rate || 0) + "/s" : mst === "starting" ? "starting…" : mst) : ""
        return (r.on ? "" : "not running · ") + tagDevs.length + " tag" + (tagDevs.length === 1 ? "" : "s") + " · "
            + devs.filter(function (d) { return !isWifi(d) }).length + " Bluetooth · " + devs.filter(isWifi).length + " Wi-Fi" + m + odd
    }
    readonly property string flockTop: flStrong.length ? flStrong[0].lv : ""
    readonly property string flockSum: {
        var F = flock
        if (!F || !F.on) return ""
        var P = F.probe || {}, pst = P.state || "off", hop = P.hop || [], where = hop.length > 1 ? " · hopping " + hop.join("/") : P.ch ? " · ch " + P.ch : ""
        var who = F.probe_on ? "probe watch" : "monitor mode"
        var how = pst === "on" ? who + " " + Math.round(P.rate || 0) + "/s" + where : pst === "starting" ? who + " starting…" : pst === "stopping" ? "giving the Wi-Fi back…" : "Bluetooth + Wi-Fi addresses"
        var n = flStrong.length, low = flWeak.length
        return (n ? n + " match" + (n === 1 ? "" : "es") + " · " : "") + how + (low ? " · " + low + " weak" + (optWeak ? " (grey)" : " hidden") : "")
    }
    readonly property string moveState: {
        var M = motion
        if (!r) return "…"
        if (!M) return "not installed"
        var w = {learning: "learning" + (M.learn ? " · " + M.learn + " s" : ""), still: "STILL", moving: "MOVING", "kit moving": "KIT MOVING", "no signal": "no signal", off: "every method off"}[M.state]
        return w || String(M.state)
    }
    readonly property string moveSum: {
        var M = motion
        if (!M) return ""
        var K = M.kit || {}, ev = M.events || [], last = ev.length ? ev[ev.length - 1] : null
        if (M.state === "kit moving") return (has(K.speed) ? K.speed.toFixed(1) + " m/s · " : "") + "surroundings paused"
        if (M.state === "learning" && has(K.stopped) && K.stopped < 45) return (last && last[4] ? "kit moved" : "kit stopped") + ": a new place"
        if (last) return last[4] ? "the kit itself moved, probably · " + clock(last[0])
            : "last " + clock(last[0]) + (last[3] ? " · " + String(last[3]).split("").map(function (x) { return mname[mlet[x]] }).join(", ") : "")
        return "no movement yet"
    }
    readonly property string note: {
        var T = tg, S = T.sweep
        if (T.state === "working" && S) return "Ringing " + (S.done || 0) + " of " + (S.total || 0) + " — " + ((S.lines || []).slice(-1)[0] || "connecting…") + " — press STOP when you hear it"
        if (T.state === "working") return "Connecting to the tag — the radar is paused for a moment"
        if (T.msg && (st.now || Date.now() / 1000) - (T.at || 0) < 30) return "The tag: " + T.msg
        if (routerOn) return "Sensing: the router line glows when something moves near it, not where."
        if (flock && flock.on) return "Flock: a match is a hint, not proof. Distances are rough. Nothing is saved."
        if (mon && mon.on) return "Monitor: every Wi-Fi device heard; A on one shows what it broadcasts. Distances are rough. Nothing is saved."
        return "Distances are rough; a mark's angle means nothing. Nothing is saved."
    }

    // ---------------------------------------------------------------- the buttons
    function beepTarget() {                      // the selection wins, always; with nothing picked, the nearest separated tag, then any this kit can try
        var i
        if (picked !== "") { for (i = 0; i < devs.length; i++) if (devs[i].key === picked) return {picked: true, dev: devs[i]}; return {picked: true, dev: null} }
        for (i = 0; i < devs.length; i++) if (devs[i].tag && devs[i].tag.sep && !devs[i].tag.why) return {picked: false, dev: devs[i]}
        for (i = 0; i < devs.length; i++) if (devs[i].tag && !devs[i].tag.why) return {picked: false, dev: devs[i]}
        return {picked: false, dev: null}
    }
    function beepName(d) { return !d ? "" : d.n || (d.tag && d.tag.proto === "find-my" ? "AirTag " : "tag ") + d.id }
    readonly property var buttons: {             // {id, t, cls: "" | "hot" | "red" | "cyan" | "chip", col, off, mov, v}
        var M = motion, C = csi, F = flock, Mo = mon, T = tg, b = []
        var use = (M && M.use) || {wifi: true, ble: true}, by = (M && M.by) || {}, sensing = !!(C && C.state !== "off")
        var w = M ? M.wifi : null, bl = M ? M.ble : null, c = M ? M.csi : null
        b.push({id: "mc-wifi", t: "Link", cls: "chip", col: mcol.wifi, off: !use.wifi, mov: !!(use.wifi && by.wifi), v: !M ? "" : !use.wifi ? "off" : w ? Math.round(w.level) + " dBm" : sensing ? "not now" : "—"})
        b.push({id: "mc-ble", t: "Bluetooth", cls: "chip", col: mcol.ble, off: !use.ble, mov: !!(use.ble && by.ble), v: !M ? "" : !use.ble ? "off" : bl ? bl.steady + " steady" : "learning"})
        b.push({id: "mc-csi", t: "Sensing", cls: "chip", col: mcol.csi, off: !sensing, mov: !!(sensing && by.csi),
                v: !C || !C.installed ? "not installed" : C.state === "on" ? Math.round(c ? c.rate : C.rate) + "/s" : C.state === "off" ? "off" : C.state + "…"})
        b.push({id: "tags", t: "Tags only: " + (optTags ? "on" : "off"), cls: ""})
        b.push({id: "wifi", t: "Wi-Fi: " + (optWifi ? "on" : "off"), cls: ""})
        b.push({id: "sound", t: "Sound: " + (optSound ? "on" : "off"), cls: optSound ? "hot" : ""})
        b.push({id: "flock", t: !F || !F.ok ? "Flock: n/a" : "Flock: " + (!F.on ? "off" : F.probe_on ? "on + probe" : "on"), cls: F && F.ok && F.on ? "red" : ""})
        b.push({id: "scan", t: "Wi-Fi scan", cls: ""})
        var mst = Mo ? Mo.state : "off"
        b.push({id: "mon", t: "Monitor: " + (Mo && Mo.on ? (mst === "starting" ? "starting…" : mst === "stopping" ? "stopping…" : "on") : mst === "stopping" && !(F && F.probe_on) ? "stopping…" : "off"),
                cls: Mo && Mo.on ? "cyan" : ""})
        b.push({id: "sens", t: "Sensitivity: " + (M ? M.sens : "normal"), cls: ""})
        if (T.ok !== false) {
            var t = beepTarget(), bd = t.dev, canBeep = !!(bd && bd.tag && !bd.tag.why)
            var seps = devs.filter(function (d) { return d.tag && d.tag.sep && !d.tag.why }).length, tryable = devs.filter(function (d) { return d.tag && !d.tag.why }).length
            b.push({id: "beep", cls: T.state === "working" || canBeep ? "hot" : "",
                    t: T.state === "working" ? "Beeping…" : canBeep ? "Beep " + beepName(bd) : t.picked ? "Beep: not " + (bd ? beepName(bd) : "that row")
                       : seps ? "Beep a tag (" + seps + " separated)" : tryable ? "Beep a tag (" + tryable + " with owner)" : "Beep a tag"})
            var sw = T.sweep, ringing = T.state === "working" && !!sw, canRing = devs.filter(function (d) { return d.tag && !d.tag.why && !d.tag.ignored }).length
            b.push({id: "ringall", cls: ringing || canRing > 1 ? "hot" : "", t: ringing ? "STOP (" + (sw.done || 0) + "/" + (sw.total || 0) + ")" : canRing ? "Ring all " + canRing : "Ring all tags"})
        }
        b.push({id: "boost", t: "Boost: " + (M && M.boost ? "on" : "off"), cls: ""})
        b.push({id: "learn", t: "Relearn", cls: ""})
        return b
    }
    readonly property string online: csi && csi.other ? "The kit stays online through " + csi.other + "." : "Nothing else connects the kit: it is offline meanwhile, remote sessions too."
    function methodOn(m) { var u = (motion && motion.use) || {wifi: true, ble: true}; return u[m] !== false }
    function flockProbeAsk() {                   // the probe watch: monitor mode, so it asks first
        dialogs.confirm("Start the Flock probe watch?", "The built-in Wi-Fi goes into monitor mode, leaves its network and listens for Flock cameras: their probes, hidden networks and Wi-Fi traffic from Flock address prefixes (2.4 GHz 1/6/11, 5 GHz 149/157), until you stop it or leave the radar (60 minutes at most). It keeps only Flock matches: everything else is dropped as it arrives, and nothing is saved. "
                        + online, function () { hub.act({a: "radar_flock", probe: true}) })
    }
    function pressFlock() {
        var F = flock
        if (!F || !F.ok) { say("The Flock option is not installed.", true); return }
        var P = F.probe || {}, pst = P.state || "off", o = [], monOn = !!(mon && mon.on && pst !== "off")
        var weak = {t: "Weak signs: " + (optWeak ? "shown, grey (hide them)" : "hidden (show them)"), fn: function () { radar.optWeak = !radar.optWeak }}
        var probe = monOn ? {t: (F.on ? "Start the probe watch" : "On: probe watch") + " (shares Monitor's monitor mode)", fn: function () { hub.act({a: "radar_flock", probe: true}) }}
                          : {t: F.on ? "Start the probe watch (monitor mode)…" : "On: probe watch (monitor mode)…", fn: flockProbeAsk}
        if (!F.on) {
            if (P.installed) o.push(probe)
            o.push({t: "On: Bluetooth + Wi-Fi addresses (stays online)", fn: function () { hub.act({a: "radar_flock", on: true}) }})
        } else {
            if (!F.probe_on && P.installed && pst !== "stopping") o.push(probe)
            else if (F.probe_on) o.push({t: "Stop the probe watch" + (monOn ? " (Monitor keeps monitor mode)" : " (the Wi-Fi goes back)"), fn: function () { hub.act({a: "radar_flock", probe: false}) }})
            o.push(weak)
            o.push({t: "Flock off", fn: function () { hub.act({a: "radar_flock", on: false}) }})
        }
        dialogs.menu("Flock cameras", "Listen only: signs of Flock Safety cameras. The probe watch (monitor mode) hears what the cameras' Wi-Fi sends: probes, hidden networks, traffic from Flock address prefixes. A match is a hint, not proof. Nothing is saved."
                     + (P.installed ? "" : " (The probe watch is not installed.)"), o)
    }
    function pressMon() {
        var M = mon, F = flock, pst = (M && M.state) || "off"
        if (!M) { say("The radar is still starting.", true); return }
        if (M.on) { hub.act({a: "radar_monitor", on: false}); return }
        if (!(F && F.probe && F.probe.installed)) { say("Monitor mode (digi-flock) is not installed.", true); return }
        if (pst === "stopping") { say("Still giving the Wi-Fi back: a moment.", false); return }
        if (F.probe_on && pst !== "off") { optWifi = true; hub.act({a: "radar_monitor", on: true}); return }      // monitor mode is on already
        dialogs.confirm("Turn Monitor on?", "The built-in Wi-Fi goes into monitor mode, leaves its network and lists every Wi-Fi device it hears: access points and the phones, laptops and gadgets around them, even ones that never name a network. A device's details show what it broadcasts about itself: an access point's network, security and model; a phone's or laptop's maker, its own name, the network it is on and the networks it asks for by name. On this screen only, while they are heard; nothing is saved. It hops 2.4 GHz 1/6/11 and 5 GHz 36/44/149/157, until you stop it or leave the radar (60 minutes at most). "
                        + online, function () { radar.optWifi = true; hub.act({a: "radar_monitor", on: true}) })
    }
    // Making ONE tracker beep. The protocol lets a stranger do this; the tag itself decides whether it answers.
    // It CONNECTS and writes one command, so the kit transmits: it always asks, and the box opens on Cancel.
    function pressBeep() {
        var T = tg
        if (!T.ok) { say("The tracker tools are not installed on this kit.", true); return }
        if (T.state === "working") { say("It is already working on one: one tag at a time.", false); return }
        var t = beepTarget(), d = t.dev
        if (t.picked && !d) { say("That row is not a device this can beep.", true); return }
        if (!d) { say("Nothing in range is a tracker this kit can write to. Move the D-pad onto one to pick it.", false); return }
        if (!d.tag) { say("That one is not a tracker, as far as its advertisement says.", true); return }
        if (d.tag.why) { say(d.tag.why, true); return }
        var secs = T.secs || [5, 30, 12], key = d.key
        dialogs.confirm("Make " + beepName(d) + " beep?", "It is " + d.m.toFixed(1) + " m away and "
            + (d.tag.sep ? "says it is SEPARATED from its owner. " : "says it is WITH ITS OWNER, so it will probably refuse — the tag enforces that, not the kit. Worth trying if you think somebody nearby planted it. ")
            + "This CONNECTS to it and writes one command, so the kit transmits, and it goes in the transmit log. The tag decides how long it sounds for — between " + secs[0] + " and " + secs[1] + " seconds. "
            + "The radar pauses for a few seconds while this happens, because Bluetooth cannot scan and connect at once. One tag at a time.",
            function () { hub.act({a: "tag_sound", key: key}) })
    }
    function pressRingAll() {
        var T = tg
        if (!T.ok) { say("The tracker tools are not installed on this kit.", true); return }
        if (T.state === "working") { hub.act({a: "tag_ring_all", stop: true}); return }      // the button IS the stop
        var can = devs.filter(function (d) { return d.tag && !d.tag.why && !d.tag.ignored })
        var withOwner = can.filter(function (d) { return !d.tag.sep }).length, mine = devs.filter(function (d) { return d.tag && d.tag.ignored }).length
        if (!can.length) { say("Nothing in range is a tracker this kit knows how to write to.", false); return }
        var secs = T.secs || [5, 30, 12]
        dialogs.confirm("Ring all " + can.length + " tag" + (can.length === 1 ? "" : "s") + "?",
            "For finding a tracker that has been planted on you when you do not know which one it is. It rings them ONE AT A TIME, loudest signal first, because the one on you is probably the closest — so stop as soon as you hear it. Each tag decides how long it sounds, between "
            + secs[0] + " and " + secs[1] + " seconds. "
            + (withOwner ? withOwner + " of them say they are WITH THEIR OWNER and will probably refuse — that is the tag enforcing it, not the kit. They are tried anyway, because a tag planted by somebody who then stays near you never leaves that state. " : "")
            + (mine ? mine + " you marked IGNORE " + (mine === 1 ? "is" : "are") + " skipped. " : "")
            + "The kit transmits, every ring goes in the transmit log, and the radar pauses while it works.",
            function () { hub.act({a: "tag_ring_all"}) })
    }
    function press(id) {
        var M = motion, C = csi
        if (id === "mc-wifi") hub.act({a: "radar_motion", use: {wifi: !methodOn("wifi")}})
        else if (id === "mc-ble") hub.act({a: "radar_motion", use: {ble: !methodOn("ble")}})
        else if (id === "mc-csi") {              // Sensing: the built-in Wi-Fi leaves its network and listens to the router (asks first)
            if (!C || !C.installed || C.state === "stopping") return
            if (C.state === "on" || C.state === "starting") { hub.act({a: "radar_motion", csi: false}); return }
            dialogs.confirm("Turn on Wi-Fi sensing?", "The built-in Wi-Fi loads its sensing firmware, leaves your network and only listens to your router, until you turn it off or leave the radar (60 minutes at most). "
                            + online + " Never on a customer job network.", function () { hub.act({a: "radar_motion", csi: true}) })
        }
        else if (id === "tags") optTags = !optTags
        else if (id === "wifi") optWifi = !optWifi
        else if (id === "sound") {
            optSound = !optSound
            // One beep on the way on, so you know it works and how loud it is without waiting for a tracker to
            // turn up. The page could not do this; it had the browser's sound to fall back on.
            if (optSound) hello.restart()
            say(optSound ? "Sound on: a beep while a tracker is in range, faster the nearer it is; a chirp while something moves; two tones on a HIGH Flock match."
                         : "Sound off.", false)
        }
        else if (id === "flock") pressFlock()
        else if (id === "scan") hub.act({a: "radar_wifi"})
        else if (id === "mon") pressMon()
        else if (id === "sens") { var order = ["normal", "high", "low"]; hub.act({a: "radar_motion", sens: order[(order.indexOf((M && M.sens) || "normal") + 1) % 3]}) }
        else if (id === "beep") pressBeep()
        else if (id === "ringall") pressRingAll()
        else if (id === "boost") {
            if (M && M.boost) { hub.act({a: "radar_motion", boost: false}); return }
            dialogs.confirm("Boost the Wi-Fi readings?", "While the radar is open, the kit pings its own router 5 times a second, so the Wi-Fi signal is read more often. Normal traffic on the kit's own network; never on a customer job network.",
                            function () { hub.act({a: "radar_motion", boost: true}) })
        }
        else if (id === "learn") hub.act({a: "radar_motion", relearn: true})
    }

    // ---------------------------------------------------------------- a row's details
    function openDetail(key) { if (!key) return; det = {key: key, p: null, gone: false, fresh: true}; detBusy = false; detail.contentY = 0; loadDetail() }
    function loadDetail() {
        var D = det
        if (!D || detBusy) return
        detBusy = true
        var key = D.key
        hub.get("/api/radar/dev?key=" + encodeURIComponent(key), function (p) {
            radar.detBusy = false
            if (!radar.det || radar.det.key !== key) return
            var ok = p && p.title !== undefined
            radar.det = {key: key, p: ok ? p : null, gone: !ok, fresh: false}
        })
    }
    function closeDetail() { det = null }
    function stepDetail(dir) {
        var at = -1
        for (var i = 0; i < rows.length; i++) if (rows[i].key === det.key) at = i
        var to = rows[at + dir]
        if (at < 0 || !to) return
        sel = at + dir; picked = to.key; zone = "list"
        openDetail(to.key)
    }
    function tagAct(what, c) {
        var key = det ? det.key : ""
        if (!key) return
        if (what === "ring") {                   // the one that transmits: it asks
            var found = false
            for (var i = 0; i < devs.length; i++) if (devs[i].key === key) found = true
            if (!found) { say("That one is not in the list any more.", true); return }
            picked = key; pressBeep()
        }
        else if (what === "watch") hub.act({a: "tag_set", key: key, cmd: c.watched ? "unwatch" : "watch"})
        else if (what === "ignore") {
            if (c.ignored) { hub.act({a: "tag_set", key: key, cmd: "unignore"}); return }
            dialogs.confirm("Ignore this tag from now on?", "It will never be flagged again, on any screen, and it will not be written to the tracker log. This is for your OWN tags — if you are not sure whose it is, use Snooze.",
                            function () { hub.act({a: "tag_set", key: key, cmd: "ignore"}) })
        }
        else if (what === "snooze") hub.act({a: "tag_set", key: key, cmd: "snooze"})
    }
    // What can be done with the device that is open, whatever it is.
    //
    // This used to open only when the server had built a tracker's CONFIDENCE CARD for it, so A on any other
    // device - and on a tag the watch had not made its mind up about yet - simply shut the pane. The ring
    // and the watch do not need that card: pressBeep works off the live advertisement and tag_set off the
    // address, so the card decides only what the wording can say, never what is on offer.
    function deviceMenu() {
        if (!det || !det.p) { closeDetail(); return }
        var p = det.p, c = card || {}, o = []
        var head = String(p.title || "DEVICE") + (p.name ? " · " + String(p.name) : "")
        var sub = ""
        if (detIsTag) {
            sub = c.conf_word
                ? (c.away ? "Away from its owner " + c.away + ". " : "It is with its owner. ")
                  + (c.places > 1 ? "Heard at " + c.places + " different places. " : "") + (c.why || []).join(". ") + "."
                : "The tracker watch has not made its mind up about this one yet. What it can do is here all the same."
            o.push({t: "RING it — make it beep", fn: function () { radar.tagAct("ring", c) }})
            o.push({t: c.watched ? "Stop watching it" : "WATCH it — tell me when it turns up",
                    fn: function () { radar.tagAct("watch", c) }})
            o.push({t: c.snoozed ? "Snooze again (quiet for another hour)" : "SNOOZE — quiet about it for an hour",
                    fn: function () { radar.tagAct("snooze", c) }})
            o.push({t: c.ignored ? "Stop ignoring it" : "IGNORE it — it is mine, never flag it",
                    fn: function () { radar.tagAct("ignore", c) }})
        } else {
            // Say what cannot be done and why. A menu holding nothing but Close is worse than no menu; a
            // menu that answers "why can I not ring this one" is the reason someone opened it.
            sub = radar.isWifi(p) || p.k === "router"
                ? "This is seen over Wi-Fi. Nothing here writes to it: the radar listens, and the beep is a "
                  + "Bluetooth connection to a tracker."
                : "Only a Find My tracker can be made to beep — it is a Bluetooth connection to the tag, and "
                  + "this one does not advertise itself as one. The watch follows trackers, so it has nothing "
                  + "to follow here either."
        }
        o.push({t: "Close", fn: function () { radar.closeDetail() }})
        dialogs.menu(head, sub, o)
    }

    // ---------------------------------------------------------------- keys
    readonly property var card: det && det.p && det.p.tagcard ? det.p.tagcard : null
    readonly property bool detIsTag: !!(det && det.p && det.p.k === "find-my")
    readonly property var keys: det ? [["▲▼", "scroll"], ["◀▶", "other devices"], ["A", "what to do with it"], ["B", "close"]]
        : zone === "btns" ? [["D-pad", "move"], ["A", "press"], ["B", "back"], ["Y", "stop radio"]]
        : [["▲▼", "move"], ["A", "details"], ["◀", "buttons, row kept"], ["B", "back"], ["Y", "stop radio"]]
    function centre(i) { var it = i < 3 ? chipRep.itemAt(i) : btnRep.itemAt(i - 3); if (!it) return null; var p = it.mapToItem(panel, it.width / 2, it.height / 2); return p }
    function rowMove(dir) {                      // the button above or below: the nearest one in the next row; false when there is no such row
        var me = centre(sel), best = -1, bestRow = 0, bestDx = 0
        if (!me) return false
        for (var i = 0; i < buttons.length; i++) {
            var p = centre(i)
            if (!p) continue
            var dy = (p.y - me.y) * dir
            if (dy < Theme.px(6)) continue
            var dx = Math.abs(p.x - me.x)
            if (best < 0 || dy < bestRow - 1 || (Math.abs(dy - bestRow) <= 1 && dx < bestDx)) { best = i; bestRow = dy; bestDx = dx }
        }
        if (best < 0) return false
        sel = best
        return true
    }
    function key(name, text) {
        if (det) {
            if (name === "y") hub.act({a: "quiet"})
            else if (name === "up" || name === "down") detail.scrollBy(name === "down" ? 70 : -70)
            else if (name === "pgup" || name === "pgdn") detail.scrollBy(name === "pgdn" ? 220 : -220)
            else if (name === "left" || name === "right") stepDetail(name === "right" ? 1 : -1)
            else if (name === "a") deviceMenu()               // A always offers what can be done with this one
            else if (name === "b" || name === "back") closeDetail()
            return
        }
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (zone === "btns") {
            if (sel >= buttons.length) sel = buttons.length - 1
            if (name === "left") sel = Math.max(0, sel - 1)
            else if (name === "right") sel = Math.min(buttons.length - 1, sel + 1)
            else if (name === "up") rowMove(-1)
            else if (name === "down") { if (!rowMove(1) && rows.length) { zone = "list"; sel = 0; picked = rows[0].key } }
            else if (name === "a") press(buttons[sel].id)
        } else {
            if (name === "up") { if (sel > 0) sel--; else { zone = "btns"; sel = buttons.length - 1; return } }
            else if (name === "down") sel = Math.min(rows.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 6)
            else if (name === "pgdn") sel = Math.min(rows.length - 1, sel + 6)
            else if (name === "a") { if (rows[sel]) openDetail(rows[sel].key); return }
            else if (name === "left") {          // to the Beep button with this row still picked (going Up would pick the rows passed on the way)
                var at = buttons.length - 1
                for (var i = 0; i < buttons.length; i++) if (buttons[i].id === "beep") at = i
                if (rows[sel]) picked = rows[sel].key
                zone = "btns"; sel = at; return
            }
            if (rows[sel]) picked = rows[sel].key
        }
    }

    // ================================================================ the scope
    Scope {
        id: scope
        x: Theme.px(8); y: Math.round((parent.height - height) / 2)
        width: Math.min(Theme.px(372), parent.height - Theme.px(12)); height: width
        running: radar.live && radar.r !== null
        marks: {
            var out = [], hits = (radar.motion && radar.motion.ble_hits) || [], fon = !!(radar.flock && radar.flock.on)
            for (var i = 0; i < radar.devs.length; i++) {
                var d = radar.devs[i], flk = !!(d.fl && d.fl.lv !== "low" && fon)
                if (radar.optTags && d.k !== "find-my" && !flk) continue
                if (!radar.optWifi && radar.isWifi(d) && !flk) continue
                out.push({id: String(d.id), m: d.m, k: d.k, age: d.age || 0, hit: hits.indexOf(d.id) >= 0})
            }
            return out
        }
        flock: radar.flShown.map(function (f) { return {id: String(f.id), m: f.m, lv: f.lv} })
        router: radar.routerOn ? radar.csi.router.m : -1
        routerMoving: !!(radar.motion && radar.motion.by && radar.motion.by.csi)
        motion: radar.motion ? String(radar.motion.state) : ""
        score: radar.motion ? (radar.motion.score || 0) : 0
        by: { var M = radar.motion, l = []; if (M && M.by) ["wifi", "ble", "csi"].forEach(function (m) { if (M.by[m]) l.push(m) }); return l }
    }

    Sweep {
        visible: false
        centre: Qt.point(scope.x + scope.width / 2, scope.y + scope.height / 2)
        radius: scope.scopeRadius
        running: radar.live && radar.r !== null
    }

    // ================================================================ the panel
    Rectangle {
        id: panel
        anchors { left: scope.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Column {
            id: head
            x: Theme.px(10); y: Theme.px(6); width: parent.width - Theme.px(20); spacing: Theme.px(3)
            Item {
                width: parent.width; height: Theme.px(24)
                Text { id: l0; anchors.baseline: near.baseline; text: "NEAREST TAG"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.6 * Theme.u } }
                Text {
                    id: near
                    anchors { left: l0.right; leftMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: radar.tagDevs.length ? radar.tagDevs[0].m.toFixed(1) + " m" : "—"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.big; bold: true }
                }
                Text {
                    anchors { left: near.right; leftMargin: Theme.px(8); right: parent.right; baseline: near.baseline }
                    text: radar.sumLine; elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                }
            }
            Item {
                visible: !!(radar.flock && radar.flock.ok && radar.flock.on)
                width: parent.width; height: Theme.px(20)
                Text { id: l1; anchors.baseline: fs.baseline; text: "FLOCK"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.6 * Theme.u } }
                Text {
                    id: fs
                    anchors { left: l1.right; leftMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: radar.flockTop === "high" ? "HIGH" : radar.flockTop === "probable" ? "PROBABLE" : "none"
                    color: radar.flockTop === "high" ? Theme.red : radar.flockTop === "probable" ? Theme.amber : Theme.muted; font { family: Theme.mono; pixelSize: Theme.lead; bold: true }
                }
                Text { anchors { left: fs.right; leftMargin: Theme.px(8); right: parent.right; baseline: fs.baseline } text: radar.flockSum; elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            }
            Item {
                width: parent.width; height: Theme.px(20)
                Text { id: l2; anchors.baseline: ms.baseline; text: "MOVEMENT"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.6 * Theme.u } }
                Text {
                    id: ms
                    anchors { left: l2.right; leftMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: radar.moveState
                    readonly property string s: radar.motion ? String(radar.motion.state) : ""
                    color: s === "moving" ? Theme.amber : s === "still" ? Theme.green : s === "kit moving" ? Theme.cyan : Theme.muted; font { family: Theme.mono; pixelSize: Theme.lead; bold: true }
                }
                Text { anchors { left: ms.right; leftMargin: Theme.px(8); right: parent.right; baseline: ms.baseline } text: radar.moveSum; elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            }
            Canvas {                             // the last minute: the moving seconds in a band per method; the Wi-Fi level, or with Sensing the router's frames' change
                id: spark
                width: parent.width; height: Theme.px(22)
                readonly property var m: radar.motion
                onMChanged: requestPaint()
                onPaint: {
                    var g = getContext("2d"), W = width, H = height, M = m
                    g.clearRect(0, 0, W, H)
                    if (!M) return
                    var mv = M.moving || [], i
                    for (i = 0; i < mv.length; i++) {
                        var x = W - (mv[i][0] / 60) * W, ks = String(mv[i][1] || "")
                        for (var j = 0; j < ks.length; j++) { g.globalAlpha = 0.38; g.fillStyle = radar.mcol[radar.mlet[ks[j]]] || "#888888"; g.fillRect(x - W / 120, "wbc".indexOf(ks[j]) * H / 3, W / 120 + 1, H / 3) }
                    }
                    g.globalAlpha = 1
                    var cs = (M.cspark || []).filter(function (v) { return v !== null && v !== undefined }).length >= 2
                    var pts = cs ? M.cspark : (M.spark || []), vals = pts.filter(function (v) { return v !== null && v !== undefined })
                    if (vals.length < 2) {
                        g.fillStyle = Theme.muted; g.font = Theme.px(12) + "px 'DejaVu Sans'"
                        g.fillText(radar.csi && radar.csi.state !== "off" ? "Sensing: no reports yet" : "Wi-Fi link: no readings (monitor mode or not connected)", Theme.px(6), H / 2 + Theme.px(4)); return
                    }
                    var lo = cs ? 0 : Math.min.apply(null, vals) - 2, hi = cs ? Math.max.apply(null, [3].concat(vals)) * 1.1 : Math.max.apply(null, vals) + 2
                    g.strokeStyle = radar.mcol[cs ? "csi" : "wifi"]; g.lineWidth = Math.max(1, Theme.px(1.5)); g.beginPath()
                    var on = false
                    for (i = 0; i < pts.length; i++) {
                        var v = pts[i]
                        if (v === null || v === undefined) { on = false; continue }
                        var px = i / (pts.length - 1) * W, py = H - 2 - (v - lo) / (hi - lo) * (H - 4)
                        if (on) g.lineTo(px, py); else { g.moveTo(px, py); on = true }
                    }
                    g.stroke()
                }
            }
            Row {
                spacing: Theme.px(4)
                Repeater {
                    id: chipRep
                    model: radar.buttons.slice(0, 3)
                    Rectangle {
                        readonly property bool current: !radar.det && radar.zone === "btns" && radar.sel === index
                        width: crow.width + Theme.px(16); height: Theme.px(22); radius: height / 2
                        color: Theme.panel2; opacity: modelData.off ? 0.55 : 1
                        border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : Theme.line
                        Row {
                            id: crow
                            anchors.centerIn: parent; spacing: Theme.px(5)
                            Rectangle { width: Theme.px(10); height: width; radius: width / 2; anchors.verticalCenter: parent.verticalCenter; color: modelData.mov ? modelData.col : "transparent"; border.width: Theme.px(2); border.color: modelData.col }
                            Text { text: modelData.t; color: modelData.col; font { family: Theme.sans; pixelSize: Theme.small; bold: true } }
                            Text { text: modelData.v; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                        }
                        MouseArea { anchors.fill: parent; onClicked: { radar.zone = "btns"; radar.sel = index; radar.press(modelData.id) } }
                    }
                }
            }
            Flow {
                width: parent.width; spacing: Theme.px(4)
                Repeater {
                    id: btnRep
                    model: radar.buttons.slice(3)
                    Rectangle {
                        readonly property bool current: !radar.det && radar.zone === "btns" && radar.sel === index + 3
                        readonly property color ink: modelData.cls === "red" ? Theme.red : modelData.cls === "cyan" ? Theme.cyan : modelData.cls === "hot" ? Theme.green : Theme.text
                        width: Math.min(bl.implicitWidth + Theme.px(14), head.width); height: Theme.px(22); radius: Theme.px(5)
                        color: Theme.panel2
                        border.width: current ? Theme.px(2) : Theme.hair; border.color: current ? Theme.amber : modelData.cls !== "" ? ink : Theme.line
                        Text { id: bl; anchors.centerIn: parent; width: Math.min(implicitWidth, parent.width - Theme.px(10)); elide: Text.ElideRight; text: modelData.t; color: parent.ink; font { family: Theme.sans; pixelSize: Theme.small } }
                        MouseArea { anchors.fill: parent; onClicked: { radar.zone = "btns"; radar.sel = index + 3; radar.press(modelData.id) } }
                    }
                }
            }
        }
        ListView {
            id: list
            x: Theme.px(8); y: head.y + head.height + Theme.px(5); width: parent.width - Theme.px(16); height: noteText.y - y - Theme.px(4)
            clip: true; interactive: false
            model: radar.rows
            readonly property int wanted: radar.zone === "list" ? Math.min(radar.sel, Math.max(0, radar.rows.length - 1)) : 0
            onWantedChanged: positionViewAtIndex(wanted, ListView.Contain)
            delegate: Item {
                readonly property bool current: radar.zone === "list" && radar.sel === index
                width: list.width; height: Theme.px(23); opacity: modelData.dim ? 0.6 : 1
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line2 }
                Text { id: ra; x: Theme.px(8); width: Theme.px(52); anchors.verticalCenter: parent.verticalCenter; text: modelData.a; color: modelData.acol; font { family: Theme.mono; pixelSize: Theme.body } }
                Text { id: rc; anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } text: modelData.c; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small } }
                Text { id: rp; anchors { left: ra.right; leftMargin: Theme.px(4); verticalCenter: parent.verticalCenter } text: modelData.pre; color: modelData.precol; font { family: Theme.sans; pixelSize: Theme.body; bold: true } }
                Text {
                    anchors { left: rp.right; right: rc.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    text: modelData.pre === "" ? modelData.text : modelData.text; elide: Text.ElideRight; textFormat: Text.PlainText
                    color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                }
                MouseArea { anchors.fill: parent; onClicked: { radar.zone = "list"; radar.sel = index; radar.picked = modelData.key; radar.openDetail(modelData.key) } }
            }
        }
        Text {
            visible: radar.r !== null && !radar.rows.length
            x: Theme.px(14); y: list.y + Theme.px(6); text: "Nothing heard yet."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
        }
        Text {
            id: noteText
            x: Theme.px(10); width: parent.width - Theme.px(20); y: parent.height - height - Theme.px(6)
            text: radar.note; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; textFormat: Text.PlainText
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
        }

        // ---- the details, over the panel
        Rectangle {
            visible: radar.det !== null
            anchors.fill: parent
            radius: Theme.px(5); color: Theme.panel; border.width: Theme.px(2); border.color: Theme.amber
            MouseArea { anchors.fill: parent }
            Flickable {
                id: detail
                anchors { fill: parent; margins: Theme.px(10) }
                clip: true; interactive: false
                contentHeight: dcol.height
                function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
                readonly property var p: radar.det ? radar.det.p : null
                readonly property color col: !p ? Theme.text : p.k === "find-my" ? Theme.amber : p.k === "wifi" || p.k === "wifi-dev" ? Theme.cyan : p.k === "router" ? radar.mcol.csi : p.k === "flock" ? Theme.red : Theme.blue
                Column {
                    id: dcol
                    width: detail.width; spacing: Theme.px(2)
                    Text {
                        visible: !detail.p
                        text: radar.det && radar.det.gone ? "Not heard any more" : "Reading…"
                        color: radar.det && radar.det.gone ? Theme.text : Theme.muted; font { family: Theme.sans; pixelSize: Theme.lead; bold: !!(radar.det && radar.det.gone) }
                    }
                    Text { visible: !!(radar.det && radar.det.gone); text: "The device left the list."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                    Item {
                        visible: !!detail.p
                        width: parent.width; height: Theme.px(22)
                        Text { id: dt; text: detail.p ? String(detail.p.title) : ""; textFormat: Text.PlainText; color: detail.col; font { family: Theme.sans; pixelSize: Theme.lead; bold: true } }
                        Text {
                            anchors { left: dt.right; right: parent.right; baseline: dt.baseline }
                            text: detail.p && detail.p.name ? " · " + detail.p.name : ""; textFormat: Text.PlainText; elide: Text.ElideRight
                            color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                        }
                    }
                    // What can be done with it, said out loud rather than left behind a key nobody presses.
                    // No chips here on purpose: inside this pane the D-pad scrolls, so a row of buttons would
                    // be reachable by the mouse and by nothing else - which is the fault the reach audit was
                    // written to catch, and it would be a poor look to add one the week it was built.
                    Rectangle {
                        visible: !!detail.p
                        width: parent.width; height: act.height + Theme.px(10)
                        radius: Theme.px(4); color: Theme.panel2
                        border.width: Theme.hair; border.color: radar.detIsTag ? Theme.green2 : Theme.line
                        Row {
                            id: act
                            x: Theme.px(8); y: Theme.px(5); width: parent.width - Theme.px(16); spacing: Theme.px(6)
                            Text {
                                text: "A"; color: Theme.amber
                                font { family: Theme.mono; pixelSize: Theme.small; bold: true }
                            }
                            Text {
                                width: act.width - Theme.px(18); wrapMode: Text.WordWrap; textFormat: Text.PlainText
                                color: radar.detIsTag ? Theme.text : Theme.muted
                                font { family: Theme.sans; pixelSize: Theme.small }
                                text: radar.detIsTag
                                    ? "Ring it, watch it, snooze it, or mark it as your own."
                                    : "Nothing here can be made to beep: that is a Bluetooth connection to a Find My tag."
                            }
                        }
                    }
                    // ---- the tracker card: how sure we are that it follows you, how long it has been away, the places, the signal
                    Item {
                        id: tcard
                        readonly property var c: radar.card
                        visible: !!c
                        width: parent.width; height: visible ? Math.max(tinfo.height, Theme.px(96)) + Theme.px(6) : 0
                        Column {
                            id: tinfo
                            width: parent.width - Theme.px(94); spacing: Theme.px(1)
                            Row {
                                spacing: Theme.px(6)
                                Rectangle {
                                    readonly property string conf: tcard.c ? String(tcard.c.conf) : ""
                                    width: cw.implicitWidth + Theme.px(12); height: Theme.px(18); radius: Theme.px(4)
                                    color: conf === "high" ? Theme.red : conf === "medium" ? Theme.amber : conf === "low" ? Theme.line2 : "transparent"
                                    Text { id: cw; anchors.centerIn: parent; text: tcard.c ? String(tcard.c.conf_word || "NOT FOLLOWING") : ""; textFormat: Text.PlainText
                                           color: parent.conf === "high" ? "#190000" : parent.conf === "medium" ? "#190f00" : parent.conf === "low" ? Theme.text : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small; bold: true } }
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                                    text: { var c = tcard.c; return !c ? "" : [c.watched ? "WATCHED" : "", c.ignored ? "IGNORED" : "", c.snoozed ? "quiet for " + radar.ago(c.snoozed) : ""].filter(function (x) { return x }).join(" · ") }
                                }
                            }
                            Repeater {
                                model: {
                                    var c = tcard.c
                                    if (!c) return []
                                    return [["WHO", c.who], ["TAG", String(c.prefix).toUpperCase() + "…" + String(c.id).toUpperCase()],
                                            ["SEEN", "first " + radar.ago(c.seen_secs) + " ago · ×" + c.count + (c.here ? "" : " · not here now")],
                                            ["OWNER", c.away ? "AWAY " + c.away : "with it"],
                                            ["PLACES", c.places ? c.places + (c.spread_m ? " · up to " + (c.spread_m >= 1000 ? (c.spread_m / 1000).toFixed(1) + " km" : c.spread_m + " m") + " apart" : "") : "none yet (no GPS fix)"],
                                            ["BATTERY", c.batt ? c.batt + " (as the tag says)" : "not in this advertisement"]]
                                }
                                Item {
                                    width: tinfo.width; height: tv.height + Theme.px(3)
                                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line2 }
                                    Text { width: Theme.px(70); text: modelData[0]; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                                    Text { id: tv; x: Theme.px(74); width: parent.width - x; text: String(modelData[1]); textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
                                }
                            }
                            Text { width: parent.width; visible: text !== ""; text: tcard.c ? (tcard.c.why || []).join(" · ") : ""; textFormat: Text.PlainText; wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                            Text { width: parent.width; visible: !!(tcard.c && tcard.c.maybe); text: tcard.c && tcard.c.maybe ? "Ring: " + tcard.c.maybe : ""; textFormat: Text.PlainText; wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                        }
                        Column {                 // the signal: strongest bar at the top
                            anchors.right: parent.right; width: Theme.px(84); spacing: Theme.px(1)
                            readonly property var rssi: tcard.c ? tcard.c.rssi : null
                            readonly property int n: rssi === null || rssi === undefined ? 0 : Math.max(0, Math.min(10, Math.round((rssi + 100) / 5)))
                            Repeater {
                                model: 10
                                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: Theme.px(58); height: Theme.px(3); radius: 1; color: 9 - index < parent.n ? Theme.cyan : Theme.line2 }
                            }
                            Text { anchors.horizontalCenter: parent.horizontalCenter; text: parent.rssi === null || parent.rssi === undefined ? "—" : parent.rssi; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.display; bold: true } }
                            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "dBm"; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny } }
                            Text { anchors.horizontalCenter: parent.horizontalCenter; text: tcard.c ? String(tcard.c.trend || "") : ""; textFormat: Text.PlainText; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny } }
                        }
                    }
                    Canvas {                     // the last minute's signal, newest on the right
                        id: dspark
                        readonly property var hist: detail.p && detail.p.hist && detail.p.hist.length > 1 ? detail.p.hist : null
                        visible: !!hist
                        width: parent.width; height: visible ? Theme.px(34) : 0
                        onHistChanged: requestPaint()
                        onPaint: {
                            var g = getContext("2d"), W = width, H = height, h = hist
                            g.clearRect(0, 0, W, H)
                            if (!h) return
                            var vs = h.map(function (x) { return x[1] }), lo = Math.min.apply(null, vs) - 3, hi = Math.max.apply(null, vs) + 3
                            g.strokeStyle = detail.col; g.lineWidth = Math.max(1, Theme.px(1.5)); g.beginPath()
                            for (var i = 0; i < h.length; i++) { var x = W - Math.min(60, h[i][0]) / 60 * W, y = H - 2 - (h[i][1] - lo) / (hi - lo) * (H - 4); if (i) g.lineTo(x, y); else g.moveTo(x, y) }
                            g.stroke()
                            g.fillStyle = Theme.muted; g.font = Theme.px(11) + "px 'DejaVu Sans'"
                            g.fillText("last minute: " + Math.max.apply(null, vs) + " to " + Math.min.apply(null, vs) + " dBm", Theme.px(4), Theme.px(12))
                        }
                    }
                    Repeater {
                        model: detail.p ? (detail.p.sections || []) : []
                        Column {
                            width: dcol.width
                            Text { topPadding: Theme.px(6); bottomPadding: Theme.px(2); text: String(modelData[0]).toUpperCase(); textFormat: Text.PlainText; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; letterSpacing: 1.4 * Theme.u } }
                            Repeater {
                                model: modelData[1]
                                Item {
                                    width: dcol.width; height: sv.height + Theme.px(3)
                                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line2 }
                                    Text { width: Theme.px(128); text: String(modelData[0]); textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.body } }
                                    Text { id: sv; x: Theme.px(134); width: parent.width - x; text: String(modelData[1]); textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
