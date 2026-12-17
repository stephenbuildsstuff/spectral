// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
import QtQuick

// Sensors: what weather stations, tyre and door sensors and meters broadcast (rtl_433). Pick a frequency; the
// list is what was heard there. Neighbours' devices show too: it stays on this screen. Receive only.
Item {
    id: sensors
    property var st: ({})
    property string mode: "idle"
    readonly property bool running: mode === "sensors"
    readonly property var devices: running && st.data ? (st.data.devices || []) : []
    property int sel: 0
    signal back()

    readonly property var choices: [[433.92, "433.92 MHz"], [315.0, "315 MHz"], [915.0, "915 MHz"], [868.95, "868.95 MHz · meters"], [868.3, "868.3 MHz · meters"]]
    function f1(x) { return Math.round(x * 10) / 10 }
    function ago(s) {
        if (s === undefined || s === null || isNaN(s)) return ""
        s = Math.max(0, s)
        return s < 2 ? "now" : s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"
    }
    function readings(f) {                       // the fields a device sent, in the units the page uses
        var out = []
        for (var k in (f || {})) {
            var v = f[k]
            if (/^temperature(_\d+)?_C$/.test(k)) out.push(f1(v * 9 / 5 + 32) + " °F")
            else if (/^temperature(_\d+)?_F$/.test(k)) out.push(f1(v) + " °F")
            else if (k.indexOf("humidity") === 0) out.push(v + "% RH")
            else if (k === "battery_ok") out.push(v ? "batt OK" : "batt LOW")
            else if (k === "pressure_kPa") out.push(f1(v * 0.145038) + " psi")
            else if (k === "pressure_PSI") out.push(f1(v) + " psi")
            else if (k === "wind_avg_km_h") out.push("wind " + f1(v / 1.609) + " mph")
            else if (k === "rain_mm") out.push("rain " + f1(v / 25.4) + " in")
            else out.push(k.replace(/_/g, " ") + " " + (typeof v === "number" ? f1(v) : v))
        }
        return out.slice(0, 6).join(" · ")
    }
    function start(i) { hub.act({a: "tool", tool: "sensors", arg: choices[i][0]}) }
    readonly property var keys: running ? [["B", "back"], ["Y", "stop radio"]] : [["◀▶", "frequency"], ["A", "start"], ["B", "back"], ["Y", "stop radio"]]
    function key(name, text) {
        if (name === "b" || name === "back") back()
        else if (name === "y") hub.act({a: "quiet"})
        else if (running) return
        else if (name === "left") sel = Math.max(0, sel - 1)
        else if (name === "right") sel = Math.min(choices.length - 1, sel + 1)
        else if (name === "a") start(sel)
    }

    Rectangle {
        visible: !sensors.running
        anchors.centerIn: parent
        width: Theme.px(760); height: Theme.px(200); radius: Theme.px(5)
        color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Column {
            anchors.centerIn: parent; spacing: Theme.px(14)
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                color: Theme.text; font { family: Theme.sans; pixelSize: Theme.lead }
                text: !hub.online ? "Spectral's radio server is not running." : "Weather stations, tyre and door sensors, meters: what they broadcast."
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: Theme.px(6)
                Repeater {
                    model: sensors.choices
                    Rectangle {
                        width: lab.implicitWidth + Theme.px(22); height: Theme.px(32); radius: Theme.px(5); color: Theme.panel2
                        border.width: sensors.sel === index ? Theme.px(2) : Theme.hair
                        border.color: sensors.sel === index ? Theme.amber : Theme.green2
                        Text { id: lab; anchors.centerIn: parent; text: modelData[1]; color: Theme.green; font { family: Theme.sans; pixelSize: Theme.body } }
                        MouseArea { anchors.fill: parent; onClicked: { sensors.sel = index; sensors.start(index) } }
                    }
                }
            }
            Text {
                width: Theme.px(700); wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
                text: "Neighbours' devices show too: keep it to this screen. The two 868 MHz choices are Wireless M-Bus, the European utility-meter standard — 868.95 is Mode C&T, 868.3 is Mode S."
            }
        }
    }
    Rectangle {
        visible: sensors.running
        anchors { fill: parent; margins: Theme.px(8) }
        radius: Theme.px(5); color: Theme.panel; border.width: Theme.hair; border.color: Theme.line
        Corners {}
        Text {
            x: Theme.px(10); y: Theme.px(8); width: parent.width - Theme.px(20); elide: Text.ElideRight
            color: Theme.amber; font { family: Theme.mono; pixelSize: Theme.small; bold: true; letterSpacing: 1.4 * Theme.u }
            text: (((sensors.st.mode && sensors.st.mode.detail) || "") + " · " + sensors.devices.length + " devices · " + ((sensors.st.data && sensors.st.data.packets) || 0) + " packets").toUpperCase()
        }
        Text {
            visible: sensors.devices.length === 0
            x: Theme.px(16); y: Theme.px(36); color: Theme.muted; font { family: Theme.sans; pixelSize: Theme.small }
            text: "No sensors heard yet. Most report every 30 to 60 seconds."
        }
        ListView {
            id: list
            x: Theme.px(10); y: Theme.px(30); width: parent.width - Theme.px(20); height: parent.height - y - Theme.px(8)
            clip: true; interactive: false; model: sensors.devices
            delegate: Item {
                width: list.width; height: Theme.px(26)
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.hair; color: Theme.line }
                Text { id: s0; x: Theme.px(8); width: Theme.px(60); anchors.verticalCenter: parent.verticalCenter; text: sensors.ago(sensors.st.now - modelData.last); color: Theme.green; font { family: Theme.mono; pixelSize: Theme.body } }
                Text { id: s2; anchors { right: parent.right; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter } text: modelData.count + "×"; color: Theme.muted; font { family: Theme.mono; pixelSize: Theme.body } }
                Text {
                    anchors { left: s0.right; leftMargin: Theme.px(6); right: s2.left; rightMargin: Theme.px(8); verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight; color: Theme.text; font { family: Theme.sans; pixelSize: Theme.body }
                    text: modelData.model + " · " + sensors.readings(modelData.fields)
                }
            }
        }
    }
}
