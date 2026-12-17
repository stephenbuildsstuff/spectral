// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "pad.h"

#include <QEvent>
#include <QKeyEvent>

namespace {
const quint32 SunProps = 0x1005FF70;    // the Y key's X keysym: Qt has no name for it
}

bool Pad::eventFilter(QObject *watched, QEvent *event)
{
    if (event->type() == QEvent::KeyRelease) {
        auto *r = static_cast<QKeyEvent *>(event);
        if (!r->isAutoRepeat()) {
            const int k = r->key();
            if (k == Qt::Key_Return || k == Qt::Key_Enter || k == Qt::Key_Open || k == Qt::Key_Space)
                emit released(QStringLiteral("a"));
        }
        return QObject::eventFilter(watched, event);
    }
    if (event->type() != QEvent::KeyPress)
        return QObject::eventFilter(watched, event);
    auto *e = static_cast<QKeyEvent *>(event);
    const bool repeat = e->isAutoRepeat();
    if (e->modifiers() & (Qt::ControlModifier | Qt::AltModifier | Qt::MetaModifier))
        return QObject::eventFilter(watched, event);       // the window manager's and the desktop's own keys
    if (e->key() == Qt::Key_Backtab) {                     // Shift+Tab
        emit key(QStringLiteral("tab"), QStringLiteral("back"));
        return true;
    }
    QString name;
    switch (e->key()) {
    case Qt::Key_Up: name = QStringLiteral("up"); break;
    case Qt::Key_Down: name = QStringLiteral("down"); break;
    case Qt::Key_Left: name = QStringLiteral("left"); break;
    case Qt::Key_Right: name = QStringLiteral("right"); break;
    case Qt::Key_Return: case Qt::Key_Enter: case Qt::Key_Open: name = QStringLiteral("a"); break;
    case Qt::Key_Escape: case Qt::Key_Cancel: name = QStringLiteral("b"); break;
    case Qt::Key_Backspace: name = QStringLiteral("back"); break;
    case Qt::Key_Tab: name = QStringLiteral("tab"); break;
    case Qt::Key_PageUp: name = QStringLiteral("pgup"); break;
    case Qt::Key_PageDown: name = QStringLiteral("pgdn"); break;
    case Qt::Key_F10: name = QStringLiteral("y"); break;
    default: break;
    }
    if (name.isEmpty() && e->nativeVirtualKey() == SunProps)
        name = QStringLiteral("y");
    if (name.isEmpty() && e->text() == QStringLiteral(" ")) {      // the space bar presses, and is a space where text is typed
        emit key(QStringLiteral("a"), QStringLiteral(" "), repeat);
        return true;
    }
    if (name.isEmpty()) {
        const QString t = e->text();
        if (t.isEmpty() || !t.at(0).isPrint())
            return QObject::eventFilter(watched, event);
        name = QStringLiteral("text");
        emit key(name, t, repeat);
        return true;
    }
    emit key(name, QString(), repeat);
    return true;
}
