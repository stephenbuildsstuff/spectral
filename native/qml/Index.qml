// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Index: where every tool lives now. The same table as the web page's, from the one source of truth
// (build397/entries.py → qml/ix.json, by native/tools/gen-ix.py). Left: the groups and Find.
// Right: what is in the group, or what the search found, and the one in hand.
// A on a tool that has a screen of its own opens that screen here.
Item {
    id: ix
    property var dialogs: null
    readonly property var tiles: home ? home.tiles : []       // Home's own list, for naming a tool's screen
    property var home: null
    property var book: ({groups: [], entries: []})
    property string group: "screen"
    property string query: ""
    property string zone: "rows"                 // "rows", "list" or "detail"
    property int rowSel: 0
    property int sel: 0
    signal back()
    signal openView(string name)
    signal say(string message, bool bad)

    Component.onCompleted: book = indexBook      // the table is a file of this program, read in main.cpp
    function groupOf(key) { var g = book.groups || []; for (var i = 0; i < g.length; i++) if (g[i][0] === key) return g[i]; return ["", key, ""] }
    function screenOf(e) {
        if (!e[5]) return ""
        for (var i = 0; i < tiles.length; i++) if (tiles[i][0] === e[5]) return String(tiles[i][1])
        return "Settings"
    }
    readonly property var matches: {
        var all = book.entries || []
        if (query !== "") {
            var q = query.toLowerCase()
            return all.filter(function (e) { return (e[1] + " " + e[2] + " " + e[6] + " " + e[4]).toLowerCase().indexOf(q) >= 0 })
        }
        return all.filter(function (e) { return e[3] === ix.group })
    }
    onMatchesChanged: if (sel >= matches.length) sel = 0
    readonly property var entry: matches.length ? matches[Math.min(sel, matches.length - 1)] : null
    readonly property var rows: {
        var out = (book.groups || []).map(function (g) { return {id: g[0], k: String(g[1]), v: String((ix.book.entries || []).filter(function (e) { return e[3] === g[0] }).length)} })
        out.push({id: "find", k: "Find…", v: query !== "" ? "“" + query + "”" : "A"})
        return out
    }
    function find() {
        dialogs.prompt("Find a tool", "Type any part of a name — ours, the PortaPack's or the Flipper's — or a word from what it does. Empty clears the search.", query, function (v) {
            ix.query = String(v || "").trim(); ix.sel = 0
            if (ix.matches.length) { ix.zone = "list"; ix.sel = 0 }
        })
    }
    function press(id) {
        if (id === "find") { if (query !== "") { query = ""; sel = 0; say("search cleared", false) } else find(); return }
        group = id; query = ""; sel = 0
        if (matches.length && zone === "rows") { /* the list is beside it; ▶ goes there */ }
    }
    function open_() {
        var e = entry
        if (!e) return
        if (e[5]) { openView(e[5]); return }
        dialogs.info(String(e[1]), groupOf(e[3])[1] + ". " + e[6])
    }
    readonly property var detail: {
        var e = entry, o = []
        if (!e) return [["small", "Nothing matches that. A on Find tries another word."]]
        o.push(["h3", String(e[1])], ["small", e[4] ? String(e[4]) : "not a screen on this kit"])
        o.push(["h4", e[5] ? "What it is" : String(groupOf(e[3])[1])], ["small", String(e[6])])
        if (e[2]) o.push(["h4", "Also called"], ["small", String(e[2])])
        if (e[5]) o.push(["small", "A opens " + screenOf(e) + "."])
        return o
    }
    readonly property var keys: zone === "rows" ? [["A", rows[rowSel] && rows[rowSel].id === "find" ? (query !== "" ? "clear the search" : "search") : "show this group"], ["▲▼", "move"], ["▶", "the list"], ["B", "back"]]
        : zone === "list" ? [["A", entry && entry[5] ? "open " + screenOf(entry) : "what it is"], ["▲▼", "move"], ["◀", "groups"], ["▶", "details"], ["B", "back"]]
        : [["▲▼", "scroll"], ["◀", "the list"], ["B", "back"]]
    function key(name, text) {
        if (name === "b" || name === "back") { back(); return }
        if (zone === "rows") {
            if (name === "up") rowSel = Math.max(0, rowSel - 1)
            else if (name === "down") rowSel = Math.min(rows.length - 1, rowSel + 1)
            else if (name === "a") press(rows[rowSel].id)
            else if (name === "right" && matches.length) zone = "list"
        } else if (zone === "list") {
            if (name === "up") { if (sel > 0) sel--; else zone = "rows" }
            else if (name === "down") sel = Math.min(matches.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(matches.length - 1, sel + 8)
            else if (name === "left") zone = "rows"
            else if (name === "right") zone = "detail"
            else if (name === "a") open_()
            if (name === "up" || name === "down" || name === "pgup" || name === "pgdn") det.contentY = 0
        } else {
            if (name === "up" || name === "down") det.scrollBy(name === "down" ? 60 : -60)
            else if (name === "pgup" || name === "pgdn") det.scrollBy(name === "pgdn" ? 220 : -220)
            else if (name === "left") zone = "list"
        }
    }

    // ================================================================ the groups
    Column {
        id: rowsCol
        x: Theme.px(8); y: Theme.px(8); width: Theme.px(250); spacing: Theme.px(4)
        Repeater {
            model: ix.rows
            Rectangle {
                readonly property bool current: ix.zone === "rows" && ix.rowSel === model.index
                width: rowsCol.width; height: Theme.px(29); radius: Theme.px(5); color: Theme.panel2
                border.width: current ? Theme.px(2) : Theme.hair
                border.color: current ? Theme.amber : modelData.id === ix.group && ix.query === "" ? Theme.green2 : Theme.line
                Text { id: gk; x: Theme.px(9); anchors.verticalCenter: parent.verticalCenter; text: String(modelData.k).toUpperCase()
                       color: modelData.id === ix.group && ix.query === "" ? Theme.green : Theme.muted; font { family: Theme.sans; pixelSize: Theme.small; letterSpacing: 0.6 * Theme.u } }
                Text { anchors { left: gk.right; leftMargin: Theme.px(8); right: parent.right; rightMargin: Theme.px(9); verticalCenter: parent.verticalCenter }
                       horizontalAlignment: Text.AlignRight; elide: Text.ElideRight; textFormat: Text.PlainText; text: modelData.v
                       color: Theme.text; font { family: Theme.mono; pixelSize: Theme.body } }
                MouseArea { anchors.fill: parent; onClicked: { ix.zone = "rows"; ix.rowSel = model.index; ix.press(modelData.id) } }
            }
        }
    }

    Rectangle {
        id: top_
        anchors { left: rowsCol.right; leftMargin: Theme.px(10); right: parent.right; rightMargin: Theme.px(8) }
        y: Theme.px(8); height: Theme.px(46)
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Text { x: Theme.px(10); y: Theme.px(6); text: "Index · where everything lives"; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead } }
        Text {
            x: Theme.px(10); y: Theme.px(25); width: parent.width - Theme.px(20); elide: Text.ElideRight; textFormat: Text.PlainText
            color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: ix.query !== "" ? "searching for “" + ix.query + "” · A on Find clears it" : String(ix.groupOf(ix.group)[2])
        }
    }

    Item {
        anchors { left: top_.left; right: top_.right; top: top_.bottom; topMargin: Theme.px(6); bottom: parent.bottom; bottomMargin: Theme.px(8) }
        Rectangle {
            id: listBox
            width: Math.round((parent.width - Theme.px(6)) * 0.5); height: parent.height
            radius: Theme.px(5); color: Theme.panel; border.width: ix.zone === "list" ? Theme.px(2) : Theme.hair; border.color: ix.zone === "list" ? Theme.amber : Theme.line
            Text {
                x: Theme.px(8); y: Theme.px(6); width: parent.width - Theme.px(16); elide: Text.ElideRight; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true; letterSpacing: 0.8 * Theme.u }
                text: ((ix.query !== "" ? "Found" : String(ix.groupOf(ix.group)[1])) + (ix.matches.length ? " (" + ix.matches.length + ")" : "")).toUpperCase()
            }
            Text {
                visible: !ix.matches.length
                x: Theme.px(8); y: Theme.px(28); width: parent.width - Theme.px(16); wrapMode: Text.WordWrap; color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: "Nothing matches that. B goes back; A on Find tries another word."
            }
            ListView {
                id: lv
                x: Theme.px(4); y: Theme.px(24); width: parent.width - Theme.px(8); height: parent.height - y - Theme.px(6)
                clip: true; interactive: false; model: ix.matches
                currentIndex: ix.sel
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Item {
                    readonly property bool current: ix.zone !== "rows" && ix.sel === model.index
                    width: lv.width; height: Theme.px(23)
                    Rectangle { anchors.fill: parent; visible: parent.current; color: Theme.selBg }
                    Rectangle { width: Theme.px(3); height: parent.height; color: parent.current ? Theme.amber : "transparent" }
                    Text { id: sc; anchors { right: parent.right; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, parent.width * 0.4); elide: Text.ElideRight; textFormat: Text.PlainText
                           text: ix.screenOf(modelData) || "—"; color: modelData[5] ? Theme.green : Theme.muted; font { family: Theme.sans; pixelSize: Theme.tiny } }
                    Text { anchors { left: parent.left; leftMargin: Theme.px(8); right: sc.left; rightMargin: Theme.px(6); verticalCenter: parent.verticalCenter } elide: Text.ElideRight; textFormat: Text.PlainText
                           text: String(modelData[1]); color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body } }
                    MouseArea { anchors.fill: parent; onClicked: { ix.zone = "list"; ix.sel = model.index } }
                }
            }
        }
        Rectangle {
            anchors { left: listBox.right; leftMargin: Theme.px(6); right: parent.right } height: parent.height
            radius: Theme.px(5); color: Theme.panel; border.width: ix.zone === "detail" ? Theme.px(2) : Theme.hair; border.color: ix.zone === "detail" ? Theme.amber : Theme.line
            Flickable {
                id: det
                anchors { fill: parent; margins: Theme.px(8) }
                clip: true; interactive: false; contentHeight: dcol.height
                function scrollBy(dy) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + Theme.px(dy))) }
                Column {
                    id: dcol
                    width: det.width; spacing: Theme.px(2)
                    Repeater {
                        model: ix.detail
                        Text {
                            readonly property string k: modelData[0]
                            width: dcol.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                            topPadding: k === "h4" ? Theme.px(6) : 0
                            text: k === "h4" ? String(modelData[1]).toUpperCase() : modelData[1]
                            color: k === "h4" ? Theme.muted : k === "small" ? Theme.muted : Theme.text
                            font { family: Theme.sans; bold: k === "h3"; pixelSize: k === "h3" ? Theme.lead : k === "h4" ? Theme.tiny : Theme.small; letterSpacing: k === "h4" ? 0.8 * Theme.u : 0 }
                        }
                    }
                }
            }
        }
    }
}
