// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QObject>
#include <QString>

// The kit's keypad and a keyboard, as the names the screens use: up down left right, a (open; its text is " " for the
// space bar), b (back), y (stop the radio), back (Backspace), tab, pgup, pgdn, and text for anything typed.
// `repeat` is true for the presses a held key makes after the first. Ham radio's push-to-talk needs both that and
// the release: the key is down exactly while A is held.
// On the uConsole A is XF86Open, B is Cancel and Y is SunProps; Enter, Escape and F10 do the same on a keyboard.
class Pad : public QObject
{
    Q_OBJECT
public:
    using QObject::QObject;
    bool eventFilter(QObject *watched, QEvent *event) override;

signals:
    void key(const QString &name, const QString &text, bool repeat = false);
    void released(const QString &name);          // a key let go (not the releases a held key's repeats make)
};
