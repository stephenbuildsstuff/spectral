// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// One row of the receiver's controls: its name, and its value between ◀ ▶.
Rectangle {
    id: row
    property string label: ""
    property string value: ""
    property bool current: false
    property bool on: false
    property bool plain: false                  // no ◀ ▶: a row that is only pressed
    signal picked()
    signal step(int d)
    height: Theme.px(31)
    radius: Theme.px(5)
    color: Theme.panel2
    border.width: current ? Theme.px(2) : Theme.hair
    border.color: current ? Theme.amber : on ? Theme.green2 : Theme.line
    Text {
        id: name
        x: Theme.px(10); anchors.verticalCenter: parent.verticalCenter
        width: Math.min(implicitWidth, row.width - side.width - Theme.px(26)); elide: Text.ElideRight      // the value comes first: a long name is cut short
        text: row.label.toUpperCase()
        color: Theme.labelInk
        font { family: Theme.sans; pixelSize: Theme.tiny; letterSpacing: 0.8 * Theme.u }
    }
    Row {
        id: side
        anchors { right: parent.right; rightMargin: Theme.px(9); verticalCenter: parent.verticalCenter }
        spacing: Theme.px(6)
        Text { text: "◀"; visible: !row.plain; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny } anchors.verticalCenter: parent.verticalCenter }
        Text {
            text: row.value
            color: row.current ? Theme.amber : Theme.text
            font { family: Theme.mono; pixelSize: Theme.lead }
            elide: Text.ElideRight
            width: Math.min(implicitWidth, Math.round(row.width * 0.6))
            anchors.verticalCenter: parent.verticalCenter
        }
        Text { text: "▶"; visible: !row.plain; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.tiny } anchors.verticalCenter: parent.verticalCenter }
    }
    MouseArea {
        anchors.fill: parent
        onClicked: function (mouse) { row.picked(); if (mouse.x > row.width * 0.45) row.step(mouse.x > row.width * 0.75 ? 1 : -1) }
    }
}
