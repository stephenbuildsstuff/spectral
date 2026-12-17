// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "dump.h"

#include <QColor>
#include <QFile>
#include <QFont>
#include <QJSValue>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMetaObject>
#include <QQuickItem>
#include <QQuickWindow>
#include <QVariant>
#include <algorithm>
#include <cmath>

namespace {

// QQuickText, Radar_QMLTYPE_31 and the like, said the way the QML says them.
QString kind(const QObject *o)
{
    QString n = QString::fromLatin1(o->metaObject()->className());
    const int cut = n.indexOf(QLatin1String("_QML"));
    if (cut > 0)
        n.truncate(cut);
    if (n.startsWith(QLatin1String("QQuick")))
        n = n.mid(6);
    return n;
}

int whole(double v)                             // the window draws on whole pixels; so does the audit
{
    return int(std::floor(v + 0.5));
}

// A colour the audit can compare: "#rrggbb", or the word for one that paints nothing at all. Alpha is dropped
// rather than mixed, because what the audit wants to know is which panel a piece of text is sitting on.
QString colour(const QVariant &v)
{
    const QColor c = v.value<QColor>();
    if (!c.isValid() || c.alpha() == 0)
        return QStringLiteral("transparent");
    return c.name(QColor::HexRgb);
}

// A Rectangle painted with a gradient keeps its `color` at Qt's default, which is white. Reporting that would
// tell the audit every panel in the window is white and fail every card on contrast, so the gradient is found
// instead (in Qt 6 the property is a QJSValue holding either a Gradient object or one of Qt's presets) and its
// stops - the Gradient's own children, each with a colour - are averaged. The panels here run between two
// shades a step apart, so the average is the panel, and nothing in the theme turns on the difference.
QObject *gradientOf(QQuickItem *item)
{
    const QVariant v = item->property("gradient");
    if (!v.isValid())
        return nullptr;
    if (v.canConvert<QJSValue>()) {
        const QJSValue j = v.value<QJSValue>();
        return j.isUndefined() || j.isNull() ? nullptr : j.toQObject();
    }
    return v.value<QObject *>();
}

QString gradientColour(QObject *g)
{
    int n = 0, r = 0, b = 0, gr = 0;
    for (const QObject *stop : g->children()) {
        const QColor c = stop->property("color").value<QColor>();
        if (!c.isValid() || c.alpha() == 0)
            continue;
        r += c.red();
        gr += c.green();
        b += c.blue();
        ++n;
    }
    return n ? QColor(r / n, gr / n, b / n).name(QColor::HexRgb) : QString();
}

bool scrollable(const QQuickItem *i)
{
    // By what it can do rather than what it is: a Flickable, a ListView, a GridView and anything built on one
    // all carry these two, and a QML scroller of our own would as well.
    return i->property("contentY").isValid() && i->property("flicking").isValid();
}

void walk(QQuickItem *item, QQuickItem *root, QJsonArray &out, bool scrolls)
{
    if (!item->isVisible() || item->opacity() <= 0.001)
        return;                                 // nothing under an item that is not shown is shown either

    const QVariant text = item->property("text");
    const bool isText = text.isValid() && text.canConvert<QString>() && item->property("font").isValid();
    const double w = item->width(), h = item->height();

    if (isText || (w > 0 && h > 0)) {
        const QPointF p = item->mapToItem(root, QPointF(0, 0));
        QJsonObject o{{QStringLiteral("class"), kind(item)},
                      {QStringLiteral("x"), whole(p.x())},
                      {QStringLiteral("y"), whole(p.y())},
                      {QStringLiteral("w"), whole(w)},
                      {QStringLiteral("h"), whole(h)}};
        if (scrolls)
            o.insert(QStringLiteral("scrolls"), true);
        if (isText) {
            o.insert(QStringLiteral("text"), text.toString());
            o.insert(QStringLiteral("px"), item->property("font").value<QFont>().pixelSize());
            o.insert(QStringLiteral("ink"), colour(item->property("color")));
            o.insert(QStringLiteral("elide"), item->property("elide").toInt());
            o.insert(QStringLiteral("iw"), whole(item->implicitWidth()));
            if (item->property("truncated").toBool())
                o.insert(QStringLiteral("truncated"), true);
        } else if (QObject *g = gradientOf(item)) {
            const QString c = gradientColour(g);
            if (!c.isEmpty())
                o.insert(QStringLiteral("fill"), c);
        } else if (item->property("color").isValid()) {
            o.insert(QStringLiteral("fill"), colour(item->property("color")));
        }
        out.append(o);
    }

    QList<QQuickItem *> kids = item->childItems();
    std::stable_sort(kids.begin(), kids.end(),
                     [](const QQuickItem *a, const QQuickItem *b) { return a->z() < b->z(); });
    const bool inside = scrolls || scrollable(item);
    for (QQuickItem *k : kids)
        walk(k, root, out, inside);
}

} // namespace

bool dumpWindow(QQuickWindow *window, const QString &path)
{
    if (!window || !window->contentItem())
        return false;

    QJsonArray items;
    QQuickItem *root = window->contentItem();
    // The window's own colour first: it is painted under every item and is not an item itself, so without it
    // the audit can find nothing behind text that sits straight on the background.
    items.append(QJsonObject{{QStringLiteral("class"), QStringLiteral("Window")},
                             {QStringLiteral("x"), 0},
                             {QStringLiteral("y"), 0},
                             {QStringLiteral("w"), window->width()},
                             {QStringLiteral("h"), window->height()},
                             {QStringLiteral("fill"), colour(QVariant::fromValue(window->color()))}});
    walk(root, root, items, false);

    QJsonObject doc{{QStringLiteral("w"), window->width()},
                    {QStringLiteral("h"), window->height()},
                    {QStringLiteral("items"), items}};

    QFile f(path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate))
        return false;
    const bool ok = f.write(QJsonDocument(doc).toJson(QJsonDocument::Compact)) > 0;
    f.close();
    return ok;
}
