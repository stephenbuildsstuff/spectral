// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
pragma Singleton
import QtQuick

// The recording readers' words, in one place: Listen's Rec tab opens all four of them, and Remotes opens the
// pagers one from its Transmit menu, so the text lives here rather than in both. Each takes the state block the
// kit sends for that reader and gives back the lines to show. Nothing here asks the kit for anything, and no
// reader transmits: they read a recording that is already on the kit.
QtObject {
    function has(v) { return v !== undefined && v !== null }

    // ---- a recording read back as a remote: the pulse analyser AND every named decoder, which a live run cannot afford
    function remoteLine(x) {
        var fam = x.family || x.family_key || ""
        return (x.bits ? x.bits + " bits" : "nothing sliced") + (x.code ? " · " + x.code : "") + (fam ? " · " + fam : "")
    }
    function namedLine(n) {
        var bits = []
        for (var k in n) if (k !== "model" && k !== "count") bits.push(k + " " + n[k])
        return n.model + (n.count > 1 ? " ×" + n.count : "") + (bits.length ? " · " + bits.join(", ") : "")
    }
    function remote(s) {
        s = s || ({})
        if (s.running) return "Reading " + (s.name || "the recording") + "… the analyser and all 354 decoders run over it, which takes a moment on a long one."
        if (s.err) return String(s.err)
        var out = [String(s.summary || "")], named = s.named || [], frames = (s.records || []).filter(function (r) { return !!r.bits })
        if (named.length) {
            out.push("")
            out.push("NAMED BY A DECODER — this is the identification a live run does not do:")
            named.forEach(function (n) { out.push("  " + namedLine(n)) })
        }
        if (frames.length) {
            out.push("")
            out.push("PACKAGES WITH A SLICED FRAME:")
            frames.forEach(function (r, i) { out.push("  " + (i + 1) + ". " + remoteLine(r)) })
        } else if (!named.length) {
            out.push("")
            out.push("Nothing sliced cleanly. Try again closer to the remote, or check the recording was made on the right frequency - the file name says which one it was.")
        }
        return out.join("\n")
    }

    // ---- pagers and signalling: the half that earns its keep at a venue
    function signalling(s) {
        s = s || ({})
        if (s.running) return "Reading " + (s.name || "the recording") + "… one pass for the pager rates, one for FLEX, one for the SAME alert headers, one for each tone family, one for MDC and our own two-tone pass, which is a second or two."
        if (s.err) return String(s.err)
        var out = [String(s.summary || "")]
        var add = function (head, list, line) { if ((list || []).length) { out.push(""); out.push(head); list.forEach(function (e) { out.push("  " + line(e)) }) } }
        add("PAGER MESSAGES:", s.pagers, function (p) {
            return p.standard + " · address " + p.address + " · function " + "ABCD"[p["function"] || 0] + (p.message ? " · " + p.message : "") + (p.count > 1 ? " (×" + p.count + ")" : "") })
        add("TONE SEQUENCES — the families share tones, so each reading names every one that fits:", s.tones, function (t) { return t.digits + "  (" + (t.standards || []).join(", ") + ")" })
        add("FLEX MESSAGES — this decodes message TEXT, which is why it was your call:", s.flex, function (f) { return "capcode " + f.capcode + "  " + (f.kind || "") + (f.message ? "  " + f.message : "") })
        add("TWO-TONE PAGES — the tones as MEASURED; which pager a pair belongs to is set by that system’s own programming, so nothing here guesses it:", s.twotone, function (t) { return t.at + "s  " + (t.words || "") })
        add("SAME ALERT HEADERS (NOAA weather radio, a public broadcast):", s.alerts, function (a) { return String(a.text) })
        add("MDC-1200 — which handset keyed up:", s.mdc, function (m) { return (has(m.secs) ? m.secs + "s  " : "") + (m.words || "") })
        if (s.mdc_err) { out.push(""); out.push("The MDC pass did not finish: " + s.mdc_err) }
        if (!(s.pagers || []).length && !(s.tones || []).length && !(s.mdc || []).length && !(s.flex || []).length
            && !(s.twotone || []).length && !(s.alerts || []).length && !s.running) {
            out.push("")
            out.push("Nothing in it. Check the recording was made on the system’s own frequency - the file name says which one it was - and that something was paged or keyed up while it ran.")
        }
        return out.join("\n")
    }

    // ---- 406 MHz distress beacons: receive only, and there is no transmit side anywhere in this
    function beaconLine(b) {
        var p = b.position
        return (b.self_test ? "SELF-TEST" : "DISTRESS") + " · " + b.format + " · country " + b.country + " · " + (b.protocol || "?")
            + "\n      15 Hex ID " + b.hex_id
            + (p ? "\n      " + p.lat.toFixed(4) + ", " + p.lon.toFixed(4) + " (to " + p.resolution + ", " + p.from + ")" : "\n      no position in this message")
            + "\n      error correction: " + ((b.bch1 && b.bch1.ok) ? "good" : "FAILED")
            + ((b.bch1 && b.bch1.corrected && b.bch1.corrected.length) ? " (" + b.bch1.corrected.length + " bit corrected)" : "")
            + " · at " + b.at + " s"
    }
    function beacon(s) {
        s = s || ({})
        if (s.running) return "Reading " + (s.name || "the recording") + "… each loud stretch is demodulated and checked against the frame and both error-correcting codes."
        if (s.err) return String(s.err)
        var out = [String(s.summary || "")]
        if ((s.beacons || []).length) {
            out.push("")
            out.push("BEACONS:")
            s.beacons.forEach(function (b, i) { out.push("  " + (i + 1) + ". " + beaconLine(b)) })
            out.push("")
            out.push("A real alert is already with a rescue coordination centre by satellite: this is for finding the beacon on the ground, or for proving one is transmitting when it should not be.")
        }
        if ((s.skipped || []).length) {
            out.push("")
            out.push("LOUD BUT NOT A BEACON:")
            s.skipped.forEach(function (x) { out.push("  at " + x.at + " s for " + x.secs + " s: " + x.why) })
        }
        return out.join("\n")
    }

    // ---- a TETRA downlink: network and control metadata, never voice
    function tetra(s) {
        s = s || ({})
        if (s.running) return "Reading " + (s.name || "the recording") + "… this one is slower than the others: the channel has to be found, resampled and match-filtered here before a decoder sees a bit, so thirty seconds of a megasample-a-second recording is tens of seconds of work."
        if (s.err) return String(s.err)
        var out = [String(s.summary || "")], g = s.signal || ({})
        if (g.bits) {
            out.push("")
            out.push("THE SIGNAL: channel " + (g.offset_hz ? (g.offset_hz / 1000).toFixed(1) + " kHz from the middle" : "centred")
                + ", " + (has(g.residual_hz) ? Math.round(g.residual_hz) + " Hz left over" : "")
                + ", symbols " + (has(g.quality) ? g.quality.toFixed(3) + " off ideal" : "?")
                + " (0 is perfect, over 0.3 means there is no TETRA here).")
        }
        if ((s.rows || []).length) {
            out.push("")
            out.push("WHAT THE DECODER MADE OF IT — timeslot/frame/multiframe:")
            s.rows.slice(0, 24).forEach(function (r) { out.push("  " + r.channel + "  TN " + r.tn + " FN " + r.fn + " MN " + r.mn + (r.detail ? "  " + r.detail : "")) })
            if (s.rows.length > 24) out.push("  … and " + (s.rows.length - 24) + " more")
        }
        if (!s.have_decoder) {
            out.push("")
            out.push("The TETRA decoder is not on this kit, so the bits were recovered but nothing interpreted them.")
        }
        out.push("")
        out.push("CHECKED: " + (s.checked || ""))
        out.push("Voice is deliberately out of scope: what is shown is network and control metadata, and the part of tetra-kit that reassembles speech into audio is not built.")
        return out.join("\n")
    }

    // ---- the trim look: the envelope as bars, the way the page draws it
    readonly property var trimBars: [" ", "▁", "▂", "▃", "▄", "▅", "▆", "▇", "█"]
    function spark(r, cols) {
        var db = (r.db || []).filter(function (v) { return v !== null && v !== undefined })
        if (!db.length) return ""
        var span = Math.max(1, r.peak - r.floor), n = Math.min(cols || 60, db.length), per = db.length / n, out = ""
        for (var i = 0; i < n; i++) {
            var m = -999
            for (var j = Math.floor(i * per); j < Math.floor((i + 1) * per); j++) m = Math.max(m, db[j])
            var q = Math.max(0, Math.min(trimBars.length - 1, Math.round((m - r.floor) / span * (trimBars.length - 1))))
            out += trimBars[q]
        }
        return out
    }
}
