// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// One of Home's sixteen tiles.
Item {
    id: tile
    property string key: ""
    property string title: ""
    property string sub: ""
    property string live: ""
    property bool current: false
    property bool running: false
    signal picked()

    Rectangle {          // the focus ring: amber, with a faint wider edge for the glow
        visible: tile.current
        anchors { fill: parent; margins: -Theme.px(4) }
        radius: Theme.px(10); color: "transparent"
        border.width: Theme.px(2); border.color: Qt.rgba(1, 0.71, 0.26, 0.22)
    }
    Rectangle {
        anchors.fill: parent
        radius: Theme.px(6)
        border.width: Theme.hair
        border.color: tile.running ? Theme.green2 : Theme.line
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.tileTop }
            GradientStop { position: 1; color: Theme.tileBottom }
        }
    }
    Rectangle {
        visible: tile.current
        anchors { fill: parent; margins: -Theme.px(2) }
        radius: Theme.px(8); color: "transparent"
        border.width: Theme.px(2); border.color: Theme.amber
    }
    Text {
        x: Theme.px(11); y: Theme.px(9)
        text: tile.title.toUpperCase() + (tile.running ? " ●" : "")
        color: Theme.green
        font { family: Theme.mono; pixelSize: Theme.title; bold: true; letterSpacing: 1.3 * Theme.u }
    }
    Image {
        x: parent.width - Theme.px(35); y: Theme.px(8); width: Theme.px(26); height: Theme.px(26)
        opacity: 0.8
        sourceSize: Qt.size(Theme.px(26), Theme.px(26))
        source: "image://icon/" + tile.key + "/68ffe0"
    }
    Text {
        x: Theme.px(11); width: parent.width - Theme.px(22)
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: Theme.px(6)
        text: tile.live
        color: Theme.amber
        elide: Text.ElideRight
        font { family: Theme.mono; pixelSize: Theme.small }
    }
    Text {
        x: Theme.px(11); width: parent.width - Theme.px(22)
        anchors { bottom: parent.bottom; bottomMargin: Theme.px(8) }
        text: tile.sub
        color: Theme.muted
        elide: Text.ElideRight
        font { family: Theme.sans; pixelSize: Theme.small }
    }
    MouseArea { anchors.fill: parent; onClicked: tile.picked() }
}
