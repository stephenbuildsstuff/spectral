// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// The footer: which key does what on this screen. keys: [["A", "open"], ...]
Row {
    id: hints
    property var keys: []
    spacing: Theme.px(14)
    Repeater {
        model: hints.keys
        Row {
            spacing: Theme.px(6)
            anchors.verticalCenter: parent ? parent.verticalCenter : undefined
            Rectangle {
                width: Math.max(Theme.px(16), cap.implicitWidth + Theme.px(8)); height: Theme.px(14); radius: height / 2
                color: "transparent"; border.width: Theme.px(1.5); border.color: Theme.amber
                anchors.verticalCenter: parent.verticalCenter
                Text { id: cap; anchors.centerIn: parent; text: modelData[0]; color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.tiny; bold: true } }
            }
            Text { text: modelData[1]; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.small } anchors.verticalCenter: parent.verticalCenter }
        }
    }
}
