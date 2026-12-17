// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Settings: the kit's own switches and this window's. Left: the rows, in the page's order. Right: the battery,
// the temperature and the GPS.
// The rails, Web Access, its adapters, Tailscale, the ARTEX window and the self-check all go to the kit's server,
// with the page's own words and its confirms. Home tiles, the screen it opens on, the waterfall's colours and
// Reset are this window's own settings (kept beside the user's others on the kit, as the page keeps its own in
// the browser). The stopwatch, the password and the antenna length are worked out here and kept nowhere.
Item {
    id: set
    property var st: ({})
    property var dialogs: null
    property var home: null
    property bool live: false
    signal back()
    signal say(string message, bool bad)
    signal fullScreen()

    readonly property var kit: st.kit || ({})
    readonly property var rails: kit.rails || ({})
    readonly property var pr: st.phone_remote || ({on: false, secs: 0})
    readonly property var ts: kit.tailscale || ({})
    readonly property var aw: kit.artex_window || ({})
    readonly property var sck: st.selfcheck || ({})
    property string rowId: "GPS"
    property double antMHz: 146.52
    property string pwd: ""
    // the stopwatch
    property double watchFrom: 0
    property double watchAcc: 0
    property string watchLap: ""
    property double watchNow: 0
    Timer { interval: 100; repeat: true; running: set.watchFrom > 0 && set.visible; onTriggered: set.watchNow = Date.now() }

    function has(v) { return v !== undefined && v !== null }
    function two(n) { return (n < 10 ? "0" : "") + n }
    function secsLeft(secs) { var s = Math.max(0, Math.round(secs || 0)); return s >= 3600 ? Math.floor(s / 3600) + " h " + two(Math.floor(s / 60) % 60) + " min" : s >= 60 ? Math.floor(s / 60) + " min" : s + " s" }
    function watchText() {
        var ms = watchAcc + (watchFrom ? Math.max(0, watchNow - watchFrom) : 0), s = ms / 1000
        return (s >= 60 ? Math.floor(s / 60) + "m " + (s % 60).toFixed(1) + "s" : s.toFixed(1) + " s") + (watchLap !== "" ? " · lap " + watchLap : "")
    }
    readonly property double antVf: 0.95         // the velocity factor of a real wire, as the page uses
    function antRows(mhz) {
        var wl = 299.792458 / mhz
        function f(m) { return (m >= 1 ? m.toFixed(2) + " m" : (m * 100).toFixed(1) + " cm") + " (" + (m * 39.3701).toFixed(1) + " in)" }
        return [["Full wave", f(wl * antVf)], ["Half wave", f(wl / 2 * antVf)], ["Five-eighths", f(wl * 0.625 * antVf)], ["Quarter wave", f(wl / 4 * antVf)]]
    }
    readonly property var palettes: [["spectral", "Spectral"], ["classic", "Classic"], ["grey", "Grey"], ["amber", "Amber"], ["ice", "Ice"]]
    function paletteName(k) { for (var i = 0; i < palettes.length; i++) if (palettes[i][0] === k) return palettes[i][1]; return k }
    readonly property var tiles: home ? home.tiles : []
    function tileName(k) { if (k === "home") return "Home"; for (var i = 0; i < tiles.length; i++) if (tiles[i][0] === k) return String(tiles[i][1]); return k }
    readonly property string sckWord: {
        var s = sck, it = (s.items || [])
        if (s.running) return "checking… " + it.length + " of " + (s.total || 8)
        if (!it.length) return "run it"
        var bad = it.filter(function (x) { return x.ok === false }).length, skip = it.filter(function (x) { return x.ok === null }).length
        return bad ? bad + " FAILED" : skip ? (it.length - skip) + " passed, " + skip + " skipped" : "all " + it.length + " passed"
    }

    // ---------------------------------------------------------------- the rows: {id, k, v, head, cls}
    readonly property var rows: {
        var out = [], i
        function head(t) { out.push({id: "", k: t, v: "", head: true, cls: ""}) }
        function row(id, k, v, cls) { out.push({id: id, k: k, v: v, head: false, cls: cls || ""}) }
        head("POWER SWITCHES (AIO BOARD)")
        ;[["GPS", "GPS"], ["LORA", "LoRa (mesh)"], ["SDR", "SDR"]].forEach(function (r) {
            var v = set.rails[r[0]]
            row(r[0], r[1], !set.has(v) ? "?" : v ? "ON" : "off", v ? "on" : "")
        })
        row("", "AIO USB (shown only)", !has(rails.USB) ? "?" : rails.USB ? "ON" : "off", rails.USB ? "on" : "")
        head("SCREEN AND LOOK")
        row("screen", "Radio window", startWindowed ? "window" : "full screen", "")
        row("theme", "Theme", Theme.lookName, "")
        row("draw", "Drawing", drawBackend === "gpu" ? "GPU (OpenGL)" : "plain painter", drawBackend === "gpu" ? "on" : "")
        row("wfpal", "Waterfall colours", paletteName(prefs.palette), "")
        head("WEB ACCESS")
        row("phone", "Access", pr.on ? "on · " + secsLeft(pr.secs) + " left" : "off", pr.on ? "on" : "")
        for (i = 0; i < 2; i++) {
            var slots = pr.slots || ["", ""], ifc = slots[i] || "", a = null
            ;(pr.adapters || []).forEach(function (x) { if (x.ifc === ifc) a = x })
            row("adapter" + i, "Adapter " + (i + 1), ifc === "" ? "Off" : a ? a.label + " · " + a.addr : ifc + " · not connected", a ? "on" : "")
        }
        if (ts.have !== false) row("tailscale", "Tailscale", ts.up ? "on" + (ts.ip ? " · " + ts.ip : "") : ts.state === "NeedsLogin" ? "sign in needed" : ts.running ? "starting…" : "off", ts.up ? "on" : "")
        if (aw.have !== false) row("artexwin", "ARTEX window", aw.open ? "OPEN" + (aw.until ? " until " + aw.until : "") : "closed", aw.open ? "on" : "")
        head("TOOLS")
        row("tiles", "Home tiles", prefs.hidden.length ? (tiles.length - prefs.hidden.length) + " of " + tiles.length + " shown" : "all " + tiles.length + " shown", "")
        row("start", "Opens on", tileName(prefs.startOn), "")
        row("watch", "Stopwatch", watchText(), "")
        row("pwd", "Password", pwd !== "" ? pwd : "make one", "")
        row("audio", "Audio test", "in the web window", "")
        row("selfcheck", "Self-check", sckWord, sck.running ? "on" : "")
        row("reset", "Reset this window", "settings only", "")
        head("ANTENNA")
        row("ant", "Antenna length", antMHz.toFixed(3) + " MHz · " + antRows(antMHz)[3][1].split(" (")[0] + " quarter", "")
        return out
    }
    readonly property var picks: { var p = []; for (var i = 0; i < rows.length; i++) if (!rows[i].head && rows[i].id !== "") p.push(i); return p }
    readonly property int rowAt: { for (var i = 0; i < picks.length; i++) if (rows[picks[i]].id === rowId) return i; return 0 }

    // ---------------------------------------------------------------- pressing
    function rail(name) {
        var on = !rails[name]
        function go() { hub.act({a: "rail", name: name, on: on}) }
        if (!on && name === "SDR") dialogs.confirm("Switch the SDR off?", "Whatever is using it stops.", go)
        else if (name === "LORA") dialogs.confirm("Switch LoRa power " + (on ? "on" : "off") + "?", on ? "Meshtastic starts with it. For MeshCore use the Mesh screen instead." : "The mesh radio stops.", go)
        else go()
    }
    function press(id) {
        var i
        if (id === "GPS" || id === "LORA" || id === "SDR") rail(id)
        else if (id === "screen") fullScreen()
        else if (id === "draw") dialogs.info("Drawing", drawBackend === "gpu"
            ? "This window is drawing with OpenGL on the kit's own GPU (V3D), which is what the screen's driver offers when X runs on modesetting. Colours are 24-bit and the screen's rotation costs the processor nothing."
            : "This window is drawing with the plain painter on the processor. That is the right choice while X has no OpenGL of its own: Mesa would otherwise do OpenGL on the processor too, which costs far more. The window's own script looks this up when it starts; --gpu and --software say so by hand.")
        else if (id === "theme") dialogs.menu("Theme", "The window's colours. The same three the web window has, with the same names and the same values, so a kit set to one looks like itself in either window. This window keeps its own choice.",
            Theme.looks.map(function (L) {
                return {t: L.name + "  ·  " + (L.id === "orbiter" ? "the kit's own, with the starfield and the corner brackets"
                                                                  : L.id === "cyber" ? "the Remote Help palette: navy, cyan, fuchsia"
                                                                                     : "the original green look"),
                        cls: L.id === Theme.look ? "cur" : "", fn: function () { prefs.setTheme(L.id) }}
            }))
        else if (id === "wfpal") dialogs.menu("Waterfall colours", "The colours Listen's waterfall uses here. The web window keeps its own.",
            palettes.map(function (p) { return {t: p[1], cls: p[0] === prefs.palette ? "cur" : "", fn: function () { prefs.setPalette(p[0]) }} }))
        else if (id === "phone") dialogs.menu("Web Access", pr.on ? "On, " + secsLeft(pr.secs) + " left, on the chosen adapters. Pick a time, or turn it off."
                : "Off. Open Web Access on the chosen adapters for a set time; it closes by itself. A browser asks once to accept (or install) the kit's certificate (HTTPS).",
            [["Off", 0], ["15 minutes", 900], ["1 hour", 3600], ["4 hours", 14400], ["8 hours", 28800]].map(function (o) { return {t: o[0], fn: function () { hub.act({a: "phone_remote", secs: o[1]}) }} }))
        else if (id === "adapter0" || id === "adapter1") {
            var slot = id === "adapter0" ? 0 : 1, slots = (pr.slots || ["", ""]).slice(0, 2)
            while (slots.length < 2) slots.push("")
            var here = slots[slot], other = slots[slot ? 0 : 1], o = []
            o.push({t: "Off", cls: here === "" ? "cur" : "", fn: function () { set.setAdapter(slot, "") }})
            ;(pr.adapters || []).forEach(function (a) {
                o.push({t: a.label + " · " + a.addr + (a.ifc === other ? " · also Adapter " + (slot ? 1 : 2) : ""), cls: a.ifc === here ? "cur" : "", fn: function () { set.setAdapter(slot, a.ifc) }}) })
            if (!(pr.adapters || []).length) o.push({t: "No adapters with an address right now", cls: "bad", fn: function () {}})
            dialogs.menu("Adapter " + (slot + 1), "Which adapter answers Web Access here (over HTTPS). The two slots must be different.", o)
        }
        else if (id === "tailscale") hub.act({a: "tailscale", on: !ts.up})
        else if (id === "artexwin") hub.act({a: "artex_window", on: !aw.open, hours: 8})
        else if (id === "tiles") tilesMenu()
        else if (id === "start") {
            var o2 = [{t: "Home", cls: prefs.startOn === "home" ? "cur" : "", fn: function () { prefs.setStartOn("home") }}]
            tiles.forEach(function (t) { if (!prefs.isHidden(t[0])) o2.push({t: String(t[1]), cls: prefs.startOn === t[0] ? "cur" : "", fn: function () { prefs.setStartOn(String(t[0])) }}) })
            dialogs.menu("Opens on", "The screen this window shows when it starts.", o2)
        }
        else if (id === "watch") dialogs.menu("Stopwatch", watchText(), [
            {t: watchFrom ? "Stop" : "Start", fn: function () {
                if (set.watchFrom) { set.watchAcc += Math.max(0, Date.now() - set.watchFrom); set.watchFrom = 0 } else { set.watchFrom = Date.now(); set.watchNow = Date.now() } }},
            {t: "Lap", fn: function () { var ms = set.watchAcc + (set.watchFrom ? Date.now() - set.watchFrom : 0); set.watchLap = (ms / 1000).toFixed(1) + " s" }},
            {t: "Reset", cls: "bad", fn: function () { set.watchFrom = 0; set.watchAcc = 0; set.watchLap = "" }}])
        else if (id === "pwd") dialogs.menu("Password", "A random password, from the system's own generator. Shown here only — nothing is saved.",
            [12, 16, 24, 32].map(function (n) { return {t: n + " characters", fn: function () {
                set.pwd = prefs.password(n)
                set.dialogs.info("Password (" + n + " characters)", set.pwd + "\n\nIt is not saved anywhere, and this row clears when you leave Settings.") }} }))
        else if (id === "audio") dialogs.info("Audio test", "The 1 kHz tone is made by the browser, so it is in Spectral's own window: Settings → Audio test. This window has no sound of its own.")
        else if (id === "selfcheck") {
            var s = sck
            if ((s.items || []).length || s.running) sckBox()
            else dialogs.menu("Self-check", "Runs the radio tools against signals the kit makes for itself: Morse built and read back, noise that must read as nothing, three known VOR bearings, a stored sub-GHz capture, a transmit frame decoded back by rtl_433, the transmit band guard and the Files screen's rails. No radio is opened and nothing is transmitted. It takes a few seconds.",
                              [{t: "Run it", fn: function () { hub.act({a: "selfcheck"}) }}])
        }
        else if (id === "reset") dialogs.confirm("Reset this window's settings?", "The hidden Home tiles, the screen it opens on, the theme and the waterfall's colours go back to their defaults. Nothing on the kit changes, no recordings or captures are touched, and the web window keeps its own settings.",
                                                 function () { prefs.reset(); set.say("this window's settings are back to their defaults", false) })
        else if (id === "ant") antAsk()
    }
    function setAdapter(slot, ifc) {
        var slots = (pr.slots || ["", ""]).slice(0, 2)
        while (slots.length < 2) slots.push("")
        slots[slot] = ifc
        if (ifc !== "" && slots[slot ? 0 : 1] === ifc) slots[slot ? 0 : 1] = ""      // the two must differ: moving one frees the other
        hub.act({a: "phone_adapters", slots: slots})
    }
    function tilesMenu() {
        dialogs.menu("Home tiles", "A hides or shows a tile. Hidden ones stay reachable from the Index.",
            tiles.map(function (t) { return {t: (prefs.isHidden(t[0]) ? "✗ " : "✓ ") + t[1], cls: prefs.isHidden(t[0]) ? "" : "cur",
                                             fn: function () { prefs.toggleHidden(String(t[0])); set.tilesMenu() }} }))
    }
    function sckBox() {
        var s = sck, it = s.items || []
        var lines = it.map(function (x) { return (x.ok === true ? "✓" : x.ok === false ? "✗" : "–") + " " + x.label + "\n      " + x.detail }).join("\n")
        dialogs.menu(s.running ? "Checking the radio tools…" : String(s.summary || "Self-check"), (lines || "nothing yet") + (s.running ? "\n\n…still going" : ""),
                     [{t: s.running ? "Close (it carries on)" : "Run it again", fn: function () { if (!s.running) hub.act({a: "selfcheck"}) }}, {t: "Close", fn: function () {}}])
    }
    function antAsk() {
        var r = antRows(antMHz)
        dialogs.prompt("Antenna length", "At " + antMHz.toFixed(3) + " MHz — " + r.map(function (x) { return x[0] + ": " + x[1] }).join(" · ") + ". Type another frequency in MHz to work it out again.",
                       String(antMHz), function (txt) {
            var v = parseFloat(txt)
            if (!isFinite(v) || v <= 0 || v > 6000) { set.say("that is not a frequency in MHz", true); return }
            set.antMHz = v
            set.antAsk()
        })
    }
    onVisibleChanged: if (!visible) pwd = ""     // the password row does not outlive the screen

    readonly property var keys: [["▲▼", "move"], ["A", "press"], ["B", "back"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "up") rowId = rows[picks[Math.max(0, rowAt - 1)]].id
        else if (name === "down") rowId = rows[picks[Math.min(picks.length - 1, rowAt + 1)]].id
        else if (name === "pgup") rowId = rows[picks[Math.max(0, rowAt - 6)]].id
        else if (name === "pgdn") rowId = rows[picks[Math.min(picks.length - 1, rowAt + 6)]].id
        else if (name === "a") press(rowId)
    }

    // ================================================================ the rows
    Flickable {
        id: box
        x: Theme.px(8); y: Theme.px(8); width: parent.width - Theme.px(300); height: parent.height - Theme.px(16)
        clip: true; interactive: false; contentHeight: col.height
        function show(top, h) {
            if (top < Theme.px(40)) { contentY = 0; return }      // near the top: show the heading above it too
            if (top < contentY) contentY = Math.max(0, top - Theme.px(26))
            else if (top + h > contentY + height) contentY = Math.min(Math.max(0, contentHeight - height), top + h - height + Theme.px(4))
        }
    }
    Column {
        id: col
        parent: box.contentItem
        width: box.width; spacing: Theme.px(3)
        Repeater {
            model: set.rows
            Item {
                readonly property bool current: !modelData.head && modelData.id !== "" && set.rowId === modelData.id
                width: col.width; height: modelData.head ? Theme.px(24) : Theme.px(27)
                onCurrentChanged: if (current) box.show(y, height)
                Text {
                    visible: modelData.head
                    anchors { left: parent.left; leftMargin: Theme.px(2); bottom: parent.bottom; bottomMargin: Theme.px(3) }
                    text: modelData.k; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.2 * Theme.u }
                }
                Rectangle {
                    visible: !modelData.head
                    anchors.fill: parent; radius: Theme.px(5); color: Theme.panel2
                    opacity: modelData.id === "" ? 0.6 : 1
                    border.width: parent.current ? Theme.px(2) : Theme.hair; border.color: parent.current ? Theme.amber : Theme.line
                    Text { id: sk; x: Theme.px(9); anchors.verticalCenter: parent.verticalCenter; text: String(modelData.k).toUpperCase(); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small; letterSpacing: 0.6 * Theme.u } }
                    Text {
                        anchors { left: sk.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(9); verticalCenter: parent.verticalCenter }
                        horizontalAlignment: Text.AlignRight; elide: Text.ElideMiddle; textFormat: Text.PlainText; text: modelData.v
                        color: modelData.cls === "on" ? Theme.green : Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                    }
                    MouseArea { anchors.fill: parent; enabled: modelData.id !== ""; onClicked: { set.rowId = modelData.id; set.press(modelData.id) } }
                }
            }
        }
        Text {
            width: col.width; wrapMode: Text.WordWrap; topPadding: Theme.px(4); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
            text: { var pu = set.pr, at = (pu.links || []).map(function (l) { return l.url + " (" + l.via + ")" }).join(" · ")
                    return (pu.on ? (at ? "Web Access is open at " + at + "." : "Web Access is open, but no chosen adapter is up yet.") : "Web Access is off." )
                        + " Reset puts this window's own settings back only. Hidden tiles stay reachable from the Index." }
        }
    }

    // ================================================================ the kit itself
    Rectangle {
        anchors { left: box.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(8); top: parent.top; topMargin: Theme.px(8); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Column {
            x: Theme.px(12); y: Theme.px(10); width: parent.width - Theme.px(24); spacing: Theme.px(2)
            component Head: Text { topPadding: Theme.px(8); color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.2 * Theme.u } }
            component Big: Text { color: Theme.text; font { family: Theme.mono; pixelSize: Theme.display; bold: true } }
            component Small: Text { width: parent.width; wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
            Head { text: "BATTERY"; topPadding: 0 }
            Big { text: set.has((set.kit.bat || {}).pct) ? set.kit.bat.pct + "%" : "—" }
            Small { text: { var b = set.kit.bat || {}; return String(b.status || "") + (b.ac ? " · on the charger" : " · on battery") } }
            Head { text: "TEMPERATURE" }
            Big { text: set.has(set.kit.temp_c) ? set.kit.temp_c.toFixed(1) + " °C" : "—" }
            Small { text: !set.has(set.kit.temp_c) ? "not reported" : set.kit.temp_c >= 80 ? "hot — the CM4 throttles around 80 °C" : "the CM4 throttles when it gets hot" }
            Head { text: "GPS" }
            Text {
                width: parent.width; wrapMode: Text.WordWrap; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                text: { var g = set.kit.gps
                    if (!g) return "GPS power is off"
                    if (g.mode < 2) return "No fix yet" + (set.has(g.seen) ? " · " + g.seen + " satellites seen" : "")
                    return (g.mode === 3 ? "3D" : "2D") + " fix · " + (set.has(g.sats) ? g.sats + " satellites" : "") + "\n" + g.lat + ", " + g.lon + (set.has(g.alt) ? "\n" + Math.round(g.alt * 3.281) + " ft" : "") }
            }
            Small { visible: !!set.kit.gps && set.kit.gps.mode < 2; text: "Needs sky view." }
            Head { text: "THIS WINDOW" }
            Text {
                width: parent.width; wrapMode: Text.WordWrap; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                text: "spectral-native " + appVersion
            }
            Small { text: "Spectral's own window. The header's ⚙ SETTINGS, or Tab from Home, reaches this screen." }
        }
    }
}
