// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// Ham radio: a transceiver face, laid out the way a modern desktop radio lays one out - the readout and the
// meter across the top, the band scope and waterfall through the middle, soft keys along the bottom, and the
// transmit key under them. The scope is the same Waterfall the Listen screen uses, pointed at the receiver
// this card is already driving, with the memory channels marked on it.
//
// The key is held, never latched: it goes down on A's press (not on its repeats) and up on A's release, and also
// when this screen is left, a box opens over it, the window stops being the one in front, or the server stops
// answering the heartbeat sent three times a second while it is down. The server has its own dead-man (1.5 s
// without a heartbeat) and time-out behind that. It refuses to key without a transmit radio, off the ham bands
// or in a mode that does not transmit; this screen adds no way around any of it.
Item {
    id: ham
    property var st: ({})
    property var dialogs: null
    property bool live: false                    // this screen is the one shown, in the window in front, with no box over it
    readonly property var h: st.ham || null
    property int zone: 0                         // 0 the dial, 1 the soft keys, 2 the transmit key
    property int fkey: 0                         // which soft key has the focus
    property bool adjusting: false               // a continuous soft key (squelch, volume) is taking ◀▶
    property bool tx: false                      // our own key is down
    property var knob: null                      // the frequency while it is being turned, until the server has it
    property double knobSent: 0
    signal back()
    signal say(string message, bool bad)

    readonly property var modes: ({nfm: "NFM", am: "AM", usb: "USB", lsb: "LSB", cw: "CW", wfm: "WFM"})
    readonly property var steps: [[5000, "5 kHz"], [6250, "6.25 kHz"], [10000, "10 kHz"], [12500, "12.5 kHz"], [15000, "15 kHz"], [25000, "25 kHz"], [50000, "50 kHz"],
                                  [100000, "100 kHz"], [1000000, "1 MHz"]]
    readonly property var shifts: [[0, "simplex"], [600000, "+600 kHz"], [-600000, "−600 kHz"], [1000000, "+1 MHz"], [-1000000, "−1 MHz"], [1600000, "+1.6 MHz"],
                                   [-1600000, "−1.6 MHz"], [5000000, "+5 MHz"], [-5000000, "−5 MHz"]]
    readonly property var tones: [0, 67.0, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3, 131.8, 136.5, 141.3,
                                  146.2, 151.4, 156.7, 162.2, 167.9, 173.8, 179.9, 186.2, 192.8, 203.5, 206.5, 210.7, 218.1, 225.7, 233.6, 241.8, 250.3]
    readonly property var bands: [["10 m", 28400000, "usb"], ["6 m", 52525000, "nfm"], ["2 m", 146520000, "nfm"], ["1.25 m", 223500000, "nfm"], ["70 cm", 446000000, "nfm"],
                                  ["33 cm", 927500000, "nfm"], ["23 cm", 1294500000, "nfm"]]
    readonly property var modeList: [["nfm", "NFM — FM voice"], ["usb", "USB"], ["lsb", "LSB"], ["cw", "CW"], ["am", "AM"], ["wfm", "WFM — wide FM"]]
    // The soft keys, in the order a hand reaches for them. "turn" marks the two that a chooser would only get in
    // the way of: A takes them, then ◀▶ moves them, the way a radio's multi dial does.
    readonly property var fkeys: [["vfo", "VFO", false], ["mode", "MODE", false], ["band", "BAND", false], ["step", "STEP", false],
                                  ["shift", "SHIFT", false], ["tone", "TONE", false], ["sql", "SQL", true], ["vol", "VOL", true],
                                  ["mem", "MEM", false]]
    readonly property bool onKey: zone === 2
    readonly property bool onDial: zone === 0

    function freq(hz) { var m = (hz || 0) / 1e6; return m.toFixed(m >= 100 ? 3 : 4) }
    function shiftText(hz) { return !hz ? "simplex" : (hz > 0 ? "+" : "−") + (Math.abs(hz) / 1e6).toFixed(3).replace(/0+$/, "").replace(/\.$/, "") + " MHz" }
    readonly property double shown: knob !== null ? knob : (h ? h.freq || 0 : 0)
    function value(k) {
        if (!h) return ""
        if (k === "vfo") return (h.vfo || "A") + (h.vfos ? " ⇄" : "")
        if (k === "freq") return freq(shown) + " MHz"
        if (k === "band") return h.band || "—"
        if (k === "mode") return modes[h.mode] || String(h.mode || "").toUpperCase()
        if (k === "step") return h.step >= 1000 ? (h.step / 1000) + "k" : (h.step || 0) + ""
        if (k === "shift") return !h.shift ? "SIMP" : (h.shift > 0 ? "+" : "−") + (Math.abs(h.shift) / 1e6).toFixed(1).replace(/\.0$/, "")
        if (k === "tone") return h.tone ? h.tone.toFixed(1) : "OFF"
        if (k === "sql") return h.sql === undefined || h.sql === null ? "—" : h.sql === 0 ? "OPEN" : h.sql + " dB"
        if (k === "vol") return h.vol === undefined || h.vol === null ? "—" : h.vol + "%"
        return (h.mems || []).length ? (h.mems || []).length + " ch" : "—"
    }
    function set(k, v) { hub.act({a: "ham_set", k: k, v: v}) }
    function at(list, val, d, col) {
        var i = 0
        for (var j = 0; j < list.length; j++) if ((col === null ? list[j] : list[j][col]) === val) i = j
        return Math.max(0, Math.min(list.length - 1, i + d))
    }
    function bandAt() { var best = 2, bd = Infinity; for (var i = 0; i < bands.length; i++) { var dd = Math.abs(bands[i][1] - (h.freq || 0)); if (dd < bd) { bd = dd; best = i } } return best }
    function goBand(b) { hub.act({a: "ham_tune", mhz: b[1] / 1e6}); if (b[2] !== h.mode) set("mode", b[2]) }
    // The memories, as marks on the scope - so putting the list behind a key does not hide where they are.
    readonly property var marks: {
        var out = [], m = h ? (h.mems || []) : []
        for (var i = 0; i < m.length; i++) if (m[i] && m[i].freq) out.push({n: m[i].name || ("Ch " + (i + 1)), f: m[i].freq, m: m[i].mode || "nfm"})
        return out
    }

    // the tuning knob: the dial moves at once, the server is told the latest position about eight times a second
    Timer { id: knobSend; interval: 120; repeat: true; onTriggered: { if (ham.knob !== null && ham.knob !== ham.knobSent) { ham.knobSent = ham.knob; hub.act({a: "ham_tune", mhz: +(ham.knob / 1e6).toFixed(6)}) } else stop() } }
    Timer { id: knobRest; interval: 700; onTriggered: { ham.knob = null; ham.knobSent = 0 } }
    function tune(d) {
        if (!h) return
        knob = Math.max(5e5, Math.min(1766e6, (knob !== null ? knob : (h.freq || 0)) + d * (h.step || 12500)))
        knobRest.restart()
        if (!knobSend.running) { knobSent = knob; hub.act({a: "ham_tune", mhz: +(knob / 1e6).toFixed(6)}); knobSend.start() }
    }
    function tuneTo(hz) {
        if (!h || !isFinite(hz)) return
        knob = Math.max(5e5, Math.min(1766e6, hz)); knobRest.restart()
        knobSent = knob; hub.act({a: "ham_tune", mhz: +(knob / 1e6).toFixed(6)})
    }
    function adjust(k, d) {
        if (!h) return
        if (k === "freq") tune(d)
        else if (k === "vfo") set("vfo", "swap")
        else if (k === "mode") set("mode", modeList[at(modeList, h.mode, d, 0)][0])
        else if (k === "step") set("step", steps[at(steps, h.step, d, 0)][0])
        else if (k === "shift") set("shift", shifts[at(shifts, h.shift || 0, d, 0)][0])
        else if (k === "tone") set("tone", tones[at(tones, h.tone || 0, d, null)])
        else if (k === "band") goBand(bands[Math.max(0, Math.min(bands.length - 1, bandAt() + d))])
        else if (k === "sql" || k === "vol") hub.lcmd({cmd: "adj", k: k, d: d})
        else if (k === "mem") tune(d)
    }
    function typeFreq(first) {
        dialogs.prompt("Tune to", "MHz (146.52), or kHz with k (1250k). A tunes.", first || "", function (v) {
            var s = String(v).trim().toLowerCase().replace(",", "."), k = s.charAt(s.length - 1) === "k", n = parseFloat(k ? s.slice(0, -1) : s)
            var hz = !isFinite(n) ? null : k ? n * 1e3 : n < 2000 ? n * 1e6 : n < 2e6 ? n * 1e3 : n
            if (hz === null || hz < 5e5 || hz > 1766e6) { say("Not a frequency this tunes (0.5 to 1766 MHz): " + v, true); return }
            hub.act({a: "ham_tune", mhz: +(hz / 1e6).toFixed(6)})
        })
    }
    function memMenu() {
        var mems = h.mems || [], chirp = h.chirp || [], o = []
        var name = function (m, i) { return m.name || ("Ch " + (i + 1)) }
        if (mems.length) o.push({t: "Load a channel…", fn: function () { dialogs.menu("Load channel", "", mems.map(function (m, i) {
            return {t: name(m, i) + " · " + freq(m.freq) + " " + (modes[m.mode] || ""), fn: function () { hub.act({a: "ham_mem", op: "load", i: i}) }} })) }})
        o.push({t: "Save this frequency to memory", fn: function () {
            dialogs.prompt("Save to memory", "A name for this channel (optional).", "", function (v) { hub.act({a: "ham_mem", op: "save", name: (v || "").trim()}) }) }})
        if (mems.length) o.push({t: "Delete a channel…", fn: function () { dialogs.menu("Delete channel", "This cannot be undone.", mems.map(function (m, i) {
            return {t: name(m, i) + " · " + freq(m.freq), cls: "bad", fn: function () { hub.act({a: "ham_mem", op: "delete", i: i}) }} })) }})
        o.push({t: "Import a CHIRP .csv…" + (chirp.length ? "" : " (none in Files)"), fn: function () {
            if (!chirp.length) { say("Put a CHIRP .csv in your Files (Notes, Documents or Downloads) first", true); return }
            dialogs.menu("Import CHIRP", "A .csv from your Files. Its channels are added to memory.", chirp.map(function (n) {
                return {t: n, fn: function () { hub.act({a: "ham_mem", op: "chirp", name: n}) }} })) }})
        dialogs.menu("Memory", mems.length ? mems.length + " saved · each one is marked on the scope" : "No channels yet", o)
    }
    function press(k) {
        if (!h) return
        if (k === "freq") typeFreq("")
        else if (k === "vfo") set("vfo", "swap")
        else if (k === "band") dialogs.menu("Band", "Jump to a band at its calling frequency.", bands.map(function (b) {
            return {t: b[0] + " · " + freq(b[1]) + " MHz", cls: b[0].replace(/\s/g, "") === String(h.band || "").replace(/\s/g, "") ? "cur" : "", fn: function () { goBand(b) }} }))
        else if (k === "mode") dialogs.menu("Mode", "How it receives, and (FM, SSB, CW) how it transmits.", modeList.map(function (m) {
            return {t: m[1], cls: m[0] === h.mode ? "cur" : "", fn: function () { set("mode", m[0]) }} }))
        else if (k === "step") dialogs.menu("Tuning step", "", steps.map(function (s) { return {t: s[1], cls: s[0] === h.step ? "cur" : "", fn: function () { set("step", s[0]) }} }))
        else if (k === "shift") dialogs.menu("Repeater shift", "The transmit offset from the displayed frequency.", shifts.map(function (s) {
            return {t: s[1], cls: s[0] === (h.shift || 0) ? "cur" : "", fn: function () { set("shift", s[0]) }} }))
        else if (k === "tone") dialogs.menu("CTCSS tone", "The sub-audible tone that opens a repeater.", tones.map(function (t) {
            return {t: t ? t.toFixed(1) + " Hz" : "off", cls: t === (h.tone || 0) ? "cur" : "", fn: function () { set("tone", t) }} }))
        else if (k === "mem") memMenu()
    }

    // ---------------------------------------------------------------- the key
    Timer { id: beat; interval: 300; repeat: true; onTriggered: hub.act({a: "ham_ptt", beat: true}, function (r) { if (!r || !r.ok) ham.pttUp() }) }
    function pttDown() {
        if (tx || !h || !live) return
        if (!h.radio_tx) { say("No transmit radio yet — the LimeSDR Micro has not arrived. Receive works now.", true); return }
        if (!h.tx_mode) { say("Switch to FM (NFM), SSB (USB/LSB) or CW to transmit", true); return }
        tx = true
        hub.act({a: "ham_ptt", on: true}, function (r) {
            if (!ham.tx) { if (r && r.ok) hub.act({a: "ham_ptt", on: false}); return }      // let go before the server answered: key up now
            if (!r || !r.ok) { ham.tx = false; return }
            beat.start()
        })
    }
    function pttUp() {
        if (!tx) return
        tx = false
        beat.stop()
        hub.act({a: "ham_ptt", on: false})
    }
    onLiveChanged: if (!live) pttUp()
    onZoneChanged: adjusting = false
    Component.onDestruction: pttUp()

    readonly property var keys: onKey ? [["A", tx ? "let go to stop" : "hold to talk"], ["◀▶", "tune"], ["▲", "keys"], ["B", "back"], ["Y", "stop radio"]]
        : onDial ? [["◀▶", "tune"], ["▼", "keys"], ["A", "type MHz"], ["0-9", "type MHz"], ["B", "back"], ["Y", "stop radio"]]
        : adjusting ? [["◀▶", "set " + fkeys[fkey][1].toLowerCase()], ["A", "done"], ["B", "back"]]
        : [["◀▶", "key"], ["A", fkeys[fkey][2] ? "take it" : "change"], ["▲", "dial"], ["▼", "PTT"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text, repeat) {
        if (tx && name !== "a") pttUp()                                   // any other key while talking: key up first
        if (name === "left" || name === "right") {
            var d = name === "right" ? 1 : -1
            if (zone === 1 && !adjusting) fkey = Math.max(0, Math.min(fkeys.length - 1, fkey + d))
            else if (zone === 1) adjust(fkeys[fkey][0], d)
            else tune(d)
        }
        else if (name === "up") { if (adjusting) adjusting = false; else zone = Math.max(0, zone - 1) }
        else if (name === "down") { if (adjusting) adjusting = false; else zone = Math.min(2, zone + 1) }
        else if (name === "a") {
            if (repeat) return
            if (zone === 2) pttDown()
            else if (zone === 0) typeFreq("")
            else if (fkeys[fkey][2]) adjusting = !adjusting
            else press(fkeys[fkey][0])
        }
        else if (name === "b" || name === "back") back()
        else if (name === "y") hub.act({a: "quiet"})
        else if (name === "text" && /^[0-9]$/.test(text)) typeFreq(text)
    }
    function released(name) { if (name === "a") pttUp() }

    // ================================================================ the face
    Rectangle {
        anchors { fill: parent; margins: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}

        // ---------------------------------------------------------- the readout
        Rectangle {
            id: head
            x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); height: Theme.px(74)
            radius: Theme.px(4); color: Theme.panel3; border.width: Theme.hair
            border.color: ham.onDial ? Theme.amber : Theme.line
            MouseArea { anchors.fill: parent; onClicked: { ham.zone = 0; ham.typeFreq("") } }

            Rectangle {
                id: ab
                x: Theme.px(10); y: Theme.px(8); width: Theme.px(28); height: Theme.px(26); radius: Theme.px(4)
                color: "transparent"; border.width: Theme.px(2); border.color: Theme.amber
                Text { anchors.centerIn: parent; text: ham.h ? (ham.h.vfo || "A") : "A"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.lead; bold: true } }
            }
            Text {
                id: big
                x: Theme.px(46); y: Theme.px(-2)
                text: ham.h ? ham.freq(ham.shown) : "—"
                color: ham.tx || (ham.h && ham.h.ptt && ham.h.ptt.on) ? Theme.red : Theme.green
                font { family: Theme.mono; pixelSize: Theme.giant; bold: true }
            }
            Text { anchors { left: big.right; leftMargin: Theme.px(6); baseline: big.baseline } text: "MHz"; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.body; bold: true } }
            Column {
                anchors { right: parent.right; rightMargin: Theme.px(10); top: parent.top; topMargin: Theme.px(5) }
                spacing: 0
                Text { anchors.right: parent.right; text: ham.h ? (ham.modes[ham.h.mode] || String(ham.h.mode || "").toUpperCase()) : "—"; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.title; bold: true } }
                Text { anchors.right: parent.right; text: ham.h ? (ham.h.band || "") : ""; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small } }
                Text {
                    anchors.right: parent.right; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
                    text: ham.h && ham.h.shift ? ham.shiftText(ham.h.shift) + (ham.h.tone ? " · " + ham.h.tone.toFixed(1) + " Hz" : "") : ""
                }
            }

            // the S-meter, with the scale a radio puts under it
            Item {
                id: meter
                x: Theme.px(10); y: Theme.px(44); width: parent.width - Theme.px(20); height: Theme.px(26)
                readonly property real s: ham.h ? Math.max(0, Math.min(12, ham.h.s || 0)) : 0
                Text { id: sl; anchors.verticalCenter: bar.verticalCenter; text: "S"; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true } }
                Text {
                    id: sv
                    anchors { right: parent.right; verticalCenter: bar.verticalCenter }
                    text: (meter.s >= 9 ? "S9+" + Math.round((meter.s - 9) * 10) : "S" + Math.round(meter.s))
                          + (ham.h && ham.h.sdbm !== undefined && ham.h.sdbm !== null ? "  " + Math.round(ham.h.sdbm) + " dBm" : "")
                    color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny }
                }
                Rectangle {
                    id: bar
                    anchors { left: sl.right; leftMargin: Theme.px(6); right: sv.left; rightMargin: Theme.px(8) }
                    y: 0; height: Theme.px(11); radius: Theme.px(3); color: "#020a0c"; border.width: Theme.hair; border.color: Theme.line
                    Rectangle {
                        x: Theme.hair; y: Theme.hair; height: parent.height - 2 * Theme.hair; radius: Theme.px(2)
                        width: Math.round((parent.width - 2 * Theme.hair) * Math.min(9, meter.s) / 12)
                        gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.green2 } GradientStop { position: 1; color: Theme.green } }
                    }
                    // above S9 the bar goes amber, the way a radio's meter does
                    Rectangle {
                        visible: meter.s > 9
                        x: Math.round((parent.width - 2 * Theme.hair) * 9 / 12) + Theme.hair; y: Theme.hair
                        height: parent.height - 2 * Theme.hair
                        width: Math.round((parent.width - 2 * Theme.hair) * (Math.max(9, meter.s) - 9) / 12)
                        color: Theme.amber
                    }
                }
                // the scale: S1 to S9, then over-S9 in tens of dB
                Repeater {
                    model: [[1, "1"], [3, "3"], [5, "5"], [7, "7"], [9, "9"], [10, "+10"], [11, "+20"], [12, "+30"]]
                    Item {
                        readonly property real px_: bar.x + Theme.hair + (bar.width - 2 * Theme.hair) * modelData[0] / 12
                        x: px_; y: bar.height + Theme.px(1); width: 1; height: Theme.px(12)
                        Rectangle { width: Theme.hair; height: Theme.px(3); color: modelData[0] >= 9 ? Theme.amber : Theme.line }
                        Text {
                            y: Theme.px(3); anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData[1]; color: modelData[0] >= 9 ? "#a98448" : Theme.muted            // 5.8:1 on the panel; #8a6a3a was 4.0 and the audit caught it
                            font { family: Theme.mono; pixelSize: Theme.tiny }
                        }
                    }
                }
            }
        }

        // ---------------------------------------------------------- the band scope
        Rectangle {
            id: scopeBox
            x: head.x; width: head.width
            y: head.y + head.height + Theme.px(6)
            height: softRow.y - y - Theme.px(6)
            radius: Theme.px(4); color: "#020604"; border.width: Theme.hair; border.color: Theme.line
            Waterfall {
                id: scope
                anchors { fill: parent; margins: Theme.hair }
                server: hub
                unit: Theme.u
                ramp: prefs.palette
                receiver: ham.st.data || ({})
                channels: ham.marks
                onTuneTo: function (hz) { ham.tuneTo(hz) }
                onStepBy: function (n) { ham.tune(n) }
            }
        }

        // ---------------------------------------------------------- the soft keys
        Row {
            id: softRow
            x: head.x; width: head.width
            y: foot.y - Theme.px(56); height: Theme.px(50); spacing: Theme.px(4)
            Repeater {
                model: ham.fkeys
                Rectangle {
                    readonly property bool cur: ham.zone === 1 && ham.fkey === index
                    readonly property bool taken: cur && ham.adjusting
                    width: Math.floor((softRow.width - Theme.px(4) * (ham.fkeys.length - 1)) / ham.fkeys.length)
                    height: softRow.height; radius: Theme.px(4)
                    color: taken ? "#1a2a14" : cur ? Theme.selBg : Theme.panel3
                    border.width: cur ? Theme.px(2) : Theme.hair
                    border.color: taken ? Theme.green : cur ? Theme.amber : Theme.line
                    Text {
                        y: Theme.px(7); width: parent.width; horizontalAlignment: Text.AlignHCenter
                        text: modelData[1]; color: cur ? Theme.amber : Theme.labelInk
                        font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.0 * Theme.u }
                    }
                    Text {
                        y: Theme.px(24); width: parent.width - Theme.px(6); x: Theme.px(3)
                        horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; textFormat: Text.PlainText
                        text: ham.value(modelData[0]); color: Theme.text
                        font { family: Theme.mono; pixelSize: Theme.body }
                    }
                    // while a continuous key is taken, say so the way the dial does
                    Text {
                        visible: taken
                        anchors { right: parent.right; rightMargin: Theme.px(3); top: parent.top; topMargin: Theme.px(5) }
                        text: "◀▶"; color: Theme.green; font { family: Theme.mono; pixelSize: Theme.tiny }
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            ham.zone = 1
                            if (ham.fkey !== index) { ham.fkey = index; ham.adjusting = false; return }
                            if (modelData[2]) ham.adjusting = !ham.adjusting
                            else ham.press(modelData[0])
                        }
                    }
                }
            }
        }

        // ---------------------------------------------------------- the transmit key
        Item {
            id: foot
            x: head.x; y: parent.height - Theme.px(52); width: head.width; height: Theme.px(42)
            readonly property bool onAir: ham.tx || (ham.h !== null && !!ham.h.ptt && !!ham.h.ptt.on)
            readonly property bool noTx: ham.h === null || !ham.h.radio_tx
            Rectangle {
                id: ptt
                width: Theme.px(206); height: parent.height; radius: Theme.px(6)
                color: foot.onAir ? "#7a1420" : foot.noTx ? Theme.panel3 : "#0c2424"
                border.width: ham.onKey ? Theme.px(2) : Theme.hair
                border.color: ham.onKey ? Theme.amber : foot.onAir ? Theme.red : foot.noTx ? Theme.line : Theme.green2
                Text {
                    x: Theme.px(12); anchors.verticalCenter: parent.verticalCenter
                    text: foot.onAir ? "ON AIR" : "PTT"
                    color: foot.onAir ? "#ffffff" : foot.noTx ? Theme.muted : Theme.green
                    font { family: Theme.mono; pixelSize: Theme.big; bold: true; letterSpacing: 1.5 * Theme.u }
                }
                Text {
                    anchors { right: parent.right; rightMargin: Theme.px(10); verticalCenter: parent.verticalCenter }
                    color: foot.onAir ? "#ffd0d0" : Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
                    text: !ham.h ? "" : foot.onAir ? (ham.modes[(ham.h.ptt || {}).mode] || (ham.h.ptt || {}).mode || "") + " · let go"
                        : foot.noTx ? "no transmit radio yet" : "hold A (" + (ham.modes[ham.h.tx_mode || ham.h.mode] || String(ham.h.tx_mode || "").toUpperCase()) + ")"
                }
                MouseArea {
                    anchors.fill: parent
                    onPressed: { ham.zone = 2; ham.pttDown() }
                    onReleased: ham.pttUp()
                    onCanceled: ham.pttUp()
                    onExited: ham.pttUp()
                    hoverEnabled: false
                }
            }
            Text {
                anchors { left: ptt.right; leftMargin: Theme.px(12); right: parent.right; verticalCenter: parent.verticalCenter }
                wrapMode: Text.WordWrap; color: foot.onAir ? Theme.red : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: !ham.h ? "Spectral's radio server is not running."
                    : foot.onAir ? "transmitting" + (ham.h.ptt && ham.h.ptt.left_s !== undefined && ham.h.ptt.left_s !== null ? " · " + Math.max(0, Math.round(ham.h.ptt.left_s)) + " s left" : "")
                    : foot.noTx ? "Receive works now on the RTL-SDR. Transmit needs the LimeSDR Micro — the key will go live when it’s fitted."
                    : "ready on " + ham.h.radio_tx + " · " + (ham.h.max_ptt || 180) + " s time-out"
            }
        }
    }
}
