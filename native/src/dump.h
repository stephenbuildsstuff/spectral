// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once

// What the window says about itself when the run script reaches `dump FILE`: every visible item, in the order
// they are painted, with where each one sits in the window and - for text - its size, colour and whether it was
// cut off. tools/audit.py reads that and applies the quality rules to it, so a bad size or a grey on grey is
// found by the machine rather than by eye in a screenshot.
//
// Paint order matters and is the reason this walks the tree the way it does: the audit works out what is
// behind a piece of text by looking back through the list for the last filled thing big enough to hold it.
// Qt paints a parent, then its children in z order, so that is the order written here.

#include <QString>

class QQuickWindow;

bool dumpWindow(QQuickWindow *window, const QString &path);
