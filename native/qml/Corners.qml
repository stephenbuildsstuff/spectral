// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// The amber brackets on a panel's corners: Orbiter's, as on the page. Cyber and Terminal have plain panels,
// so this draws nothing in them rather than every screen having to ask.
Item {
    anchors.fill: parent
    visible: Theme.corners
    Rectangle { x: Theme.px(0); y: Theme.px(0); width: Theme.px(14); height: Theme.px(2); color: Theme.amber }
    Rectangle { x: Theme.px(0); y: Theme.px(0); width: Theme.px(2); height: Theme.px(14); color: Theme.amber }
    Rectangle { x: parent.width - Theme.px(14); y: Theme.px(0); width: Theme.px(14); height: Theme.px(2); color: Theme.amber }
    Rectangle { x: parent.width - Theme.px(2); y: Theme.px(0); width: Theme.px(2); height: Theme.px(14); color: Theme.amber }
    Rectangle { x: Theme.px(0); y: parent.height - Theme.px(2); width: Theme.px(14); height: Theme.px(2); color: Theme.amber; opacity: 0.6 }
    Rectangle { x: Theme.px(0); y: parent.height - Theme.px(14); width: Theme.px(2); height: Theme.px(14); color: Theme.amber; opacity: 0.6 }
    Rectangle { x: parent.width - Theme.px(14); y: parent.height - Theme.px(2); width: Theme.px(14); height: Theme.px(2); color: Theme.amber; opacity: 0.6 }
    Rectangle { x: parent.width - Theme.px(2); y: parent.height - Theme.px(14); width: Theme.px(2); height: Theme.px(14); color: Theme.amber; opacity: 0.6 }
}
