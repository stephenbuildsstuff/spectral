// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once

// The radar's Sound option: the three sounds the page made with Web Audio, made here instead.
//   beep()   a tracker in range  - 1200 Hz, 50 ms; the caller sets how often, by how near the tag is
//   ping()   something moving    - a chirp falling 1500 -> 650 Hz
//   flock()  a HIGH Flock match  - two falling tones, twice
// The waveforms are rendered once at startup and written to ALSA from a thread of its own, so a beep never
// stalls the window. Without a sound device (a test build, a headless kit) every call is simply silent.
//
// Where the sound goes on the kit, because it is not obvious: the kit has no ALSA-to-PipeWire bridge installed
// (no libasound2-plugins, no pipewire-alsa), so ALSA's "default" is a plug straight onto card 0, the bcm2835
// headphone out, which has 8 hardware substreams and mixes them itself. That means the beep does NOT pass
// through PipeWire - so PipeWire's monitor cannot hear it, and a recording made there will look like silence
// even while the speaker is sounding. To check it, watch /proc/asound/card0/pcm0p/sub*/status instead: a beep
// shows as PREPARED -> DRAINING with appl_ptr 2400, which is its 50 ms at 48 kHz.
//
// Difference from the page, said plainly: the browser could overlap two sounds; here one plays at a time and a
// sound asked for while another is playing is dropped rather than queued, so the beeping never runs late.

#include <QObject>
#include <QThread>

class Beeper : public QObject
{
    Q_OBJECT
public:
    explicit Beeper(QObject *parent = nullptr);
    ~Beeper() override;

    Q_INVOKABLE void setEnabled(bool on);   // off gives the sound device back
    Q_INVOKABLE void beep();
    Q_INVOKABLE void ping();
    Q_INVOKABLE void flock();

private:
    void fire(int which);

    class Worker;
    QThread m_thread;
    Worker *m_worker = nullptr;
    bool m_on = false;
};
