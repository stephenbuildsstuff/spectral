// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Files: the kit's own recordings, captures, survey logs, tracker flags, satellite pictures and notes, without
// leaving Spectral. Left: the folders and New note. Right: the folder's files and the selected one (a text file's
// contents are read from the server). A on a file offers what can be done with it; Delete asks first.
// Everything stays on the kit: this screen reads the server on 127.0.0.1 and nothing else.
Item {
    id: files
    property var st: ({})
    property var dialogs: null
    readonly property var folders: [["recordings", "Recordings"], ["captures", "Captures"], ["wardrive", "Survey logs"], ["trackers", "Tracker flags"], ["satellites", "Satellites"], ["notes", "Notes"], ["flipper", "Flipper"]]
    property string folder: "captures"           // asked for with the state: files=<folder>
    readonly property var d: st.files || ({})
    readonly property var items: d.key === folder && d.items ? d.items : []
    property string zone: "rows"                 // "rows", "list" or "detail"
    property int row: 1
    property int sel: 0
    readonly property var e: items.length ? items[Math.min(sel, items.length - 1)] : null
    property string text: ""                     // the selected text file's contents
    property string textOf: ""                   // folder/name they belong to
    property var look: null                      // the report on a .fap or .sub, when the selection has one
    property string lookOf: ""                   // folder/name it belongs to
    signal back()
    signal say(string message, bool bad)

    function size(b) { return !b ? "" : b >= 1048576 ? (b / 1048576).toFixed(1) + " MB" : b >= 1024 ? Math.round(b / 1024) + " kB" : b + " B" }
    function two(n) { return (n < 10 ? "0" : "") + n }
    function when(t) {
        if (!t) return ""
        var x = new Date(t * 1000)
        return Date.now() / 1000 - t < 86400 ? two(x.getHours()) + ":" + two(x.getMinutes()) : x.getFullYear() + "-" + two(x.getMonth() + 1) + "-" + two(x.getDate())
    }
    function info(k) { var l = d.folders || []; for (var i = 0; i < l.length; i++) if (l[i].key === k) return l[i]; return {} }
    function join(a) { return a.filter(function (v) { return v }).join(" · ") }
    onItemsChanged: { if (sel >= items.length) sel = 0; if (!items.length && zone !== "rows") zone = "rows" }
    readonly property string want: e && e.text ? folder + "/" + e.name : ""
    onWantChanged: {
        text = ""; textOf = want
        if (want === "") return
        var w = want
        hub.get("/api/file?folder=" + encodeURIComponent(folder) + "&name=" + encodeURIComponent(e.name), function (j) {
            if (files.want !== w) return
            files.text = j && j.ok ? String(j.text) : String((j && j.err) || "it could not be read")
        })
    }
    // A .fap or a .sub is REPORTED ON, never run: the server reads it and says what this kit could do with it.
    readonly property string wantLook: e && e.look ? folder + "/" + e.name : ""
    onWantLookChanged: {
        look = null; lookOf = wantLook
        if (wantLook === "") return
        var w = wantLook, n = e.name
        hub.get("/api/inspect?folder=" + encodeURIComponent(folder) + "&name=" + encodeURIComponent(n), function (j) {
            if (files.wantLook !== w) return
            files.look = j && j.ok && j.look ? j.look
                : {verdict: "UNREADABLE", verdict_label: "It could not be read", tone: "bad",
                   verdict_why: String((j && j.err) || "it could not be read"),
                   facts: [], needs: [], notes: [], buy: []}
        })
    }
    function toneInk(t) { return t === "good" ? Theme.green : t === "bad" ? Theme.red : t === "warn" ? Theme.amber : Theme.text }
    function haveInk(h) { return h === "yes" ? Theme.green : h === "no" ? Theme.red : h === "partly" ? Theme.amber : Theme.muted }
    function haveWord(h) { return h === "n/a" ? "—" : String(h) }

    function actions() {
        var x = e, k = folder
        if (!x) { say("nothing selected", true); return }
        var o = []
        if (x.text) o.push({t: "Read it", fn: function () { files.zone = "detail" }})
        o.push({t: "Delete it", cls: "bad", fn: function () {
            dialogs.confirm("Delete " + x.name + "?", "It is overwritten and removed. On the kit’s SD card that is hygiene between engagements, not a forensic wipe — the card can keep old blocks the filesystem cannot reach.",
                            function () { hub.act({a: "files_shred", folder: k, name: x.name}) }) }})
        dialogs.menu(x.name, join([size(x.bytes), when(x.mtime)]), o)
    }
    function newNote() {
        dialogs.prompt("New note", "It is saved in Notes, on this kit only. Give it a name; the text comes next.", "", function (name) {
            dialogs.prompt("Note: " + (name || "untitled"), "What should it say?", "", function (text) { hub.act({a: "files_note", name: name, text: text}) }) })
    }
    readonly property var keys: zone === "rows" ? [["▲▼", "move"], ["A", row < folders.length ? "open" : "write"], ["▶", "files"], ["B", "back"]]
        : zone === "list" ? [["▲▼", "file"], ["A", "what to do"], ["◀", "folders"], ["▶", "read"], ["B", "back"]]
        : [["▲▼", "scroll"], ["◀", "files"], ["B", "back"]]
    function key(name, t) {
        if (name === "b" || name === "back") { back(); return }
        if (name === "y") { hub.act({a: "quiet"}); return }
        if (zone === "rows") {
            if (name === "up") row = Math.max(0, row - 1)
            else if (name === "down") row = Math.min(folders.length, row + 1)
            else if (name === "a") { if (row < folders.length) { folder = folders[row][0]; sel = 0; hub.refresh() } else newNote() }
            else if (name === "right" && items.length) zone = "list"
        } else if (zone === "list") {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(items.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(items.length - 1, sel + 8)
            else if (name === "left") zone = "rows"
            else if (name === "right") zone = "detail"
            else if (name === "a") actions()
            if (name !== "a" && name !== "right") det.contentY = 0
        } else {
            if (name === "up" || name === "down") det.scrollBy(name === "down" ? 60 : -60)
            else if (name === "pgup" || name === "pgdn") det.scrollBy(name === "pgdn" ? 220 : -220)
            else if (name === "left") zone = "list"
            else if (name === "a") actions()
        }
    }

    // ---- the folders
    Column {
        id: rows
        x: Theme.px(8); y: Theme.px(8); width: Theme.px(300); spacing: Theme.px(5)
        Repeater {
            model: files.folders
            SetRow {
                readonly property var f: files.info(modelData[0])
                width: rows.width; plain: true
                label: modelData[1]; value: !files.st.files ? "" : !f.there ? "none yet" : f.files + (f.bytes ? " · " + files.size(f.bytes) : "")
                current: files.zone === "rows" && files.row === index
                on: files.folder === modelData[0]
                onPicked: { files.zone = "rows"; files.row = index; files.folder = modelData[0]; files.sel = 0; hub.refresh() }
            }
        }
        SetRow {
            width: rows.width; plain: true; label: "New note"; value: "A"
            current: files.zone === "rows" && files.row === files.folders.length
            onPicked: { files.zone = "rows"; files.row = files.folders.length; files.newNote() }
        }
        Text {
            width: parent.width; wrapMode: Text.WordWrap; topPadding: Theme.px(2)
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
            // The note follows the folder: one column, no overflow, and it says the thing that matters here.
            text: files.folder === "flipper"
                ? "Flipper Zero files, read on this kit. A .fap is an app built for the Flipper's own chip: it is reported on, never run — the screen says what hardware it asks for and whether this kit has it. A .sub capture is read the same way, and says plainly whether this kit can hear it, decode it, or answer it. Copy them here from the Flipper’s SD card."
                : "Your own recordings, captures, survey logs, tracker flags and notes, on this kit only. The survey logs are the one thing here that holds network names and places together — clear them down when the job is over. Deleting overwrites first: hygiene between engagements, not a forensic wipe."
        }
    }

    Rectangle {
        id: top_
        anchors { left: rows.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8) }
        y: Theme.px(8); height: Theme.px(46)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Text { x: Theme.px(10); y: Theme.px(6); text: "Files · what this kit has captured"; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead } }
        Text {
            x: Theme.px(10); y: Theme.px(25); width: parent.width - Theme.px(20); elide: Text.ElideMiddle; textFormat: Text.PlainText
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: !hub.online ? "" : files.d.err ? String(files.d.err) : files.info(files.folder).what ? String(files.info(files.folder).what) + " · on this kit only" : "on this kit only"
        }
    }

    Rectangle {
        id: listBox
        anchors { left: top_.left; top: top_.bottom; topMargin: Theme.px(6); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        // A text preview sits happily beside a wide list. A report does not: it has a verdict, a column of
        // facts and a reason under every line, so when the selection has one the list gives up some width.
        width: Math.round((top_.width - Theme.px(6)) * (files.e && files.e.look ? 0.34 : 0.52))
        radius: Theme.px(5); color: Theme.panel; border.width: files.zone === "list" ? Theme.px(2) : Theme.hair; border.color: files.zone === "list" ? Theme.amber : Theme.line
        Text {
            x: Theme.px(8); y: Theme.px(6)
            text: { var n = files.folder; for (var i = 0; i < files.folders.length; i++) if (files.folders[i][0] === n) n = files.folders[i][1]; return n.toUpperCase() + (files.items.length ? " (" + files.items.length + ")" : "") }
            color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 1.4 * Theme.u }
        }
        Text {
            visible: !files.items.length && !!files.st.files
            x: Theme.px(8); y: Theme.px(28); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: files.d.key !== files.folder ? "…" : files.info(files.folder).there === false ? "This folder does not exist yet." : "Nothing here yet."
        }
        ListView {
            id: list
            x: Theme.px(4); y: Theme.px(24); width: parent.width - Theme.px(8); height: parent.height - y - Theme.px(6)
            clip: true; interactive: false; model: files.items
            currentIndex: files.sel
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Item {
                readonly property bool current: files.sel === index
                width: list.width; height: Theme.px(24)
                Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                Text {
                    id: bg
                    // When a report is on show the list narrows, and the name is the identity: let the size
                    // and the time go rather than elide "nfc_magic.fap" down to "nfc…fap".
                    visible: list.width > Theme.px(200)
                    width: visible ? implicitWidth : 0      // or it would still reserve the name's room
                    anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter }
                    text: files.join([files.size(modelData.bytes), files.when(modelData.mtime)]); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny }
                }
                Text {
                    anchors { left: parent.left; leftMargin: Theme.px(8); right: bg.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    text: (modelData.dir ? "▸ " : "") + modelData.name; textFormat: Text.PlainText; elide: Text.ElideMiddle
                    color: modelData.dir ? Theme.green : Theme.text; font { family: Theme.mono; pixelSize: Theme.body }
                }
                MouseArea { anchors.fill: parent; onClicked: { files.zone = "list"; files.sel = index } }
            }
        }
    }

    Rectangle {
        anchors { left: listBox.right; leftMargin: Theme.px(6); right: top_.right; top: listBox.top; bottom: listBox.bottom }
        radius: Theme.px(5); color: Theme.panel; border.width: files.zone === "detail" ? Theme.px(2) : Theme.hair; border.color: files.zone === "detail" ? Theme.amber : Theme.line
        Flickable {
            id: det
            anchors { fill: parent; margins: Theme.px(8) }
            clip: true; interactive: false; contentHeight: dcol.height
            function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
            Column {
                id: dcol
                visible: files.e !== null
                width: det.width; spacing: Theme.px(3)
                readonly property var e: files.e || ({})
                Text { width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; text: String(dcol.e.name || ""); color: Theme.text; font { family: Theme.mono; pixelSize: Theme.lead; bold: true } }
                Text {
                    width: parent.width; wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                    text: files.join([dcol.e.dir ? "folder" : files.size(dcol.e.bytes), dcol.e.mtime ? new Date(dcol.e.mtime * 1000).toLocaleString(Qt.locale(), "yyyy-MM-dd hh:mm:ss") : ""])
                }
                // ---- a Flipper app or capture: what it is, and what this kit could do with it
                readonly property var lk: files.lookOf === files.wantLook && files.look ? files.look : null
                Text {
                    visible: !!dcol.e.look && !dcol.lk
                    width: parent.width; topPadding: Theme.px(5); text: "reading it…"
                    color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                }
                Rectangle {
                    visible: !!dcol.lk
                    width: parent.width; height: vcol.height + Theme.px(12)
                    radius: Theme.px(4); color: Theme.panel2
                    border.width: Theme.hair; border.color: files.toneInk(dcol.lk ? dcol.lk.tone : "")
                    Column {
                        id: vcol
                        x: Theme.px(8); y: Theme.px(6); width: parent.width - Theme.px(16); spacing: Theme.px(2)
                        Text {
                            width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                            text: dcol.lk ? String(dcol.lk.verdict_label || dcol.lk.verdict || "") : ""
                            color: files.toneInk(dcol.lk ? dcol.lk.tone : "")
                            font { family: Theme.sans; pixelSize: Theme.lead; bold: true }
                        }
                        Text {
                            width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                            visible: !!text
                            text: dcol.lk ? String(dcol.lk.verdict_why || "") : ""
                            color: Theme.labelInk; font { family: Theme.sans; pixelSize: Theme.small }
                        }
                    }
                }
                Text {
                    visible: !!dcol.lk && dcol.lk.facts.length > 0
                    topPadding: Theme.px(5); text: dcol.lk && dcol.lk.kind === "sub" ? "THE CAPTURE" : "THE APP"
                    color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u }
                }
                Repeater {
                    model: dcol.lk ? dcol.lk.facts : []
                    Item {
                        width: dcol.width; height: Theme.px(18)
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.min(Theme.px(110), Math.round(dcol.width * 0.44))
                            elide: Text.ElideRight; textFormat: Text.PlainText
                            text: String(modelData[0]); color: Theme.labelInk
                            font { family: Theme.sans; pixelSize: Theme.small }
                        }
                        Text {
                            x: Math.min(Theme.px(114), Math.round(dcol.width * 0.44) + Theme.px(4))
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - x; elide: Text.ElideRight; textFormat: Text.PlainText
                            text: String(modelData[1]); color: Theme.text
                            font { family: Theme.mono; pixelSize: Theme.small }
                        }
                    }
                }
                Text {
                    visible: !!dcol.lk && dcol.lk.needs.length > 0
                    topPadding: Theme.px(5); text: dcol.lk && dcol.lk.kind === "sub" ? "WHAT THIS KIT CAN DO WITH IT" : "WHAT IT ASKS THE HARDWARE FOR"
                    color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u }
                }
                Repeater {
                    model: dcol.lk ? dcol.lk.needs : []
                    Column {
                        width: dcol.width; spacing: 0; topPadding: Theme.px(3)
                        Row {
                            spacing: Theme.px(6)
                            Text {
                                width: Math.min(Theme.px(160), Math.round(dcol.width * 0.62))
                                elide: Text.ElideRight; textFormat: Text.PlainText
                                text: String(modelData[0]); color: Theme.text
                                font { family: Theme.sans; pixelSize: Theme.small }
                            }
                            Text {
                                text: files.haveWord(modelData[1]); color: files.haveInk(modelData[1])
                                font { family: Theme.mono; pixelSize: Theme.small; bold: true }
                            }
                        }
                        Text {
                            width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                            leftPadding: Theme.px(8)
                            text: String(modelData[2]); color: Theme.muted
                            font { family: Theme.sans; pixelSize: Theme.tiny }
                        }
                    }
                }
                Text {
                    visible: !!dcol.lk && dcol.lk.buy.length > 0
                    topPadding: Theme.px(5); text: "WHAT WOULD CLOSE THE GAP"
                    color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u }
                }
                Repeater {
                    model: dcol.lk ? dcol.lk.buy : []
                    Text {
                        width: dcol.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                        text: "· " + String(modelData); color: Theme.cyan
                        font { family: Theme.sans; pixelSize: Theme.small }
                    }
                }
                Repeater {
                    model: dcol.lk ? dcol.lk.notes : []
                    Text {
                        width: dcol.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                        topPadding: Theme.px(4)
                        text: String(modelData); color: Theme.muted
                        font { family: Theme.sans; pixelSize: Theme.tiny }
                    }
                }

                Text { visible: !!dcol.e.text; topPadding: Theme.px(5); text: "CONTENTS"; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u } }
                Text {
                    visible: !!dcol.e.text
                    width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText
                    text: files.textOf === files.want && files.text !== "" ? files.text : "loading…"; color: Theme.text; font { family: Theme.mono; pixelSize: Theme.small }
                }
                Text {
                    visible: !dcol.e.text && !dcol.e.dir && !dcol.e.look
                    width: parent.width; wrapMode: Text.WordWrap; topPadding: Theme.px(5)
                    text: "A offers what can be done with it."; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                }
            }
        }
    }
}
