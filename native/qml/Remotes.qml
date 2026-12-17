// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Remotes: which encoder is behind a gate remote, fob or call button, and whether its code repeats (fixed) or
// changes (rolling). Left: the rows. Right: what was heard, and the selected one's details.
// The Transmit row opens the page's Transmit menu. Checking a frame transmits nothing (the kit builds the samples
// and lets rtl_433 read them back from a file). Sending is the real thing: with a transmit radio fitted it asks
// first, in the page's words, and the box opens on Cancel; without one the kit refuses and says why. The kit's own
// limits and its transmit log apply as they do for the page: this window only asks the kit's server.
// All of the page's Transmit menu is here: OOK Brute, the modes with a frame, RDS, Security+, KeeLoq, calling a
// unit or pager, and the KISS TNC.
Item {
    id: rm
    property var st: ({})
    property string mode: "idle"
    property var dialogs: null
    readonly property bool running: mode === "remotes"
    readonly property var found: running && st.data ? (st.data.found || []) : []
    readonly property int packets: running && st.data ? (st.data.packets || 0) : 0
    readonly property var bands: [315.0, 390.0, 433.92, 868.3, 915.0]
    property double band: 433.92
    readonly property double tuned: {            // the band the radio is actually on, as the kit reports it; 0: not known
        if (!running) return 0
        var m = /([\d.]+)\s*MHz/.exec((st.mode && st.mode.detail) || "")
        return m ? parseFloat(m[1]) : 0
    }
    onTunedChanged: if (tuned > 0 && Math.abs(tuned - band) > 0.005) band = tuned      // the radio wins over the window
    property string zone: "rows"                 // "rows", "list" or "detail"
    property int row: 0
    property int sel: 0                          // which heard code is selected (also the one Save keeps)
    readonly property var f: found.length ? found[Math.min(sel, found.length - 1)] : null
    onFoundChanged: { if (sel >= found.length) sel = 0; if (!found.length && zone !== "rows") zone = "rows" }
    readonly property string txRadio: { var r = (st.tx && st.tx.radios) || []; return r.length ? String(r[0]) : "" }
    signal back()
    signal say(string message, bool bad)

    function has(v) { return v !== undefined && v !== null }
    function badge(x) { return x.proved === "fixed" ? "fixed ✓" : x.proved === "rolling" ? "rolling ✓" : x.repeats === "fixed" ? "fixed?" : x.repeats === "rolling" ? "rolling?" : "?" }
    function verdictColor(x) { var v = x ? (x.proved || x.repeats) : ""; return v === "fixed" ? Theme.amber : v === "rolling" ? Theme.green : Theme.muted }
    readonly property var rowsModel: [
        ["Band", band.toFixed(2) + " MHz" + (tuned > 0 ? "" : " · next")],
        ["Listening", running ? "on · " + band.toFixed(2) + " MHz" : "off"],
        ["Save this one", found.length ? "the selected one" : "—"],
        ["Saved captures", ""],
        ["Transmit", txRadio !== "" ? txRadio : "no radio"]]
    function press(i) {
        if (i === 0) dialogs.menu("Which band?", "Gate remotes and fobs are nearly always 433.92 MHz in Europe and 315 MHz in North America.", bands.map(function (b) {
            return {t: b.toFixed(2) + " MHz" + (rm.tuned > 0 && Math.abs(rm.tuned - b) < 0.005 ? " · listening" : ""), cls: b === rm.band ? "cur" : "",
                    fn: function () { rm.band = b; if (rm.running) hub.act({a: "tool", tool: "remotes", arg: b}) }} }))
        else if (i === 1) { if (running) hub.act({a: "quiet"}); else hub.act({a: "tool", tool: "remotes", arg: band}) }
        else if (i === 2) {
            if (!found.length) { say("nothing heard yet", true); return }
            var at = sel
            dialogs.prompt("Save this capture?", "It is kept on this kit only, in Recordings/SubGHz. Give it a label so the report knows what it was.", "",
                           function (label) { hub.act({a: "rm_save", i: at, label: label || ""}) })
        }
        else if (i === 3) dialogs.menu("Saved captures", "They stay on this kit. Nothing is sent anywhere.", [{t: "Forget them all", cls: "bad", fn: function () { hub.act({a: "rm_forget"}) }}])
        else txMenu()
    }

    // ---------------------------------------------------------------- transmit
    property var tx: null                        // /api/brands: the named remotes, the family shapes and the rest, asked for once
    property int brandPin: 0
    property int famUnit: 0                      // a typed short pulse, in microseconds; 0: the family's own
    readonly property var txs: st.tx || ({})
    function txLoad(then) {
        if (tx) { then(); return }
        hub.get("/api/brands", function (r) { rm.tx = r && r.ok ? r : {brands: [], families: []}; then() })
    }
    // what: "tx_send" puts it on the air; "tx_check" builds the same samples and lets rtl_433 read them back from a
    // file: nothing is transmitted and no radio is opened, so it needs no warning.
    function txSend(obj, what) {
        var a = what || "tx_send", o = {a: a, mhz: band}
        for (var k in obj) o[k] = obj[k]
        if (a === "tx_check") {
            hub.act(o, function (r) {
                var x = r && r.x
                if (!x) return                   // it refused; the server's own words have said why
                var c = x.check || {}, d = String(x.words || "")
                if (c.flex) d += "\nTimings it measured: " + c.flex
                if (c.read) d += "\nAs the Remotes screen would read it: " + c.read
                d += "\n" + (c.packages || 0) + " frame" + ((c.packages || 0) === 1 ? "" : "s") + " in " + (c.secs || 0) + " s of samples. Nothing was transmitted and no radio was opened."
                rm.dialogs.info(c.match ? "It reads back exactly" : "It does not read back", d)
            })
            return
        }
        if (txRadio === "") { hub.act(o); return }      // it refuses and says why; no need to warn first
        var on = has(o.mhz) ? +o.mhz : band                 // the tool's own frequency, not the screen's band
        dialogs.confirm("Transmit on " + on.toFixed(3) + " MHz?", "This puts a signal on the air through " + txRadio + ". It is logged. Only do this where you are authorized to.", function () { hub.act(o) })
    }
    function timing(f) {                         // the selected capture's own pulse widths, else 320/960 µs
        var fl = String((f && f.flex_spec) || ""), sM = /s=(\d+)/.exec(fl), lM = /l=(\d+)/.exec(fl)
        return {short: sM ? +sM[1] : 320, long: lM ? +lM[1] : 960}
    }
    function txLog() {
        var log = txs.log || []
        if (!log.length) return "Nothing has been transmitted from this kit."
        return log.slice(-14).reverse().map(function (e) {
            var x = new Date((e.t || 0) * 1000), two = function (n) { return (n < 10 ? "0" : "") + n }
            return two(x.getHours()) + ":" + two(x.getMinutes()) + ":" + two(x.getSeconds()) + "  " + (e.kind || "?") + "  " + (rm.has(e.mhz) ? e.mhz.toFixed(4) + " MHz" : "") + (e.secs ? "  " + e.secs + " s" : "") + (e.detail ? "  " + e.detail : "")
        }).join("\n")
    }
    function txMenu() {
        var r = txRadio, x = f, at = sel
        var d = (r !== "" ? "Radio: " + r + ". " : "There is no transmit-capable radio on this kit, so these refuse. ")
            + "Limits: " + (txs.cap_secs || 30) + " s a run, " + (txs.max_repeats || 20) + " frames a burst, " + (has(txs.gain) ? txs.gain : 0) + " dB to start. Every emission is logged."
        var o = [], first = (x && x.rows && x.rows[0] && x.rows[0].binary) || ""
        if (x) { var rolling = (x.proved || x.repeats) === "rolling"
            o.push({t: rolling ? "Replay " + (x.code_hex || "it") + " — rolling, will not work" : "Replay " + (x.code_hex || "the selected code"), fn: function () { rm.txSend({kind: "replay", i: at, repeats: 3}) }}) }
        o.push({t: "Send a tone (1 s)", fn: function () { rm.txSend({kind: "tone", secs: 1, offset: 0}) }})
        o.push({t: "Send Morse…", fn: function () { rm.dialogs.prompt("Morse", "What should it send, at 15 words per minute?", "TEST", function (txt) { rm.txSend({kind: "morse", text: txt, wpm: 15}) }) }})
        o.push({t: "Compose a frame…", fn: function () {
            rm.dialogs.prompt("Compose an OOK frame", "The bits to send, as 0s and 1s. Timing comes from the selected capture if there is one, otherwise 320/960 µs.", first,
                              function (bits) { var t = rm.timing(x); rm.txSend({kind: "frame", bits: bits, short: t.short, long: t.long, repeats: 3}) }) }})
        o.push({t: "A named remote…", fn: brandMenu})
        o.push({t: "Check a frame by decoding it…", fn: function () {
            rm.dialogs.prompt("Check a frame", "The bits to check, as 0s and 1s. The kit builds the samples it would transmit and hands them to rtl_433 as a file — no radio is opened, nothing is sent — then says what it read back. Timing comes from the selected capture if there is one, otherwise 320/960 µs.",
                              first, function (bits) { var t = rm.timing(x); rm.txSend({kind: "frame", bits: bits, short: t.short, long: t.long, repeats: 3}, "tx_check") }) }})
        o.push({t: "A family and a code…", fn: famMenu})
        o.push({t: "Go through every value of a field (OOK Brute)…", fn: brMenu})
        o.push({t: "A mode with a frame (APRS, RTTY, paint, FM)…", fn: modeMenu})
        o.push({t: "RDS: a made-up FM station (88–108 MHz)…", fn: rdsMenu})
        o.push({t: "Security+ 1.0 garage door…", fn: function () { rm.secMenu(null) }})
        o.push({t: "KeeLoq remote (HCS200/HCS300)…", fn: klMenu})
        o.push({t: "Call one unit, or one pager…", fn: sigMenu})
        o.push({t: "A KISS TNC for another program…", fn: kissMenu})
        if (x) o.push({t: "Change a field on this capture and send that…", fn: famFromCap})
        o.push({t: "What has been sent", fn: function () { rm.dialogs.info("Transmit log", rm.txLog()) }})
        dialogs.menu("Transmit", d, o)
    }
    // ---- named remotes: frames built from a published protocol; the source and the check are shown with the device
    function brandOf(key) { var l = (tx && tx.brands) || []; for (var i = 0; i < l.length; i++) if (l[i].key === key) return l[i]; return null }
    function brandLabel(b, o) { return String((b.labels && b.labels[o]) || String(o).replace(/_/g, " ")) }
    function pin3() { return ("00" + brandPin).slice(-3) }
    function brandMenu() { txLoad(function () {
        var l = (rm.tx && rm.tx.brands) || []
        if (!l.length) { rm.say("this kit has no named-remote frames", true); return }
        rm.dialogs.menu("A named remote", "Frames built from a published protocol and checked against it. The transmit rails and the log apply exactly as they do to anything else.",
                        l.map(function (b) { return {t: b.label + " · " + b.mhz + " MHz", fn: function () { rm.brandDevice(b.key) }} })) }) }
    function brandDevice(key) {
        var b = brandOf(key)
        if (!b) return
        var o = []
        if (b.pin) o.push({t: "PIN: " + pin3() + " — change it…", fn: function () {
            rm.dialogs.prompt("Remote PIN", "The three-digit PIN the remote is set to. 000 unless someone changed it.", rm.pin3(), function (v) { var n = parseInt(v, 10); rm.brandPin = isNaN(n) ? 0 : Math.max(0, Math.min(255, n)); rm.brandDevice(key) }) }})
        o.push({t: "Check a button by decoding it…", fn: function () {
            rm.dialogs.menu("Check a button", "Nothing is transmitted and no radio is opened: the samples go to a file and rtl_433 reads them back. If what comes back is not what we built, the frame is wrong.",
                            b.options.map(function (w) { return {t: rm.brandLabel(b, w), fn: function () { rm.txSend({kind: "brand", brand: key, which: w, pin: b.pin ? rm.brandPin : null}, "tx_check") }} })) }})
        b.options.forEach(function (w) { o.push({t: rm.brandLabel(b, w), fn: function () { rm.txSend({kind: "brand", brand: key, which: w, pin: b.pin ? rm.brandPin : null}) }}) })
        dialogs.menu(String(b.label), b.what + " " + b.mhz + " MHz.\nSource: " + b.source + "\nChecked: " + b.verified, o)
    }
    // ---- fixed-code families: a frame by its named fields, or by its whole code
    function famOf(key) { var l = (tx && tx.families) || []; for (var i = 0; i < l.length; i++) if (l[i].key === key) return l[i]; return null }
    function famNote() { return String((tx && tx.family_note) || "") }
    function ready(o, words) {
        dialogs.menu("Ready", words, [{t: "Check it by decoding it", fn: function () { rm.txSend(o, "tx_check") }}, {t: "Send it", cls: "bad", fn: function () { rm.txSend(o) }}])
    }
    function famMenu() { txLoad(function () {
        var l = (rm.tx && rm.tx.families) || []
        if (!l.length) { rm.say("this kit has no family shapes", true); return }
        rm.dialogs.menu("A family and a code", "For a fixed code you already know - from a report, from another tool, or to exercise a receiver. " + rm.famNote(),
                        l.map(function (x) { return {t: x.name + " · " + x.bits + " bits" + (x.verified ? " ✓" : ""), fn: function () { rm.famDevice(x.key) }} })) }) }
    function famDevice(key) {
        var x = famOf(key)
        if (!x) return
        var unit = famUnit || x.unit_us, o = []
        o.push({t: "Short pulse: " + (unit ? unit + " µs" : "not set — needed") + " — change it…", fn: function () {
            rm.dialogs.prompt("Short pulse", "The short pulse width in microseconds. " + rm.famNote(), String(unit || 350), function (v) { var n = parseInt(v, 10); rm.famUnit = isNaN(n) ? 0 : n; rm.famDevice(key) }) }})
        if ((x.fields || []).length) o.push({t: "By its fields…", fn: function () { rm.famFields(key, {}, 0) }})
        o.push({t: "By its code…", fn: function () {
            rm.dialogs.prompt(String(x.name), "The whole frame as hex: " + x.bits + " bits, so up to " + (Math.pow(2, x.bits) - 1).toString(16) + ".", "", function (v) { rm.famThen(key, {code: String(v || "").trim()}) }) }})
        dialogs.menu(String(x.name), x.what + "\nSource: " + x.source + (x.verified ? "\n✓ Checked: " + x.verified + "." : "\nNot yet read back by a decoder that knows these remotes, so this shape is unconfirmed."), o)
    }
    function famFields(key, got, i) {
        var x = famOf(key)
        if (!x) return
        if (i >= x.fields.length) { famThen(key, {fields: got}); return }
        var fd = x.fields[i]
        dialogs.prompt(x.name + ": " + fd.key, fd.what + " (" + fd.bits + " bits, 0 to " + (Math.pow(2, fd.bits) - 1) + ")", "0", function (v) { var n = parseInt(v, 10); got[fd.key] = isNaN(n) ? 0 : n; rm.famFields(key, got, i + 1) })
    }
    function famThen(key, what) {
        var base = {kind: "family", family: key}
        if (famUnit) base.unit = famUnit
        for (var k in what) base[k] = what[k]
        ready(base, "Checking builds the samples and lets rtl_433 read them back: nothing is transmitted and no radio is opened. Sending is the real thing" + (txRadio === "" ? ", and there is no transmit-capable radio on this kit yet." : "."))
    }
    function famFromCap() { txLoad(function () {         // change one field of the selected capture; it keeps its own measured timing
        var x = rm.f, at = rm.sel
        if (!x) { rm.say("nothing selected", true); return }
        var fam = rm.famOf(x.family_key || "")
        if (!fam) { rm.say("this capture is not a family this kit can build", true); return }
        if (!(fam.fields || []).length) {
            rm.dialogs.menu(String(fam.name), "This family has no named fields, so there is nothing to change on it: Replay sends it back as it was.", [{t: "Check it as its family", fn: function () { rm.txSend({kind: "family", i: at}, "tx_check") }}])
            return
        }
        rm.dialogs.menu("Change a field and send that", "The capture keeps its own measured timing and its identity; only the field you pick moves. This is how you find out what a remote’s other buttons do.",
            fam.fields.map(function (fd) { return {t: fd.key + " (" + fd.bits + " bits)…", fn: function () {
                rm.dialogs.prompt(String(fd.key), fd.what + " (0 to " + (Math.pow(2, fd.bits) - 1) + ")", "0", function (v) {
                    var n = parseInt(v, 10)
                    rm.ready({kind: "family", i: at, field: fd.key, value: isNaN(n) ? 0 : n}, "Check builds it and lets rtl_433 read it back; nothing is transmitted.") }) }} })) }) }
    // ---- OOK Brute: every value of ONE field of a fixed-code remote
    // The sums come first and are shown; a run is sent only after they have been (the engine checks the plan id).
    // A run is one press; stop ends it. Only shapes an independent decoder has read our frames back from are
    // offered to sweep. A client's own equipment, with their say-so.
    readonly property var brute: txs.brute || ({})
    function brHex(h, n) {                       // hex -> an n-bit 0/1 string, for a typed base frame
        var b = "", t = String(h || "").replace(/[^0-9a-fA-F]/g, "")
        for (var i = 0; i < t.length; i++) b += ("000" + parseInt(t[i], 16).toString(2)).slice(-4)
        return b.length >= n ? b.slice(b.length - n) : ("0000000000000000000000000000000000000000" + b).slice(-n)
    }
    function brMenu() { txLoad(function () {
        var x = rm.f, at = rm.sel, o = [], l = (rm.tx && rm.tx.families) || []
        if (x && x.family_key) {                 // the selected capture, if its family can be swept
            var fam = rm.famOf(x.family_key)
            ;((fam && fam.sweep) || []).forEach(function (p) {
                o.push({t: "This capture · " + String(fam.name).split(" ")[0] + " " + p.field + " (" + p.codes + " values)",
                        fn: function () { hub.act({a: "brute_plan", i: at, field: p.field}, function (r) { if (r && r.ok) rm.brShow() }) }}) })
        }
        l.forEach(function (fam) { if ((fam.sweep || []).length) o.push({t: "Type " + fam.name + "…", fn: function () { rm.brTyped(fam.key) }}) })
        if (!o.length) { rm.say("no capture or family here can be swept", true); return }
        rm.dialogs.menu("Go through every value of a field",
            "A fixed-code remote has a small code space, and sending all of it is arithmetic - the kit shows the sums first, then sends one run at a time, one press each. On a client’s own equipment, with their say-so. Only shapes a decoder has read our frames back from are offered.", o) }) }
    function brTyped(key) {
        var fam = famOf(key), parts = (fam && fam.sweep) || []
        var ask = function (field) {
            rm.dialogs.prompt(fam.name + ": short pulse", "The short pulse width in microseconds. " + rm.famNote(), String(rm.famUnit || fam.unit_us || 350), function (u) {
                var unit = parseInt(u, 10)
                rm.dialogs.prompt("The rest of the frame", "The whole " + fam.bits + "-bit frame as hex. The " + field + " is swept; the rest is held at this.", "", function (hex) {
                    hub.act({a: "brute_plan", family: key, base: rm.brHex(hex, fam.bits), field: field, unit: isNaN(unit) ? null : unit, mhz: rm.band},
                            function (r) { if (r && r.ok) rm.brShow() }) }) })
        }
        if (parts.length <= 1) ask(parts.length ? parts[0].field : "code")
        else dialogs.menu(String(fam.name), "Which part to go through?", parts.map(function (p) { return {t: p.field + " (" + p.codes + " values)", fn: function () { ask(p.field) }} }))
    }
    Timer { id: brAgain; interval: 500; onTriggered: rm.brShow() }
    function brShow() {                          // the sums box: what a sweep would be, and what can be done with it
        var b = rm.brute, p = b.plan
        if (!p) { say("no plan", true); return }
        var d = p.words + "\nTiming: " + p.timing + "."
        d += p.verified ? "\n✓ " + p.verified + "." : "\n⚠ This shape is unconfirmed."
        if (b.runs_done) d += "\nDone so far: " + b.runs_done + " of " + b.runs + " runs, " + b.at + " of " + p.codes + " values."
        var o = []
        if (b.finished) d += "\nEvery value has been sent."
        else if (b.next) {
            var nx = b.next, live = !!b.id
            o.push({t: (b.runs_done ? "Send the next run" : "Send run 1") + " (values " + nx.first + "–" + nx.last + ", " + (nx.secs || 0).toFixed(1) + " s)", cls: "bad",
                    fn: function () { if (live) rm.brGo(false); else { rm.say("the sums went stale — pick again", true); rm.brMenu() } }})
            o.push({t: "Check the next run by decoding it", fn: function () { rm.brCheck() }})
        }
        o.push({t: "Stop", fn: function () { hub.act({a: "brute_stop"}) }})
        o.push({t: "Start a different sweep", fn: function () { rm.brMenu() }})
        dialogs.menu("Every value of " + p.field + " — " + p.name, d, o)
    }
    function brGo(dry) {
        var b = rm.brute, id = b.id
        if (!id) { say("show the sums first", true); return }
        var go = function () { hub.act({a: "brute_go", id: id, dry: !!dry}, function () { brAgain.restart() }) }
        if (dry) { go(); return }
        var nx = b.next || {}, mhz = has(b.plan.mhz) ? b.plan.mhz : band
        dialogs.confirm("Send values " + nx.first + "–" + nx.last + " on " + mhz.toFixed(3) + " MHz?",
            "This puts " + (nx.last - nx.first + 1) + " codes on the air, each " + b.plan.per_code + " times. It is logged. Only where you are authorized.", go)
    }
    function brCheck() {
        hub.act({a: "brute_check", n: 8}, function (r) {
            var x = r && r.x && r.x.brute_check
            if (!x) return
            var rows = (x.want || []).map(function (w, i) { return "  " + (x.first + i) + ": want " + w + "  got " + ((x.read || [])[i] || "—") })
            rm.dialogs.menu(x.match === false ? "Some did not read back" : "rtl_433 read the next values back",
                "The first few values of the next run, built and decoded by rtl_433 from a file - nothing transmitted:\n" + rows.join("\n"),
                [{t: "Back to the sums", fn: function () { rm.brShow() }}]) })
    }

    // ---- the modes that carry a frame: APRS, RTTY, waterfall paint, SSTV, a recorded voice
    property string modeCall: ""                 // the operator's own callsign; holding the licence is theirs
    property int modeTone: 0                     // CTCSS, in tenths of a hertz as the list gives it
    function modeOf(key) { var l = (tx && tx.modes) || []; for (var i = 0; i < l.length; i++) if (l[i].key === key) return l[i]; return null }
    function modeMenu() { txLoad(function () {
        var l = (rm.tx && rm.tx.modes) || []
        if (!l.length) { rm.say("this kit has no framed transmit modes", true); return }
        rm.dialogs.menu("A mode with a frame", "Each says how it was checked. " + (rm.txRadio === "" ? "Nothing is transmitted here: there is no transmit-capable radio on this kit yet." : "Sending is the real thing."),
            l.map(function (m) { return {t: m.name + (m.mhz ? " · " + m.mhz + " MHz" : ""), fn: function () { rm.modeOpen(m.key) }} })) }) }
    function modeAsk(label, words, dflt, then) { dialogs.prompt(label, words, dflt === null || dflt === undefined ? "" : String(dflt), function (v) { then(String(v || "").trim()) }) }
    function modeOpen(key) {
        var m = modeOf(key)
        if (!m) return
        var o = []
        if (key === "aprs") {
            o.push({t: "Callsign: " + (modeCall || "not set") + " — change it…", fn: function () {
                rm.modeAsk("Your callsign", "With an SSID if you use one, like N0CALL-7. The ham bands are open on this kit with no gate, so holding the licence is yours.", rm.modeCall, function (v) { rm.modeCall = v.toUpperCase(); rm.modeOpen(key) }) }})
            o.push({t: "A message…", fn: function () {
                if (!rm.modeCall) { rm.say("set your callsign first", true); return }
                rm.modeAsk("The message", "Plain text, up to 256 characters.", "", function (v) { rm.modeThen({kind: "aprs", source: rm.modeCall, info: v}, m) }) }})
            o.push({t: "A position report…", fn: function () {
                if (!rm.modeCall) { rm.say("set your callsign first", true); return }
                rm.modeAsk("Latitude", "Decimal degrees, south negative.", "", function (la) {
                    rm.modeAsk("Longitude", "Decimal degrees, west negative.", "", function (lo) {
                        rm.modeAsk("Comment", "Shown next to the symbol. Up to 43 characters.", "", function (cm) {
                            rm.modeThen({kind: "aprs", source: rm.modeCall, lat: +la, lon: +lo, comment: cm}, m) }) }) }) }})
        } else if (key === "rtty") {
            o.push({t: "Send text…", fn: function () {
                rm.modeAsk("The text", "Letters, digits and simple punctuation: ITA2 has no lower case.", "", function (v) {
                    rm.modeAsk("Frequency", "In MHz. An HF ham band.", "7.040", function (f) { rm.modeThen({kind: "rtty", text: v, mhz: +f}, m) }) }) }})
        } else if (key === "paint") {
            o.push({t: "Paint text…", fn: function () {
                rm.modeAsk("The text", "A-Z, 0-9, space, - . / - it is drawn in a small font across the waterfall.", "SPECTRAL", function (v) {
                    rm.modeAsk("Frequency", "In MHz.", "433.92", function (f) { rm.modeThen({kind: "paint", text: v, mhz: +f}, m) }) }) }})
        } else if (key === "sstv") {
            ;(m.submodes || []).forEach(function (sm) {
                o.push({t: sm.name + " · " + sm.size + " · " + Math.round(sm.secs) + " s", fn: function () {
                    rm.modeAsk("The text on the card", "Up to sixteen characters, drawn over colour bars. A-Z, 0-9 and - . / are what the font has.", "SPECTRAL", function (v) {
                        rm.modeAsk("Frequency", "In MHz. An HF or 2 m ham band.", "14.230", function (f) { rm.modeThen({kind: "sstv", sstv: sm.key, text: v, mhz: +f}, m) }) }) }}) })
        } else if (key === "voice") {
            o.push({t: "CTCSS: " + (modeTone ? modeTone + " Hz" : "none") + " — change it…", fn: function () {
                var tones = [{t: "None", fn: function () { rm.modeTone = 0; rm.modeOpen(key) }}]
                ;((rm.tx && rm.tx.ctcss) || []).forEach(function (t) { tones.push({t: t + " Hz", fn: function () { rm.modeTone = t; rm.modeOpen(key) }}) })
                rm.dialogs.menu("CTCSS tone", "The sub-audible tone a receiver listens for. From the published list.", tones) }})
            o.push({t: "Send a recording…", fn: function () { rm.modeVoice(m) }})
        }
        dialogs.menu(String(m.name), m.what + "\nBand: " + m.band + "\nCHECKED: " + m.checked, o)
    }
    function modeVoice(m) {
        hub.get("/api/recs", function (r) {
            var items = ((r && r.items) || []).filter(function (x) { return x.kind !== "iq" })
            if (!items.length) { rm.say("no sound recordings yet - record one on Listen first", true); return }
            rm.dialogs.menu("Which recording", "Its sound is frequency-modulated, with the CTCSS tone under it if one is set.",
                items.map(function (x) { return {t: String(x.label || x.name), fn: function () {
                    rm.modeAsk("Frequency", "In MHz.", "144.39", function (f) {
                        var o = {kind: "voice", name: x.name, mhz: +f}
                        if (rm.modeTone) o.ctcss = rm.modeTone
                        rm.modeThen(o, m) }) }} })) })
    }
    function modeThen(o, m) {
        ready(o, "Checking builds the samples and reads them back where that is possible; nothing is transmitted. Sending is the real thing" + (txRadio === "" ? ", and there is no transmit-capable radio on this kit yet." : ".") + "\nCHECKED: " + ((m && m.checked) || ""))
    }

    // ---- RDS: a made-up FM station on 88-108 MHz, under 47 CFR 15.239
    // The FM band opens for THIS only; the tone and OOK paths stay blocked from it. The field strength cannot be
    // guaranteed in software, so the rule is shown, the gain is capped, and staying within it is the operator's job.
    property real rdsMhz: 98.1
    property string rdsPi: "2ABC"
    property string rdsPs: "DIGI FM"
    property string rdsRt: "Spectral test transmitter"
    property int rdsPty: 0
    property bool rdsTone: false
    function rdsMenu() { txLoad(function () {
        var info = (rm.tx && rm.tx.rds) || null
        if (!info) { rm.say("this kit has no RDS transmitter", true); return }
        var ptyName = (info.ptys || [])[rm.rdsPty] || String(rm.rdsPty)
        var words = (rm.txRadio !== "" ? "Radio: " + rm.txRadio + ". " : "There is no transmit-capable radio on this kit, so Send refuses. ") + (info.rule || "")
        rm.dialogs.menu("RDS: a made-up FM station", words, [
            {t: "Frequency: " + rm.rdsMhz.toFixed(2) + " MHz — change…", fn: function () {
                rm.dialogs.prompt("Frequency (MHz)", "Between " + (info.band || [88, 108])[0] + " and " + (info.band || [88, 108])[1] + " MHz (the FM broadcast band).", String(rm.rdsMhz),
                                  function (v) { var n = parseFloat(v); if (!isNaN(n)) rm.rdsMhz = n; rm.rdsMenu() }) }},
            {t: "Station name (PS): " + rm.rdsPs + " — change…", fn: function () {
                rm.dialogs.prompt("Station name", "Up to 8 characters — what a car radio shows.", rm.rdsPs, function (v) { rm.rdsPs = String(v || "").slice(0, 8); rm.rdsMenu() }) }},
            {t: "RadioText: " + (rm.rdsRt.length > 18 ? rm.rdsRt.slice(0, 18) + "…" : rm.rdsRt) + " — change…", fn: function () {
                rm.dialogs.prompt("RadioText", "Up to 64 characters — the scrolling text.", rm.rdsRt, function (v) { rm.rdsRt = String(v || "").slice(0, 64); rm.rdsMenu() }) }},
            {t: "Programme type: " + ptyName + " — change…", fn: function () {
                rm.dialogs.menu("Programme type", "What kind of station it says it is.",
                    (info.ptys || []).map(function (name, i) { return {t: name || "(" + i + ")", fn: function () { rm.rdsPty = i; rm.rdsMenu() }} })) }},
            {t: "PI code: 0x" + rm.rdsPi + " — change…", fn: function () {
                rm.dialogs.prompt("PI code", "Four hex digits (the station identifier).", rm.rdsPi,
                                  function (v) { rm.rdsPi = String(v || "").replace(/[^0-9a-fA-F]/g, "").slice(0, 4) || "2ABC"; rm.rdsMenu() }) }},
            {t: "Test tone: " + (rm.rdsTone ? "on (1 kHz)" : "off (silent carrier)") + " — toggle", fn: function () { rm.rdsTone = !rm.rdsTone; rm.rdsMenu() }},
            {t: "Check it by decoding it", fn: function () { rm.rdsGo("tx_check") }},
            {t: "Send it", cls: "bad", fn: function () { rm.rdsGo("tx_send") }}]) }) }
    function rdsObj() {
        return {kind: "rds", pi: parseInt(rdsPi, 16), ps: rdsPs, rt: rdsRt, pty: rdsPty, mhz: rdsMhz, tone: rdsTone ? 1000 : null}
    }
    function rdsGo(what) {
        var o = rdsObj()
        if (what === "tx_check") {
            var a = {a: "tx_check"}
            for (var k in o) a[k] = o[k]
            hub.act(a, function (r) {
                var x = r && r.x && r.x.rds
                if (!x) return
                var rd = x.read || {}
                var d = (x.match ? "rdslib read the station back:" : "It did NOT read back as built:")
                    + "\n  name: " + String(rd.ps || "").trim() + "\n  text: " + String(rd.rt || "").trim()
                    + "\n  PI: 0x" + (rd.pi || "?") + (rd.ptyn ? "\n  type: " + rd.ptyn : "")
                    + "\n  quality: " + (rm.has(rd.q) ? rd.q + "%" : "?") + ", " + (rd.groups || 0) + " groups read"
                    + "\n\nThis FM-demodulated our own signal and read it with the same receiver that reads real stations. Nothing was transmitted and no radio was opened."
                rm.dialogs.menu(x.match ? "It reads back" : "It does not read back", d, [{t: "Back", fn: function () { rm.rdsMenu() }}]) })
            return
        }
        if (txRadio === "") { txSend(o); return }
        dialogs.confirm("Transmit RDS on " + rdsMhz.toFixed(2) + " MHz?",
            "An FM signal under 47 CFR 15.239 through " + txRadio + ". Keep within the field-strength limit yourself (a dummy load or a tiny antenna). It is logged.",
            function () { var a = {a: "tx_send"}; for (var k in o) a[k] = o[k]; hub.act(a) })
    }

    // ---- Security+ 1.0: Chamberlain, LiftMaster and Craftsman openers
    // An opener is programmed to ONE remote, so a typed-in identity opens nothing: the useful path is to read a
    // press of the client's own remote (Listen → Rec → read it as a remote, in Spectral's own window) and send
    // the next one. Their equipment, their say-so.
    property var secFixed: null
    property var secCounter: null
    property int secBand: 0
    function secMenu(pre) { txLoad(function () {
        var info = (rm.tx && rm.tx.secplus) || null
        if (!info) { rm.say("secplus.py is not on this kit", true); return }
        if (pre) { rm.secFixed = rm.has(pre.fixed) ? +pre.fixed : null; rm.secCounter = rm.has(pre.rolling) ? +pre.rolling : null }
        if (!rm.secBand) rm.secBand = (info.bands || [315])[0]
        var reads = (((rm.st.iqread || {}).named) || []).filter(function (n) { return String(n.model || "") === "Secplus-v1" })
        var o = []
        if (reads.length) o.push({t: "From a press you read (" + reads.length + ")…", fn: function () {
            rm.dialogs.menu("Which press", "These came out of the last recording you read. The identity is the remote’s own; the counter is where it was, and the next press goes three above it.",
                reads.map(function (n) { return {t: "remote " + (rm.has(n.remote_id) ? n.remote_id : "?") + " · " + (n.button_id || "button ?") + " · counter " + n.rolling,
                                                  fn: function () { rm.secMenu({fixed: n.fixed, rolling: n.rolling}) }} })) }})
        o.push({t: "Type an identity and counter…", fn: function () {
            rm.dialogs.prompt("The fixed code", "The 20-trinary-digit identity as a number — the recording reader prints it as \"fixed\". An opener is programmed to one remote, so an invented number opens nothing.",
                rm.secFixed === null ? "" : String(rm.secFixed), function (v) {
                    rm.dialogs.prompt("The counter", "Where that remote was. The next press is this plus " + (info.increment || 3) + ".", rm.secCounter === null ? "0" : String(rm.secCounter),
                        function (c) { rm.secFixed = +v; rm.secCounter = +c; rm.secMenu(null) }) }) }})
        o.push({t: "Band: " + rm.secBand + " MHz — change it", fn: function () {
            rm.dialogs.menu("Which band", "These openers use both. The remote you read was on one of them — the recording’s own file name says which.",
                (info.bands || []).map(function (b) { return {t: b + " MHz", fn: function () { rm.secBand = b; rm.secMenu(null) }} })) }})
        if (rm.secFixed !== null && rm.secCounter !== null) {
            var nxt = rm.secCounter + (info.increment || 3)
            o.push({t: "The next press (counter " + nxt + ")…", fn: function () { rm.secThen({kind: "secplus", fixed: rm.secFixed, counter: rm.secCounter, next: true, mhz: rm.secBand, repeats: 3}) }})
            o.push({t: "This press again (counter " + rm.secCounter + ")…", fn: function () { rm.secThen({kind: "secplus", fixed: rm.secFixed, counter: rm.secCounter, mhz: rm.secBand, repeats: 3}) }})
        }
        rm.dialogs.menu("Security+ 1.0 (garage doors)",
            "Chamberlain, LiftMaster and Craftsman openers on " + (info.bands || []).join(" and ") + " MHz.\n"
            + (rm.secFixed === null ? "No identity yet: read a press of the client’s own remote, or type its fixed code." : "Identity " + rm.secFixed + ", counter " + rm.secCounter + ".")
            + "\nCHECKED: " + (info.checked || ""), o) }) }
    function secThen(o) {
        ready(o, "Checking builds the samples and hands them to rtl_433 as a file — no radio is opened — and it says back which remote, which button and which counter it read. Sending is the real thing"
                 + (txRadio === "" ? ", and there is no transmit-capable radio on this kit yet." : ".") + "\nThis is somebody’s door: their equipment, their say-so.")
    }

    // ---- KeeLoq (HCS200/HCS300): read a captured frame, or build one by its fields
    // Most of a KeeLoq frame is not encrypted, so a capture gives up the serial, the button and the flags. What it
    // CANNOT do is open anything: the hopping half is checked against a manufacturer key that is not in the frame.
    property string klSerial: "1234567"
    property int klButton: 0
    property string klHop: "89ABCDEF"
    function klMenu() { txLoad(function () {
        var info = (rm.tx && rm.tx.keeloq) || null
        if (!info) { rm.say("keeloq.py is not on this kit", true); return }
        var caps = (((rm.st.iqread || {}).records) || []).filter(function (r) { return String(r.bits || "").length === 66 })
        rm.dialogs.menu("KeeLoq remote",
            "KeeLoq is the hopping-code encoder in a great many fobs, gate remotes and openers.\nWHAT THIS CANNOT DO: " + (info.cannot || "") + ".\nCHECKED: " + (info.checked || "") + ".",
            [{t: "Read a captured frame…" + (caps.length ? " (" + caps.length + " of 66 bits)" : ""), fn: function () { rm.klRead(caps) }},
             {t: "Build a frame by its fields…", fn: function () { rm.klBuild() }}]) }) }
    function klRead(caps) {
        var show = function (r) { rm.dialogs.info("That frame", (r && r.msg) || "it could not be read") }
        if (!caps.length) {
            dialogs.prompt("The frame", "Paste 66 bits of 0 and 1. A capture read on Files → Read it as a remote gives them, and a KeeLoq frame is always 66 bits long.", "",
                           function (v) { hub.act({a: "keeloq_read", bits: String(v || "").trim()}, show) })
            return
        }
        dialogs.menu("Which capture", "Only the 66-bit ones are shown: that is a KeeLoq frame’s length.",
            caps.map(function (c) { return {t: (c.family || "unnamed") + " · " + String(c.bits || "").slice(0, 24) + "…", fn: function () { hub.act({a: "keeloq_read", bits: c.bits}, show) }} }))
    }
    function klBuild() {
        dialogs.prompt("Whose remote", "The 28-bit serial number, in hex - seven hex digits. A capture read as KeeLoq tells you the one in front of you.", klSerial, function (sn) {
            rm.dialogs.prompt("Which button", "The button value, 0 to 15. All four together is the learn indication.", String(rm.klButton), function (bt) {
                rm.dialogs.prompt("The hopping value", "Eight hex digits. A receiver checks this against its own counter with a key that is not in the frame, so ANY value you put here will be rejected by a real receiver - this is for watching how one behaves, not for opening anything.", rm.klHop, function (hp) {
                    rm.dialogs.prompt("Frequency", "In MHz. These remotes are found on 300, 315, 390, 418 and 433.92.", "433.92", function (mz) {
                        rm.klSerial = String(sn || "").trim(); rm.klButton = parseInt(bt, 10) || 0; rm.klHop = String(hp || "").trim()
                        rm.klThen({kind: "keeloq", serial: parseInt(rm.klSerial, 16), button: rm.klButton, hop: parseInt(rm.klHop, 16), mhz: +mz, te: 400}) }) }) }) })
    }
    function klThen(o) {
        var info = (tx && tx.keeloq) || {}
        ready(o, "Checking builds the frame and hands it to rtl_433, which reads the serial, the button, the hopping value and both flags back. Nothing is sent and no radio is opened.\nREMEMBER: " + (info.cannot || "") + ".")
    }

    // ---- selective call, DTMF, coaster pagers and MDC-1200: call ONE unit or ONE pager
    property int sigBaud: 1200
    function sigOf(key) { var l = (tx && tx.signalling) || []; for (var i = 0; i < l.length; i++) if (l[i].key === key) return l[i]; return null }
    function sigMenu() { txLoad(function () {
        var l = (rm.tx && rm.tx.signalling) || []
        if (!l.length) { rm.say("signalling.py is not on this kit", true); return }
        var multi = !!(rm.tx && rm.tx.multimon)
        var sel = l.filter(function (f) { return f.kind === "selcall" }), pg = l.filter(function (f) { return f.kind === "pocsag" })
        rm.dialogs.menu("Call one unit, or one pager",
            "Selective call names a radio by number; POCSAG pages a coaster; MDC-1200 is what a Motorola two-way sends as its own ID. "
            + (multi ? "multimon-ng is on this kit, so \"Check it\" reads the first two back here." : "multimon-ng is NOT on this kit, so the first two cannot be checked here.")
            + "\nMDC-1200 checks itself through the signal instead: nothing decodes it on this kit.",
            [{t: "Selective call (" + sel.length + " standards)…", fn: function () {
                rm.dialogs.menu("Which standard", "The family your radios use. They share tones, so the wrong one sends the wrong digits.",
                    sel.map(function (f) { return {t: f.name + " · " + f.ms + " ms a tone", fn: function () { rm.sigDigits(f) }} })) }},
             {t: "DTMF…", fn: function () { rm.sigDigits(rm.sigOf("DTMF")) }},
             {t: "Page a coaster (POCSAG)…", fn: function () {
                rm.dialogs.menu("Which rate", "Most venue systems are 512 or 1200. The system’s own paperwork says which.",
                    pg.map(function (f) { return {t: String(f.name), fn: function () { rm.sigBaud = f.baud; rm.sigPager(f) }} })) }},
             {t: "MDC-1200 unit ID…", fn: function () { rm.mdcAsk() }},
             {t: "Read a recording for pagers and signalling…", fn: function () { rm.sigPick() }}]) }) }
    function sigDigits(f) {
        if (!f) return
        dialogs.prompt(String(f.name), f.what + "\nSymbols: " + (f.symbols || "") + "\nCHECKED: " + f.checked, "", function (v) {
            rm.dialogs.prompt("Frequency", "In MHz. 433.92 is the ISM centre; the amateur bands are open too.", "433.92", function (mz) {
                rm.sigThen({kind: f.kind === "dtmf" ? "dtmf" : "selcall", standard: f.key, digits: String(v || "").toUpperCase(), mhz: +mz}, f) }) })
    }
    function sigPager(f) {
        dialogs.prompt("Which pager", "Its address, 0 to 2097151 - the number printed on the coaster or in the system’s list.", "", function (ad) {
            rm.dialogs.prompt("The message", "Text for an alphanumeric pager, or digits for a numeric one. Leave it empty to page with no message.", "", function (msg) {
                rm.dialogs.prompt("Frequency", "In MHz. The low-cost coaster systems are on 433.92. A 467 MHz venue system is NOT in the transmit guard - it is licensed land-mobile, not ISM - so it can be received here but not transmitted to.", "433.92", function (mz) {
                    var digits = /^[0-9]+$/.test(String(msg || "")), o = {kind: "pocsag", address: parseInt(ad, 10) || 0, baud: rm.sigBaud, "function": digits ? 0 : 3, mhz: +mz}
                    if (String(msg || "") !== "") { if (digits) o.digits = String(msg); else o.text = String(msg) }
                    rm.sigThen(o, f) }) }) })
    }
    function sigThen(o, f) {
        ready(o, "Checking builds the samples and hands them to multimon-ng — no radio is opened, nothing is sent. Sending is the real thing"
                 + (txRadio === "" ? ", and there is no transmit-capable radio on this kit yet." : ".") + "\nCHECKED: " + ((f && f.checked) || ""))
    }
    // MDC-1200: the burst a commercial two-way sends to say which handset it is. The op and arg bytes mean
    // whatever these radios were programmed to mean, so they are asked for as numbers, not offered as a menu.
    function mdcAsk() {
        var info = (tx && tx.mdc) || null
        if (!info) { say("mdc.py is not on this kit", true); return }
        dialogs.prompt("Which unit", "The unit number, 0 to 65535 - four hex digits on the radio’s own display. This is the number a dispatch console shows when that handset keys up.", "", function (u) {
            rm.dialogs.prompt("Op and arg", "Two bytes in hex, separated by a space. 01 80 is the pairing used for a plain unit ID. What any other pair means is set by how these radios were programmed, so this asks rather than offering a list we would be making up.", "01 80", function (oa) {
                rm.dialogs.prompt("Frequency", "In MHz. MDC rides in the voice audio of an ordinary FM channel, so this is the channel the radios are on. Land-mobile channels are licensed, not ISM.", "433.92", function (mz) {
                    var b = String(oa || "01 80").trim().split(/[\s,]+/)
                    rm.mdcThen({kind: "mdc", unit: parseInt(u, 10) || 0, op: parseInt(b[0] || "01", 16), arg: parseInt(b[1] || "80", 16), mhz: +mz}) }) }) })
    }
    function mdcThen(o) {
        var info = (tx && tx.mdc) || {}
        var hex = function (n) { return ("0" + (n || 0).toString(16).toUpperCase()).slice(-2) }
        ready(o, "Checking builds the burst, modulates it, demodulates it and reads it back - and breaks bits on purpose to show the error correction is doing something. No radio is opened and nothing is sent. Sending is the real thing"
                 + (txRadio === "" ? ", and there is no transmit-capable radio on this kit yet." : ".")
                 + "\nunit " + (o.unit || 0) + ", op " + hex(o.op) + " arg " + hex(o.arg)
                 + "\nCHECKED: " + (info.checked || "")
                 + "\nIt carries enough correction for " + (info.corrects || 0) + " wrong bits in a frame, and goes quiet rather than guessing past that.")
    }
    // the receive half, and the one that earns its keep at a venue
    function sigPick() {
        hub.get("/api/recs", function (r) {
            var items = ((r && r.items) || []).filter(function (x) { return x.kind === "iq" })
            if (!items.length) { rm.say("no raw recordings yet - record I/Q on Listen first", true); return }
            rm.dialogs.menu("Which recording", "It is frequency-demodulated and read for pager traffic (POCSAG and FLEX), two-tone sequential paging, SAME alert headers, selective call, DTMF and MDC-1200 unit IDs. Nothing is transmitted and nothing is saved.",
                items.map(function (x) { return {t: String(x.label || x.name), fn: function () { hub.act({a: "rec_signals", name: x.name}, function (ok) { if (ok && ok.ok) { rm.sigWatch = x.name; sigAgain.restart() } }) }} })) })
    }
    property string sigWatch: ""
    Timer { id: sigAgain; interval: 700; repeat: true; onTriggered: rm.sigBox() }   // while it reads, the box keeps up
    function sigBody() { return Readers.signalling(st.signals || ({})) }
    function sigBox() {
        var s = st.signals || ({})
        var o = []
        if (!s.running) { sigAgain.running = false; o.push({t: "Read it again", fn: function () { hub.act({a: "rec_signals", name: s.name || rm.sigWatch}, function () { sigAgain.restart() }) }}) }
        dialogs.menu("Pagers and signalling in " + (s.name || rm.sigWatch || "the recording"), sigBody(), o)
    }

    // ---- a KISS TNC for another program: it listens on the loopback and reads what a program hands it
    function kissMenu() {
        var k = st.kiss || ({}), c = k.counts || ({})
        var d = "A program on your laptop can hand this kit AX.25 frames over KISS. It listens on " + (k.host || "127.0.0.1") + ":" + (k.port || 8001)
            + " — the loopback only, so a program elsewhere reaches it over Web Access.\n"
            + (k.running ? "OPEN since it was started · " + (k.clients || 0) + " connected · " + (c["in"] || 0) + " frames in, " + (c.out || 0) + " out, " + (c.params || 0) + " parameter commands"
                         : "Closed." + (k.err ? " Last error: " + k.err : ""))
            + "\nNothing is transmitted: a frame handed to it is read, counted and logged, and would go out through the transmit rails when there is a radio."
            + "\nCHECKED: kissutil, which ships with direwolf and which we did not write, both directions."
        var o = []
        o.push(k.running ? {t: "Close it", cls: "bad", fn: function () { hub.act({a: "kiss_off"}) }} : {t: "Open it", fn: function () { hub.act({a: "kiss_on"}) }})
        if (k.kissutil) o.push({t: "Check it against kissutil…", fn: function () { rm.txSend({}, "kiss_check") }})
        if (k.running) o.push({t: "Push a frame to the program…", fn: function () {
            rm.dialogs.prompt("A monitor line", "In the form every packet monitor prints: SOURCE>DEST,PATH:text. It is built into an AX.25 frame and handed to whatever is connected.",
                              "W5XYZ-1>APZDGI,WIDE2-1:hello", function (v) { hub.act({a: "kiss_push", line: v}) }) }})
        if ((k.heard || []).length) o.push({t: "What the program has sent (" + k.heard.length + ")", fn: function () {
            rm.dialogs.info("Frames from the program", (k.heard || []).map(function (h) { return (h.read || h.err || "?") + "  (" + h.bytes + " bytes)" }).join("\n") || "nothing yet") }})
        if (Object.keys(k.params || {}).length) o.push({t: "The parameters it set", fn: function () {
            rm.dialogs.info("Parameters", Object.keys(k.params).map(function (n) { return n + ": " + k.params[n] }).join("\n")) }})
        dialogs.menu("A KISS TNC for another program", d, o)
    }

    readonly property var keys: zone === "rows" ? [["▲▼", "move"], ["A", "press"], ["▶", "heard"], ["B", "back"], ["Y", "stop radio"]]
        : zone === "list" ? [["▲▼", "code"], ["◀", "rows"], ["▶", "details"], ["B", "back"], ["Y", "stop radio"]]
        : [["▲▼", "scroll"], ["◀", "heard"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (zone === "rows") {
            if (name === "up") row = Math.max(0, row - 1)
            else if (name === "down") row = Math.min(rowsModel.length - 1, row + 1)
            else if (name === "a") press(row)
            else if (name === "right" && found.length) zone = "list"
        } else if (zone === "list") {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(found.length - 1, sel + 1)
            else if (name === "left") zone = "rows"
            else if (name === "right" || name === "a") zone = "detail"
            if (name === "up" || name === "down") det.contentY = 0
        } else {
            if (name === "up" || name === "down") det.scrollBy(name === "down" ? 60 : -60)
            else if (name === "pgup" || name === "pgdn") det.scrollBy(name === "pgdn" ? 200 : -200)
            else if (name === "left") zone = "list"
        }
    }

    // ---- the rows
    Column {
        id: rows
        x: Theme.px(8); y: Theme.px(8); width: Theme.px(300); spacing: Theme.px(5)
        Repeater {
            model: rm.rowsModel
            SetRow {
                width: rows.width; plain: true
                label: modelData[0]; value: modelData[1]
                current: rm.zone === "rows" && rm.row === index
                on: (index === 1 && rm.running) || (index === 4 && rm.txRadio !== "")
                onPicked: { rm.zone = "rows"; rm.row = index; rm.press(index) }
            }
        }
        Text {
            width: parent.width; wrapMode: Text.WordWrap; topPadding: Theme.px(4)
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: "Point the remote at the kit and press its button twice. The code either repeats (fixed, and replayable) or changes (rolling). Transmit is the last row and is logged." + (rm.txRadio === "" ? " There is no transmit-capable radio on this kit yet, so it refuses." : "")
        }
    }

    // ---- the top line
    Rectangle {
        id: top_
        anchors { left: rows.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8) }
        y: Theme.px(8); height: Theme.px(46)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Text { x: Theme.px(10); y: Theme.px(6); text: "Remotes · gates, fobs and call buttons"; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead } }
        Text {
            x: Theme.px(10); y: Theme.px(25); width: parent.width - Theme.px(20); elide: Text.ElideRight
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: rm.running ? rm.packets + " press(es) heard · " + rm.found.length + " different code(s)" : "receive only · nothing here transmits"
        }
    }

    // ---- heard
    Rectangle {
        id: heard
        anchors { left: top_.left; top: top_.bottom; topMargin: Theme.px(6); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        width: Math.round((top_.width - Theme.px(6)) * 0.52)
        radius: Theme.px(5); color: Theme.panel; border.width: rm.zone === "list" ? Theme.px(2) : Theme.hair; border.color: rm.zone === "list" ? Theme.amber : Theme.line
        Text {
            id: hh
            x: Theme.px(8); y: Theme.px(6); text: "HEARD" + (rm.found.length ? " (" + rm.found.length + ")" : "")
            color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.4 * Theme.u }
        }
        Text {
            visible: !rm.found.length
            x: Theme.px(8); y: Theme.px(28); width: parent.width - Theme.px(16); wrapMode: Text.WordWrap
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: !hub.online ? "" : !rm.running ? "Not listening yet. A on “Listening” starts it."
                : rm.packets ? "Heard " + rm.packets + " signal(s) on " + rm.band.toFixed(2) + " MHz, but none sliced cleanly. Try closer to the remote, or another band."
                : "Listening on " + rm.band.toFixed(2) + " MHz. Press the remote’s button, twice."
        }
        ListView {
            id: list
            x: Theme.px(4); y: Theme.px(24); width: parent.width - Theme.px(8); height: parent.height - y - Theme.px(6)
            clip: true; interactive: false; model: rm.found
            currentIndex: rm.sel
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Item {
                readonly property bool current: rm.sel === index
                width: list.width; height: Theme.px(24)
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Text {
                    id: bg
                    anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    text: (modelData.bits + "b · " + rm.badge(modelData) + (modelData.count > 1 ? " · x" + modelData.count : "")).toUpperCase()
                    color: rm.verdictColor(modelData); font { family: Theme.sans; pixelSize: Theme.tiny; bold: !!modelData.proved; letterSpacing: 0.6 * Theme.u }
                }
                Text {
                    anchors { left: parent.left; leftMargin: Theme.px(8); right: bg.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: String(modelData.code_hex || (modelData.bits + " bits")); textFormat: Text.PlainText; elide: Text.ElideRight
                    color: Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                }
                MouseArea { anchors.fill: parent; onClicked: { rm.zone = "list"; rm.sel = index } }
            }
        }
    }

    // ---- the selected one
    Rectangle {
        anchors { left: heard.right; leftMargin: Theme.px(6); right: top_.right; top: heard.top; bottom: heard.bottom }
        radius: Theme.px(5); color: Theme.panel; border.width: rm.zone === "detail" ? Theme.px(2) : Theme.hair; border.color: rm.zone === "detail" ? Theme.amber : Theme.line
        Flickable {
            id: det
            anchors { fill: parent; margins: Theme.px(8) }
            clip: true; interactive: false; contentHeight: dcol.height
            function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
            Column {
                id: dcol
                visible: rm.f !== null
                width: det.width; spacing: Theme.px(2)
                readonly property var f: rm.f || ({})
                component Head: Text { topPadding: Theme.px(6); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u } }
                component Small: Text { width: dcol.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; visible: text !== ""; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                Text { width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; text: String(dcol.f.code_hex || ((dcol.f.bits || 0) + " bits")); color: Theme.text; font { family: Theme.mono; pixelSize: Theme.lead; bold: true } }
                Text {
                    width: parent.width; wrapMode: Text.WordWrap; color: rm.verdictColor(rm.f); font { family: Theme.sans; pixelSize: Theme.body; bold: true }
                    text: dcol.f.proved ? (dcol.f.proved === "fixed" ? "Fixed — confirmed: the same code came back" : "Rolling — confirmed: the code changed between presses")
                        : dcol.f.repeats === "fixed" ? "Fixed, by its shape — press again to confirm" : dcol.f.repeats === "rolling" ? "Rolling, by its shape — press again to confirm" : "Not yet known — press again"
                }
                Small { text: String(dcol.f.summary || "") }
                Head { text: "ENCODER" }
                Text {
                    width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                    text: String(dcol.f.family || "no family matched this shape") + (dcol.f.confidence && dcol.f.confidence !== "none" ? " (" + dcol.f.confidence + ")" : "")
                }
                Small { text: String(dcol.f.note || "") }
                Head { visible: !!(dcol.f.alternatives && dcol.f.alternatives.length); text: "COULD ALSO BE" }
                Small { text: (dcol.f.alternatives || []).join(" · ") }
                Head { visible: fields.count > 0; text: "FRAME" }
                Repeater {
                    id: fields
                    model: { var o = dcol.f.fields || {}, l = []; for (var k in o) l.push([k, String(o[k])]); return l }
                    Item {
                        width: dcol.width; height: fv.height
                        Text { width: Theme.px(66); elide: Text.ElideRight; textFormat: Text.PlainText; text: modelData[0]; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                        Text { id: fv; x: Theme.px(72); width: parent.width - x; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; text: modelData[1]; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
                    }
                }
                Head { text: "SIGNAL" }
                Small {
                    text: { var x = dcol.f; return [(x.bits || 0) + " bits", x.modulation || "", x.pulses ? x.pulses + " pulses" : "", x.width_us ? (x.width_us / 1000).toFixed(1) + " ms" : "",
                                                    rm.has(x.snr) ? "SNR " + x.snr + " dB" : "", "heard " + (x.count || 0) + (x.count === 1 ? " time" : " times")].filter(function (v) { return v }).join(" · ") }
                }
                Head { visible: !!dcol.f.flex_spec; text: "REPRODUCIBLE AS" }
                Text { visible: !!dcol.f.flex_spec; width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; text: dcol.f.flex_spec ? "-X '" + dcol.f.flex_spec + "'" : ""; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small } }
            }
        }
    }
}
