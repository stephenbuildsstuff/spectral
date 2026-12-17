// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import QtQuick.Window

// Spectral's native window (proof of concept): the header with the kit's status, Home, Listen, the key hints.
Window {
    id: win
    width: Theme.px(854); height: Theme.px(480)
    visible: true
    visibility: startWindowed ? Window.Windowed : Window.FullScreen
    color: Theme.bg
    // The Select key and digi-radio find the radio window by a title that starts with "Spectral", and from
    // 0.25.0 that window is this one. SPECTRAL_NATIVE_TITLE sets it aside (the trial copy in /opt uses it) so
    // two of them can run at once without the key picking the wrong one.
    title: startTitle

    property string view: startScreen
    readonly property var st: hub.state         // read once per change: every screen looks at this copy
    readonly property var kit: st.kit || ({})
    readonly property string mode: st.mode && st.mode.mode ? st.mode.mode : "idle"
    readonly property bool listening: listen.listening
    readonly property bool awake: awakeMode === "always" || (awakeMode === "active" && active)

    // A WEATHER OR EMERGENCY ALERT REACHES YOU WHEREVER YOU ARE, which is the whole point of leaving the watch
    // running: the Listen screen shows the detail, but nobody is sitting on the Listen screen when a warning
    // arrives. The raw header is the key, because SAME sends it three times and the hub has already voted them
    // into one - so the same alert never announces twice, and a genuinely new one always does.
    //
    // The first state after a start SEEDS and announces nothing. The hub keeps the last twenty alerts across
    // restarts, so without this the app would shout about a warning from last week the moment it opened.
    property var wxSeen: ({})
    property bool wxSeeded: false
    readonly property var wxActive: (st.wx && st.wx.active) ? st.wx.active : []
    onWxActiveChanged: {
        var seen = wxSeen, fresh = []
        for (var i = 0; i < wxActive.length; i++) {
            var a = wxActive[i], key = a.raw || (String(a.event) + String(a.issued))
            if (!seen[key]) { seen[key] = true; fresh.push(a) }
        }
        wxSeen = seen
        if (!wxSeeded) { wxSeeded = true; return }          // the backlog on the first poll is not news
        if (!fresh.length) return
        // ONE announcement, for the WORST of them, and the rest counted. A squall line can set three off in the
        // same breath, and announcing each in turn means the last thing left on screen is the least important
        // one - a flash flood watch sitting on top of the tornado warning that arrived with it. The server
        // hands the list over already sorted worst-first, so fresh[0] is the one to say.
        var f = fresh[0]
        var where = (f.states && f.states.length) ? " — " + f.states.join(", ") : ""
        var more = fresh.length > 1 ? "  +" + (fresh.length - 1) + " more" : ""
        toast.show((f.kind === "warning" ? "⚠ " : "") + (f.event_name || f.event) + where
                   + (f.org_name ? " (" + f.org_name + ")" : "") + more, f.kind === "warning")
    }

    Binding { target: hub; property: "awake"; value: win.awake }
    Binding { target: hub; property: "stateQuery"; value: win.view === "police" ? "ps=1" : win.view === "sat" ? "sat=1" : win.view === "radar" ? "radar=1" : win.view === "files" ? "files=" + filesView.folder : win.view === "net" ? "net=" + netView.sel : win.view === "wardrive" ? "wd=1" : "" }      // what only one screen needs is asked for only there
    // The desktop's icons (Mesh, Police, and the rest) write a screen name for the window to open on; the
    // server hands it over in the state, and whichever window is up acts on it.
    readonly property string goto_: st.goto || ""
    onGoto_Changed: if (goto_ !== "" && goto_ !== view && screenOf(goto_)) view = goto_
    function screenOf(name) {
        return ["home", "listen", "scan", "ham", "police", "adsb", "ais", "aprs", "sat", "sensors", "radar",
                "remotes", "files", "mesh", "wifi", "net", "wardrive", "index", "kit"].indexOf(name) >= 0
    }
    Binding { target: hub; property: "spectrumWanted"; value: win.awake && win.view === "listen" && listen.listening }

    function fmtF(mhz) { return home.fmtF(mhz) }
    function gpsText(g) { return !g ? "off" : g.mode >= 2 ? (g.mode === 3 ? "3D" : "2D") + (g.sats !== undefined && g.sats !== null ? " " + g.sats : "") : "no fix" }
    readonly property string now: {
        if (!hub.online) return "the radio server is not running: start Spectral first"
        var d = st.data
        if (mode === "listen" && d) return "▶ LISTEN " + fmtF(d.freq) + " " + (d.chl || (d.rds && d.rds.ps ? d.rds.ps.trim() : "") || d.blabel || "")
            + (d.level !== undefined && d.level !== null ? "  " + Math.round(d.level) + " dB" : "") + (d.scan ? (d.holding ? "  HOLD" : "  SCAN") : "")
        if (mode === "idle") return "■ radio idle"
        if (mode === "p25") return "▶ P25 " + (d && d.cur && d.cur.tgid ? (d.cur.tag || "TG " + d.cur.tgid) + (d.cur.enc ? " (encrypted, skipped)" : "") : ((st.mode && st.mode.detail) || ""))
        if (mode === "dv") return "▶ DMR " + ((st.mode && st.mode.detail) || "")
        if (mode === "adsb") return "▶ AIRCRAFT " + (d ? (d.aircraft || []).length : "")
        if (mode === "ais") return "▶ SHIPS " + (d ? (d.ships || []).filter(function (x) { return x.kind !== "aid" && x.kind !== "base" }).length : "")
        if (mode === "aprs") return "▶ APRS 144.39 MHz"
        if (mode === "sensors") return "▶ SENSORS " + ((st.mode && st.mode.detail) || "")
        if (mode === "sat") return "▶ SATELLITE " + ((st.mode && st.mode.detail) || "")
        if (mode === "remotes") return "▶ REMOTES " + ((st.mode && st.mode.detail) || "")
        if (mode === "survey") return "▶ SCAN ALL " + (d && d.signals ? "pass " + ((d.pass || 0) + 1) + " · " + (d.current || "") : "")
        return "▶ " + mode.toUpperCase() + " " + ((st.mode && st.mode.detail) || "")
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient { GradientStop { position: 0; color: Theme.bgTop } GradientStop { position: 1; color: Theme.bgBottom } }
    }
    Repeater {                                   // a still field of faint stars (no grid floor): Orbiter's own
        model: Theme.stars ? 70 : 0
        Rectangle {
            readonly property real a: (index * 7919 + 104729) % 9973 / 9973
            readonly property real b: (index * 4409 + 15485863) % 7919 / 7919
            x: Math.round(a * win.width); y: Math.round(b * win.height)
            width: index % 5 === 0 ? Theme.px(1.5) : Theme.hair; height: width
            color: "#b0badc"; opacity: 0.14 + (index % 4) * 0.07
        }
    }

    // ---- header
    Rectangle {
        id: header
        width: parent.width; height: Theme.px(34)
        gradient: Gradient { GradientStop { position: 0; color: Theme.headTop } GradientStop { position: 1; color: Theme.headBottom } }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.px(1); color: Theme.line }
        Text {
            id: brand
            x: Theme.px(8); anchors.verticalCenter: parent.verticalCenter
            text: "SPECTRAL"; color: Theme.amber
            font { family: Theme.mono; pixelSize: Theme.body; bold: true; letterSpacing: 1.6 * Theme.u }
        }
        Text {
            anchors { left: brand.right; leftMargin: Theme.px(8); right: chips.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
            text: win.now; color: Theme.amber; elide: Text.ElideRight
            font { family: Theme.mono; pixelSize: Theme.body }
        }
        Row {
            id: chips
            anchors { right: parent.right; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
            spacing: Theme.px(6)
            readonly property var rails: win.kit.rails || ({})
            readonly property var wifi: win.kit.wifi || ({})
            readonly property var bat: win.kit.bat || ({})
            readonly property int unread: win.st.meshb ? (((win.st.meshb.mc || {}).unread || 0) + ((win.st.meshb.mt || {}).unread || 0)) : 0
            Chip { label: "SDR " + (chips.rails.SDR ? "on" : "off"); kind: chips.rails.SDR ? "on" : "" }
            Chip {
                label: "MESH " + (win.kit.mesh === "meshcore" ? "MC" : win.kit.mesh === "meshtastic" ? "MT" : "off") + (chips.unread ? " ✉" + chips.unread : "")
                kind: chips.unread ? "warn" : win.kit.mesh && win.kit.mesh !== "off" ? "on" : ""
            }
            Chip { label: "GPS " + win.gpsText(win.kit.gps); kind: win.kit.gps && win.kit.gps.mode >= 2 ? "on" : win.kit.gps ? "warn" : "" }
            Chip { label: chips.wifi.monitor ? "WIFI MON" : "WIFI " + (chips.wifi.conn ? String(chips.wifi.conn).slice(0, 10) : "—"); kind: chips.wifi.monitor ? "warn" : chips.wifi.conn ? "on" : "" }
            Chip {
                label: (chips.bat.ac ? "⚡" : "▮") + " " + (chips.bat.pct !== undefined && chips.bat.pct !== null ? chips.bat.pct + "%" : "?")
                kind: chips.bat.pct !== undefined && chips.bat.pct !== null && chips.bat.pct < 20 && !chips.bat.ac ? "bad" : chips.bat.ac ? "on" : ""
            }
            Chip { id: clock; bare: true; kind: "on"; label: "--:--" }
            // The way to Settings, where the page kept it, because that is where you look for it.
            // The window had every screen the page had, Settings among them, and nothing pointing at it.
            // This chip used to
            // say NATIVE <version> - a marker from when this window was a trial beside the page, by which
            // time it had every screen the page had, Settings among them, with nothing pointing at it. The
            // version moved to Settings itself, which is where a version belongs.
            Chip {
                id: setChip
                label: "⚙ SETTINGS"
                kind: win.view === "kit" ? "on" : win.view === "home" && home.onGear ? "warn" : ""
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: win.view = win.view === "kit" ? "home" : "kit"
                }
            }
        }
        Timer {
            interval: 5000; running: win.awake; repeat: true; triggeredOnStart: true
            onTriggered: { var t = new Date(); clock.label = home.two(t.getHours()) + ":" + home.two(t.getMinutes()) }
        }
    }

    // ---- the screens
    Item {
        id: body
        anchors { top: header.bottom; bottom: footer.top; left: parent.left; right: parent.right }
        Home {
            id: home
            anchors.fill: parent
            visible: win.view === "home"
            st: win.st; mode: win.mode
            radarLine: radarView.homeLine
            onOpen: function (key, title) {
                if (key === "listen" || key === "scan" || key === "ham" || key === "police" || key === "adsb" || key === "ais" || key === "aprs" || key === "sat" || key === "sensors" || key === "radar" || key === "remotes" || key === "files" || key === "mesh" || key === "wifi" || key === "net" || key === "index") win.view = key
                else toast.show(title + " is not in this proof of concept yet: it is still in Spectral's own window.", false)
            }
            onHide: Qt.quit()
            onSettings: win.view = "kit"
        }
        Ham {
            id: ham
            anchors.fill: parent
            visible: win.view === "ham"
            st: win.st
            dialogs: dialogs
            live: win.view === "ham" && !dialogs.open && (awakeMode === "always" || win.active) && win.visible
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Police {
            id: police
            anchors.fill: parent
            visible: win.view === "police"
            st: win.st; mode: win.mode
            dialogs: dialogs
            onBack: win.view = "home"
            onListenTo: win.view = "listen"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Tracks {
            id: aircraft
            kind: "adsb"
            anchors.fill: parent
            visible: win.view === "adsb"
            st: win.st; mode: win.mode
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Tracks {
            id: shipsView
            kind: "ais"
            anchors.fill: parent
            visible: win.view === "ais"
            st: win.st; mode: win.mode
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Tracks {
            id: aprsView
            kind: "aprs"
            anchors.fill: parent
            visible: win.view === "aprs"
            st: win.st; mode: win.mode
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Sat {
            id: satView
            anchors.fill: parent
            visible: win.view === "sat"
            st: win.st
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Sensors {
            id: sensorsView
            anchors.fill: parent
            visible: win.view === "sensors"
            st: win.st; mode: win.mode
            onBack: win.view = "home"
        }
        Radar {
            id: radarView
            anchors.fill: parent
            visible: win.view === "radar"
            live: win.view === "radar" && win.awake
            st: win.st
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Remotes {
            id: remotesView
            anchors.fill: parent
            visible: win.view === "remotes"
            st: win.st; mode: win.mode
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Files {
            id: filesView
            anchors.fill: parent
            visible: win.view === "files"
            st: win.st
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Wardrive {
            id: wardriveView
            anchors.fill: parent
            visible: win.view === "wardrive"
            st: win.st
            dialogs: dialogs
            onBack: win.view = "wifi"
            onSay: function (message, bad) { toast.show(message, bad) }
            onOpenLogs: { filesView.folder = "wardrive"; filesView.sel = 0; win.view = "files" }
        }
        Mesh {
            id: meshView
            anchors.fill: parent
            visible: win.view === "mesh"
            live: win.view === "mesh" && win.awake
            st: win.st
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Wifi {
            id: wifiView
            anchors.fill: parent
            visible: win.view === "wifi"
            live: win.view === "wifi" && win.awake
            st: win.st
            dialogs: dialogs
            onBack: win.view = "home"
            onOpenView: function (name) { win.view = name }
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Net {
            id: netView
            anchors.fill: parent
            visible: win.view === "net"
            live: win.view === "net" && win.awake
            st: win.st
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Index {
            id: indexView
            anchors.fill: parent
            visible: win.view === "index"
            home: home
            dialogs: dialogs
            onBack: win.view = "home"
            onOpenView: function (name) { win.view = name }
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Settings {
            id: setView
            anchors.fill: parent
            visible: win.view === "kit"
            live: win.view === "kit" && win.awake
            st: win.st
            home: home
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
            onFullScreen: win.visibility = win.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen
        }
        Scan {
            id: scan
            anchors.fill: parent
            visible: win.view === "scan"
            st: win.st; mode: win.mode
            dialogs: dialogs
            onBack: win.view = "home"
            onListenTo: win.view = "listen"
            onSay: function (message, bad) { toast.show(message, bad) }
        }
        Listen {
            id: listen
            anchors.fill: parent
            visible: win.view === "listen"
            st: win.st; mode: win.mode
            dialogs: dialogs
            onBack: win.view = "home"
            onSay: function (message, bad) { toast.show(message, bad) }
            onOpenSecplus: function (press) { win.view = "remotes"; remotesView.secMenu(press) }   // the one thing a read press can be acted on
        }
    }

    readonly property var screen: view === "listen" ? listen : view === "scan" ? scan : view === "ham" ? ham : view === "police" ? police : view === "adsb" ? aircraft : view === "ais" ? shipsView : view === "aprs" ? aprsView : view === "sat" ? satView : view === "sensors" ? sensorsView : view === "radar" ? radarView : view === "remotes" ? remotesView : view === "files" ? filesView : view === "mesh" ? meshView : view === "wifi" ? wifiView : view === "net" ? netView : view === "index" ? indexView : view === "wardrive" ? wardriveView : view === "kit" ? setView : home

    // ---- footer: the keys
    Rectangle {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width; height: Theme.px(22)
        color: Theme.foot
        Rectangle { width: parent.width; height: Theme.px(1); color: Theme.line }
        KeyHints { x: Theme.px(8); anchors.verticalCenter: parent.verticalCenter; keys: dialogs.open ? dialogs.keys : win.screen.keys }
    }

    // ---- the server's word on what just happened
    Rectangle {
        id: toast
        visible: false
        anchors { horizontalCenter: parent.horizontalCenter; bottom: footer.top; bottomMargin: Theme.px(10) }
        width: Math.min(parent.width - Theme.px(40), toastText.implicitWidth + Theme.px(28)); height: toastText.height + Theme.px(14)
        radius: Theme.px(5); color: Theme.tileTop; border.width: Theme.hair; border.color: Theme.green2
        function show(message, bad) { toastText.text = message; border.color = bad ? Theme.red : Theme.green2; visible = true; toastTimer.restart() }
        Text {
            id: toastText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, win.width - Theme.px(68))
            wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
            color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
        }
        Timer { id: toastTimer; interval: 3500; onTriggered: toast.visible = false }
    }

    Dialogs { id: dialogs }

    Connections {
        target: pad
        function onKey(name, text, repeat) {
            if (dialogs.open) { if (!(repeat && name === "a" && text !== " ")) dialogs.key(name, text) }      // a held A does not press twice
            else if (win.view === "ham") ham.key(name, text, repeat)
            else if (!repeat || name !== "a") win.screen.key(name, text)
        }
    }
    Connections {
        target: pad
        function onReleased(name) { if (win.view === "ham") ham.released(name) }
    }
    Connections {
        target: hub
        function onNote(message, bad) { toast.show(message, bad) }
    }
}
