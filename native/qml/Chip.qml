// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// One of the header's status chips: plain, on (green), warn (amber) or bad (red).
Rectangle {
    id: chip
    property string label: ""
    property string kind: ""
    property bool bare: false
    readonly property color ink: kind === "on" ? Theme.green : kind === "warn" ? Theme.amber : kind === "bad" ? Theme.red : Theme.muted
    implicitWidth: t.implicitWidth + Theme.px(12)
    implicitHeight: Theme.px(18)
    radius: Theme.px(4)
    color: "transparent"
    border.width: bare ? 0 : Theme.hair
    border.color: kind === "" ? Theme.line : Qt.rgba(ink.r, ink.g, ink.b, 0.55)
    Text {
        id: t
        anchors.centerIn: parent
        text: chip.label
        color: chip.ink
        font { family: Theme.mono; pixelSize: Theme.small; bold: chip.bare }
    }
}
