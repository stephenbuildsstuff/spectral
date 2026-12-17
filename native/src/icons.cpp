// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "icons.h"

#include <QHash>
#include <QPainter>
#include <QRegularExpression>
#include <QSvgRenderer>

namespace {
const QHash<QString, const char *> &icons()
{
    static const QHash<QString, const char *> table = {
        {QStringLiteral("listen"), R"(<path d="M4 9v6h4l5 4V5L8 9H4z M16 8a5 5 0 0 1 0 8 M19 5a9 9 0 0 1 0 14"/>)"},
        {QStringLiteral("ham"), R"(<rect x="6" y="9" width="12" height="13" rx="1.5"/><path d="M9 13h6 M9 16.5h6"/><circle cx="12" cy="20" r="1.2"/><path d="M12 9V5 M12 5l-2.5-3 M12 5l2.5-3"/>)"},
        {QStringLiteral("scan"), R"(<path d="M2 18h20 M4 18v-5 M7 18V8 M10 18v-3 M13 18V5 M16 18v-7 M19 18v-4"/>)"},
        {QStringLiteral("radar"), R"(<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12L19 6"/><circle cx="16" cy="9" r="1.2"/>)"},
        {QStringLiteral("police"), R"(<path d="M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z"/>)"},
        {QStringLiteral("adsb"), R"(<path d="M2 14l9-3V5a1.5 1.5 0 0 1 3 0v6l8 3v2l-8-2v4l2 2v1l-3.5-1L9 21v-1l2-2v-4l-9 2z"/>)"},
        {QStringLiteral("ais"), R"(<path d="M2 15h20l-3 5H5z M6 15v-4h12v4 M9 11V7h6v4 M12 7V3"/>)"},
        {QStringLiteral("sat"), R"(<rect x="9" y="9" width="6" height="6" rx="1"/><path d="M3 4l4 4 M7 4l-4 4 M17 16l4 4 M21 16l-4 4 M9 9L6 6 M15 15l3 3 M4 20a8 8 0 0 0 7-3"/>)"},
        {QStringLiteral("sensors"), R"(<path d="M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0z"/>)"},
        {QStringLiteral("remotes"), R"(<rect x="4" y="8" width="9" height="13" rx="2"/><circle cx="8.5" cy="12" r="1.4"/><path d="M16 10a5 5 0 0 1 0 6M19 7.5a9 9 0 0 1 0 11"/>)"},
        {QStringLiteral("files"), R"(<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M8 13h8M8 16h5"/>)"},
        {QStringLiteral("aprs"), R"(<path d="M12 22s7-7 7-12a7 7 0 0 0-14 0c0 5 7 12 7 12z"/><circle cx="12" cy="10" r="2.5"/>)"},
        {QStringLiteral("mesh"), R"(<circle cx="5" cy="6" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M7 6h10 M6 8l5 8 M18 8l-5 8"/>)"},
        {QStringLiteral("wifi"), R"(<path d="M2 9a15 15 0 0 1 20 0 M5 12.5a10 10 0 0 1 14 0 M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r="1"/>)"},
        {QStringLiteral("index"), R"(<path d="M4 4h9a2 2 0 0 1 2 2v3"/><path d="M4 4v16a2 2 0 0 0 2 2h7"/><path d="M7 8h7M7 11.5h7M7 15h4"/><circle cx="17" cy="16" r="3.4"/><path d="M19.5 18.5L22 21"/>)"},
        {QStringLiteral("net"), R"(<rect x="9" y="2" width="6" height="5" rx="1"/><rect x="2" y="17" width="6" height="5" rx="1"/><rect x="9" y="17" width="6" height="5" rx="1"/><rect x="16" y="17" width="6" height="5" rx="1"/><path d="M12 7v5 M5 17v-5h14v5 M12 12v5"/>)"},
    };
    return table;
}
}

QImage IconProvider::requestImage(const QString &id, QSize *size, const QSize &requestedSize)
{
    const QString name = id.section(QLatin1Char('/'), 0, 0);
    QString colour = id.section(QLatin1Char('/'), 1, 1);
    static const QRegularExpression hex(QStringLiteral("^[0-9a-fA-F]{6}$"));
    if (!hex.match(colour).hasMatch())
        colour = QStringLiteral("68ffe0");
    const int side = qBound(8, requestedSize.isValid() ? qMax(requestedSize.width(), requestedSize.height()) : 48, 512);
    QImage img(side, side, QImage::Format_ARGB32_Premultiplied);
    img.fill(Qt::transparent);
    if (size)
        *size = img.size();
    const char *body = icons().value(name, nullptr);
    if (!body)
        return img;
    const QByteArray svg = QByteArrayLiteral("<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 24 24\" fill=\"none\" "
                                             "stroke-width=\"1.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\" stroke=\"#")
                           + colour.toLatin1() + QByteArrayLiteral("\">") + QByteArray(body) + QByteArrayLiteral("</svg>");
    QSvgRenderer renderer(svg);
    QPainter p(&img);
    p.setRenderHint(QPainter::Antialiasing);
    renderer.render(&p, QRectF(0, 0, side, side));
    return img;
}
