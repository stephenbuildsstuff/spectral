// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick
import Spectral 1.0

// The three boxes every screen uses, over a dimmed screen:
//   menu(title, detail, options)        options: [{t: text, cls: "" | "cur" | "bad", fn: function}]
//   prompt(title, detail, text, fn)     a line to type; A hands fn the text
//   confirm(title, detail, fn)          Cancel / Yes; it opens on Cancel
//   info(title, detail)                 something to read; any key closes it
//   secret(title, detail, fn)           a line to type that is never shown: dots on the screen (a password)
//   picture(title, svg, detail)         a picture from the server (a QR code); any key closes it
// While one is open it takes every key. A chosen option's function may open the next box.
Item {
    id: dlg
    anchors.fill: parent
    visible: mode !== ""
    property string mode: ""
    property string title: ""
    property string detail: ""
    property var options: []
    property int sel: 0
    property string text: ""
    property var done: null
    property bool masked: false
    property string svg: ""
    readonly property bool open: mode !== ""
    readonly property var keys: mode === "menu" ? [["▲▼", "move"], ["A", "choose"], ["B", "close"]]
        : mode === "prompt" ? [["keys", "type"], ["A", "accept"], ["B", "cancel"]]
        : mode === "confirm" ? [["◀▶", "move"], ["A", "press"], ["B", "cancel"]] : [["A", "close"]]
    function secret(title, detail, fn) { prompt(title, detail, "", fn); dlg.masked = true }
    function picture(title, svg, detail) { dlg.title = title; dlg.detail = detail || ""; dlg.svg = svg; dlg.mode = "picture" }

    function menu(title, detail, options) {
        var at = 0
        for (var i = 0; i < options.length; i++) if (options[i].cls === "cur") at = i
        dlg.title = title; dlg.detail = detail || ""; dlg.options = options; dlg.sel = at; dlg.mode = "menu"
    }
    function prompt(title, detail, text, fn) { dlg.title = title; dlg.detail = detail || ""; dlg.text = text || ""; dlg.done = fn; dlg.mode = "prompt" }
    function confirm(title, detail, fn) { dlg.title = title; dlg.detail = detail || ""; dlg.done = fn; dlg.sel = 0; dlg.mode = "confirm" }
    function info(title, detail) { dlg.title = title; dlg.detail = detail || ""; dlg.mode = "info" }
    function close() { mode = ""; options = []; done = null; text = ""; masked = false; svg = "" }
    function choose(i) { var fn = options[i] ? options[i].fn : null; close(); if (fn) fn() }
    function accept() { var fn = done, t = text; close(); if (fn) fn(t) }
    function dots(n) { var o = ""; for (var i = 0; i < n; i++) o += "•"; return o }
    function key(name, text) {
        if (mode === "menu") {
            if (name === "up") sel = Math.max(0, sel - 1)
            else if (name === "down") sel = Math.min(options.length - 1, sel + 1)
            else if (name === "pgup") sel = Math.max(0, sel - 8)
            else if (name === "pgdn") sel = Math.min(options.length - 1, sel + 8)
            else if (name === "a") choose(sel)
            else if (name === "b" || name === "back") close()
        } else if (mode === "prompt") {
            if (name === "a" && text === " ") dlg.text += " "
            else if (name === "a") accept()
            else if (name === "b") close()
            else if (name === "back") dlg.text = dlg.text.slice(0, -1)
            else if (name === "text" && dlg.text.length < 600) dlg.text += text
        } else if (mode === "confirm") {
            if (name === "left" || name === "right") sel = 1 - sel
            else if (name === "a") { if (sel === 1) accept(); else close() }
            else if (name === "b" || name === "back") close()
        } else if (name === "a" || name === "b" || name === "back") close()
    }

    Rectangle { anchors.fill: parent; color: "#000000"; opacity: 0.7 }
    MouseArea { anchors.fill: parent; onClicked: dlg.close() }
    Rectangle {
        id: box
        anchors.centerIn: parent
        width: Theme.px(420)
        height: Math.min(dlg.height - Theme.px(40), col.height + Theme.px(24))
        radius: Theme.px(6); color: Theme.dialog; border.width: Theme.px(2); border.color: Theme.amber
        MouseArea { anchors.fill: parent }
        Column {
            id: col
            x: Theme.px(12); y: Theme.px(12); width: parent.width - Theme.px(24); spacing: Theme.px(6)
            Text { width: parent.width; text: dlg.title; color: Theme.text; wrapMode: Text.WordWrap; font { family: Theme.sans; pixelSize: Theme.title } }
            Text { width: parent.width; text: dlg.detail; visible: text !== ""; color: Theme.muted; wrapMode: Text.WordWrap; font { family: Theme.sans; pixelSize: Theme.small } }

            // menu
            ListView {
                id: list
                visible: dlg.mode === "menu"
                width: parent.width
                height: visible ? Math.min(contentHeight, dlg.height - Theme.px(150)) : 0
                clip: true; interactive: false
                spacing: Theme.px(3)
                model: dlg.mode === "menu" ? dlg.options : []
                currentIndex: dlg.sel
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Rectangle {
                    width: list.width; height: Theme.px(27); radius: Theme.px(5)
                    color: Theme.panel2
                    border.width: dlg.sel === index ? Theme.px(2) : Theme.hair
                    border.color: dlg.sel === index ? Theme.amber : Theme.line
                    Text {
                        x: Theme.px(10); width: parent.width - Theme.px(20); anchors.verticalCenter: parent.verticalCenter
                        text: modelData.t; elide: Text.ElideRight
                        color: modelData.cls === "bad" ? Theme.red : modelData.cls === "cur" ? Theme.amber : Theme.text
                        font { family: Theme.sans; pixelSize: Theme.lead }
                    }
                    MouseArea { anchors.fill: parent; onClicked: dlg.choose(index) }
                }
            }

            // prompt
            Rectangle {
                visible: dlg.mode === "prompt"
                width: parent.width; height: visible ? Theme.px(30) : 0; radius: Theme.px(5)
                color: Theme.panel3; border.width: Theme.px(2); border.color: Theme.amber
                Text {
                    x: Theme.px(8); width: parent.width - Theme.px(16); anchors.verticalCenter: parent.verticalCenter
                    text: (dlg.masked ? dlg.dots(dlg.text.length) : dlg.text) + "▏"; color: Theme.text; elide: Text.ElideLeft; textFormat: Text.PlainText
                    font { family: Theme.mono; pixelSize: Theme.lead }
                }
            }

            // a picture
            SvgView {
                visible: dlg.mode === "picture"
                width: parent.width; height: visible ? Math.min(width, dlg.height - Theme.px(150)) : 0
                svg: dlg.svg
            }

            // confirm
            Row {
                visible: dlg.mode === "confirm" || dlg.mode === "info" || dlg.mode === "picture"
                height: visible ? Theme.px(30) : 0
                spacing: Theme.px(8); anchors.right: parent.right
                Repeater {
                    model: dlg.mode === "confirm" ? ["Cancel", "Yes"] : dlg.mode === "info" || dlg.mode === "picture" ? ["Close"] : []
                    Rectangle {
                        width: Theme.px(96); height: Theme.px(28); radius: Theme.px(5); color: Theme.panel2
                        readonly property bool current: dlg.mode !== "confirm" || dlg.sel === index
                        border.width: current ? Theme.px(2) : Theme.hair
                        border.color: current ? Theme.amber : Theme.line
                        Text { anchors.centerIn: parent; text: modelData; color: index === 1 ? Theme.green : Theme.text; font { family: Theme.sans; pixelSize: Theme.lead } }
                        MouseArea { anchors.fill: parent; onClicked: { if (dlg.mode === "confirm" && index === 1) dlg.accept(); else dlg.close() } }
                    }
                }
            }
        }
    }
}
