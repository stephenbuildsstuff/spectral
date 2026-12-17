// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
pragma Singleton
import QtQuick

// The window's colours and type.
//
// Three looks, the same three the web window has, with the same names and the same values, so a kit set to
// Cyber looks like itself in either window:
//
//   Orbiter   the kit's own and the default: a retro-futurist VFD panel. Starfield, glass panels with amber
//             HUD corners, VFD cyan for what is live, amber for labels. Shared with Deckhand and Starfix.
//   Cyber     the Remote Help palette: navy, cyan accent, fuchsia for attention and the focus ring.
//   Terminal  the original green look.
//
// Only Orbiter carries the starfield and the corner brackets; the other two are flat and plain, as they are on
// the page. Everything else is one palette swap, which is why every colour in this window comes from here and
// no screen writes a hex value of its own.
QtObject {
    id: theme

    readonly property var looks: [{
        id: "orbiter", name: "Orbiter", stars: true, corners: true,
        bg: "#03060d", bgTop: "#02040a", bgBottom: "#090e1c",
        panel: "#060d16", panel2: "#0a1620", panel3: "#040a11",
        line: "#1a3a46", line2: "#10242c",
        text: "#daeef0", muted: "#688c9a", labelInk: "#9ab8c4",
        green: "#68ffe0", green2: "#34b09e", amber: "#ffb642", red: "#ff5c5c",
        cyan: "#7ad8ff", blue: "#8f9dff", onAccent: "#04120f",
        headTop: "#0a111e", headBottom: "#050a13", foot: "#02050b",
        tileTop: "#0b1721", tileBottom: "#071018", dialog: "#07111a", selBg: "#14202a"
    }, {
        id: "cyber", name: "Cyber", stars: false, corners: false,
        bg: "#0b0b14", bgTop: "#0b0b14", bgBottom: "#0b0b14",
        panel: "#11111d", panel2: "#1a1a30", panel3: "#0a0a16",
        line: "#3c3c64", line2: "#26263e",
        text: "#e6e6ff", muted: "#8f8fb8", labelInk: "#b3b3d8",
        green: "#05d9e8", green2: "#1e9dab", amber: "#ff3da6", red: "#ff3b3b",
        cyan: "#5ae6f2", blue: "#b36bff", onAccent: "#04141a",
        headTop: "#17172e", headBottom: "#0c0c18", foot: "#0a0a14",
        tileTop: "#18183a", tileBottom: "#0e0e1e", dialog: "#13131f", selBg: "#1c1c42"
    }, {
        id: "terminal", name: "Terminal", stars: false, corners: false,
        bg: "#040807", bgTop: "#040807", bgBottom: "#040807",
        panel: "#0a120f", panel2: "#0e1a16", panel3: "#06100c",
        line: "#1b2d26", line2: "#12201b",
        text: "#d9f7e8", muted: "#86a89a", labelInk: "#a6c6b8",
        green: "#3dff9a", green2: "#1fae68", amber: "#ffb21e", red: "#ff4f4f",
        cyan: "#3fd8ff", blue: "#8b9dff", onAccent: "#04140b",
        headTop: "#0b1713", headBottom: "#07100d", foot: "#060c0a",
        tileTop: "#0f1d18", tileBottom: "#08110e", dialog: "#0d1914", selBg: "#16392b"
    }]

    // Which one. The window keeps its own choice beside its other settings, as the page keeps its own in the
    // browser; an unknown name falls back to Orbiter rather than to no colours at all.
    readonly property int at: {
        var k = typeof prefs !== "undefined" && prefs ? prefs.theme : "orbiter"
        for (var i = 0; i < looks.length; i++) if (looks[i].id === k) return i
        return 0
    }
    readonly property var p: looks[at]
    readonly property string look: p.id
    readonly property string lookName: p.name
    readonly property bool stars: p.stars
    readonly property bool corners: p.corners

    readonly property color bg: p.bg
    readonly property color bgTop: p.bgTop
    readonly property color bgBottom: p.bgBottom
    readonly property color panel: p.panel
    readonly property color panel2: p.panel2
    readonly property color panel3: p.panel3
    readonly property color line: p.line
    readonly property color line2: p.line2
    readonly property color text: p.text
    readonly property color muted: p.muted
    readonly property color green: p.green
    readonly property color green2: p.green2
    readonly property color amber: p.amber
    readonly property color red: p.red
    readonly property color cyan: p.cyan
    readonly property color blue: p.blue
    readonly property color onAccent: p.onAccent
    // The surfaces, which are a look rather than a meaning: the header, the foot, a Home tile, a pop-up's
    // body, and the row the D-pad is on. They were written as hex where they were used, which is why only
    // one of the three looks was ever right.
    readonly property color headTop: p.headTop
    readonly property color headBottom: p.headBottom
    readonly property color foot: p.foot
    readonly property color tileTop: p.tileTop
    readonly property color tileBottom: p.tileBottom
    readonly property color dialog: p.dialog
    readonly property color selBg: p.selBg
    // A name beside a value. `muted` is for prose, where there is enough of it to read by shape; at `tiny` on
    // this panel it is too dim, which is most of what made Settings hard. This is the same hue, lifted.
    readonly property color labelInk: p.labelInk

    // Sizes are written for the page's 854x480 and multiplied here: whole screen pixels, so edges stay sharp.
    readonly property real u: uiScale
    readonly property int hair: Math.max(1, Math.floor(u))
    function px(n) { return Math.round(n * u) }
    readonly property string mono: "DejaVu Sans Mono"
    readonly property string sans: "DejaVu Sans"

    // ---- TYPE: one scale for the whole window. Use these roles for text, never a bare px().
    //
    // The standard, and why it is not the page's. The page's sizes were drawn for a browser window of
    // 854x480 on a desk. This panel is five inches across at about 293 dpi; the desktop scales by 1.5, so
    // the window works in 854x480 too - but a "10.5" there is sixteen device pixels on a very fine screen,
    // which lands near four points. It reads perfectly in a screenshot on a monitor and poorly on the kit,
    // which is the trap: everything here was checked in screenshots.
    //
    // So: seven roles, and `tiny` is the FLOOR - nothing in this window may be smaller. Before this there
    // were fourteen different sizes between 9.5 and 26, each invented where it was used.
    // The steps are chosen so that NOTHING had to be made smaller to join the scale: every size in the
    // window moved up by two or less, or stayed where it was. Shrinking the largest text on a screen
    // because a scale said so would be the opposite of the point.
    readonly property int tiny: px(12)        // was 9.5, 10, 10.5, 11 - key hints, units, section heads
    readonly property int small: px(13)       // was 11.5, 12 - notes under a row, secondary lines
    readonly property int body: px(14)        // was 12.5, 13 - the default for anything read
    readonly property int lead: px(15)        // was 13.5, 14, 15 - a value beside its name
    readonly property int title: px(17)       // was 16, 17 - a screen or panel heading
    readonly property int big: px(20)         // was 18, 19, 20
    readonly property int display: px(26)     // was 24, 26 - the one number a panel is about
    readonly property int giant: px(42)       // was 40, 42 - the frequency, read across a room
}
