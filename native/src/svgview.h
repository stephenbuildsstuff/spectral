// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QPainter>
#include <QQuickPaintedItem>
#include <QSvgRenderer>

// A picture the server hands over as SVG text (a QR code): drawn as large as fits, on white, so a phone can read it.
class SvgView : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QString svg MEMBER m_svg NOTIFY svgChanged)

public:
    explicit SvgView(QQuickItem *parent = nullptr) : QQuickPaintedItem(parent) { connect(this, &SvgView::svgChanged, this, [this] { update(); }); }
    void paint(QPainter *g) override
    {
        if (m_svg.isEmpty())
            return;
        QSvgRenderer r(m_svg.toUtf8());
        if (!r.isValid())
            return;
        const double side = std::min(width(), height());
        const QRectF box((width() - side) / 2, (height() - side) / 2, side, side);
        g->fillRect(box, Qt::white);
        r.render(g, box.adjusted(side * 0.04, side * 0.04, -side * 0.04, -side * 0.04));
    }

signals:
    void svgChanged();

private:
    QString m_svg;
};
