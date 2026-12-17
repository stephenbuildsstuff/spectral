// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "mapview.h"

#include <QJsonObject>
#include <QMouseEvent>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPainter>
#include <QPainterPath>
#include <QWheelEvent>
#include <algorithm>
#include <cmath>

namespace {
const double Tile = 256.0;
const double MaxLat = 85.05112878;
const int MaxTiles = 100;

double worldX(double lon) { return (lon + 180.0) / 360.0; }
double worldY(double lat)
{
    const double s = std::sin(qBound(-MaxLat, lat, MaxLat) * M_PI / 180.0);
    return 0.5 - std::log((1 + s) / (1 - s)) / (4 * M_PI);
}
double latOf(double wy) { return std::atan(std::sinh(M_PI * (1 - 2 * wy))) * 180.0 / M_PI; }
}

MapView::MapView(QQuickItem *parent) : QQuickPaintedItem(parent)
{
    setOpaquePainting(true);
    setAcceptedMouseButtons(Qt::LeftButton);
    m_nam.setProxy(QNetworkProxy::NoProxy);
    connect(this, &QQuickItem::widthChanged, this, [this] { update(); });
    connect(this, &QQuickItem::heightChanged, this, [this] { update(); });
}

void MapView::setServer(const QString &hostPort)
{
    if (hostPort == m_server)
        return;
    m_server = hostPort;
    m_tiles.clear();
    m_order.clear();
    update();
    emit serverChanged();
}

void MapView::setUnit(qreal unit)
{
    unit = qBound(0.5, unit, 8.0);
    if (qFuzzyCompare(unit, m_unit))
        return;
    m_unit = unit;
    update();
    emit unitChanged();
}

void MapView::setMarks(const QJsonArray &marks)
{
    if (marks == m_marks)
        return;
    m_marks = marks;
    update();
    emit marksChanged();
}

void MapView::setTrack(const QJsonArray &track)
{
    if (track == m_track)
        return;
    m_track = track;
    emit trackChanged();
    update();
}

void MapView::setHere(const QJsonObject &here)
{
    if (here == m_here)
        return;
    m_here = here;
    emit hereChanged();
    update();
}

void MapView::setView(double lat, double lon, double zoom)
{
    m_lat = qBound(-MaxLat, lat, MaxLat);
    m_lon = lon;
    m_zoom = qBound(1.0, zoom, 18.0);
    m_placed = true;
    update();
    emit viewChanged();
}

void MapView::panTo(double lat, double lon) { setView(lat, lon, m_zoom); }

void MapView::zoomBy(double steps) { setView(m_lat, m_lon, m_zoom + steps); }

bool MapView::fit(double maxZoom)
{
    double x0 = 2, x1 = -1, y0 = 2, y1 = -1;
    for (const QJsonValue v : m_marks) {
        const QJsonObject m = v.toObject();
        if (!m.value(QLatin1String("lat")).isDouble() || !m.value(QLatin1String("lon")).isDouble())
            continue;
        const double x = worldX(m.value(QLatin1String("lon")).toDouble()), y = worldY(m.value(QLatin1String("lat")).toDouble());
        x0 = qMin(x0, x); x1 = qMax(x1, x); y0 = qMin(y0, y); y1 = qMax(y1, y);
    }
    for (const QJsonValue v : m_track) {
        const QJsonArray t = v.toArray();
        if (t.size() < 2)
            continue;
        const double x = worldX(t.at(1).toDouble()), y = worldY(t.at(0).toDouble());
        x0 = qMin(x0, x); x1 = qMax(x1, x); y0 = qMin(y0, y); y1 = qMax(y1, y);
    }
    if (x1 < x0 || width() < 20 || height() < 20)
        return false;
    // the zoom at which the marks' box, with a quarter of room around it, fills the view (to the half step)
    const double w = qMax(1e-9, (x1 - x0) * 1.5), h = qMax(1e-9, (y1 - y0) * 1.5);
    const double z = std::log2(qMin(width() / (w * Tile * m_unit), height() / (h * Tile * m_unit)));
    setView(latOf((y0 + y1) / 2), (x0 + x1) / 2 * 360.0 - 180.0, qMin(maxZoom, std::floor(z * 2) / 2));
    return true;
}

QPointF MapView::project(double lat, double lon) const
{
    const double scale = Tile * m_unit * std::pow(2.0, m_zoom);
    return QPointF(width() / 2 + (worldX(lon) - worldX(m_lon)) * scale, height() / 2 + (worldY(lat) - worldY(m_lat)) * scale);
}

// Painting happens on the render thread once the scene graph is on the GPU, and a QNetworkAccessManager belongs
// to the thread that made it: asking for a tile from the render thread created its children on the wrong thread.
// So the wanting is split in two - the paint only notes what is missing, and the asking is posted to this
// object's own thread.
// The page makes its map dark with a CSS filter on every tile:
//     invert(1) hue-rotate(180deg) brightness(.85) contrast(.9) saturate(.6)
// - the usual trick, and the reason its map reads as a dark chart with pale roads. This window used to lay a
// flat dark panel over the raw (light) tile instead, which is why the two looked nothing alike: a pale map
// under smoke against a proper dark one. The same filter is done here once per tile, as it arrives, because
// the tiles are kept; the sums are the CSS matrices multiplied out, so the result is the page's to the pixel.
//
//   out = 0.765 * M * (1 - c) + 0.05, clamped, with M = saturate(0.6) * hueRotate(180)
static QImage darken(const QImage &in)
{
    static const double M[3][3] = {{-0.2592, 1.1440,  0.1152},
                                   { 0.3408, 0.5440,  0.1152},
                                   { 0.3408, 1.1440, -0.4848}};
    QImage out = in;
    const int w = out.width(), h = out.height();
    for (int y = 0; y < h; y++) {
        QRgb *line = reinterpret_cast<QRgb *>(out.scanLine(y));
        for (int x = 0; x < w; x++) {
            const QRgb p = line[x];
            const double r = 1.0 - qRed(p) / 255.0, g = 1.0 - qGreen(p) / 255.0, b = 1.0 - qBlue(p) / 255.0;
            const auto ch = [&](int i) {
                return qBound(0, int(std::lround((0.765 * (M[i][0] * r + M[i][1] * g + M[i][2] * b) + 0.05) * 255.0)), 255);
            };
            line[x] = qRgb(ch(0), ch(1), ch(2));
        }
    }
    return out;
}

void MapView::wantTile(int z, int x, int y)
{
    const quint64 key = tileKey(z, x, y);
    {
        QMutexLocker lock(&m_lock);
        if (m_pending.contains(key) || m_server.isEmpty() || m_pending.size() > 24)
            return;
        m_pending.insert(key);
    }
    QMetaObject::invokeMethod(this, [this, z, x, y] { fetchTile(z, x, y); }, Qt::QueuedConnection);
}

void MapView::fetchTile(int z, int x, int y)
{
    const quint64 key = tileKey(z, x, y);
    if (m_server.isEmpty()) {
        QMutexLocker lock(&m_lock);
        m_pending.remove(key);
        return;
    }
    QNetworkRequest req{QUrl(QStringLiteral("http://%1/tiles/%2/%3/%4.png").arg(m_server).arg(z).arg(x).arg(y))};
    req.setTransferTimeout(15000);
    QNetworkReply *reply = m_nam.get(req);
    connect(reply, &QNetworkReply::finished, this, [this, reply, key] {
        reply->deleteLater();
        QImage img;
        if (reply->error() == QNetworkReply::NoError)
            img.loadFromData(reply->readAll());
        QMutexLocker lock(&m_lock);
        m_pending.remove(key);
        if (img.isNull())
            return;                                  // asked for again at the next paint that needs it
        m_tiles.insert(key, darken(img.convertToFormat(QImage::Format_RGB32)));
        m_order.removeAll(key);
        m_order.append(key);
        while (m_order.size() > MaxTiles)
            m_tiles.remove(m_order.takeFirst());
        lock.unlock();
        update();
    });
}

void MapView::paint(QPainter *p)
{
    const int W = qRound(width()), H = qRound(height());
    p->fillRect(0, 0, W, H, QColor(0x0b, 0x12, 0x18));
    if (W < 20 || H < 20)
        return;
    // the tiles: the whole zoom below the view's, stretched to it (and by the screen's unit, as the page's are)
    const int z = qBound(0, int(std::floor(m_zoom)), 18);
    const double n = std::pow(2.0, z), size = Tile * m_unit * std::pow(2.0, m_zoom - z);
    const double cx = worldX(m_lon) * n, cy = worldY(m_lat) * n;      // the centre, in tiles
    const int tx0 = int(std::floor(cx - W / 2.0 / size)), tx1 = int(std::floor(cx + W / 2.0 / size));
    const int ty0 = int(std::floor(cy - H / 2.0 / size)), ty1 = int(std::floor(cy + H / 2.0 / size));
    p->setRenderHint(QPainter::SmoothPixmapTransform, true);
    for (int ty = ty0; ty <= ty1; ty++) {
        if (ty < 0 || ty >= int(n))
            continue;
        for (int tx = tx0; tx <= tx1; tx++) {
            const int wx = ((tx % int(n)) + int(n)) % int(n);
            const QRectF at(std::round(W / 2.0 + (tx - cx) * size), std::round(H / 2.0 + (ty - cy) * size), std::ceil(size), std::ceil(size));
            QImage tile;
            {
                QMutexLocker lock(&m_lock);
                const auto it = m_tiles.constFind(tileKey(z, wx, ty));
                if (it != m_tiles.constEnd())
                    tile = *it;
            }
            if (!tile.isNull())
                p->drawImage(at, tile);
            else
                wantTile(z, wx, ty);
        }
    }
    p->setRenderHint(QPainter::SmoothPixmapTransform, false);
    p->fillRect(0, 0, W, H, QColor(2, 6, 12, 28));        // a breath of the house's night over it, as the page has

    p->setRenderHint(QPainter::Antialiasing, true);
    if (m_track.size() > 1) {                             // the way walked, under everything else
        QPolygonF line;
        for (const QJsonValue v : m_track) {
            const QJsonArray t = v.toArray();
            if (t.size() >= 2)
                line << project(t.at(0).toDouble(), t.at(1).toDouble());
        }
        p->setPen(QPen(QColor(0xff, 0xb2, 0x1e, 204), 2 * m_unit));
        p->setBrush(Qt::NoBrush);
        p->drawPolyline(line);
    }
    if (m_here.contains(QLatin1String("lat"))) {          // where the kit is now: a ring, so what is unwalked shows
        const QPointF at = project(m_here.value(QLatin1String("lat")).toDouble(), m_here.value(QLatin1String("lon")).toDouble());
        p->setPen(QPen(QColor(0xff, 0xff, 0xff), 2 * m_unit));
        p->setBrush(Qt::NoBrush);
        p->drawEllipse(at, 6 * m_unit, 6 * m_unit);
    }

    // the marks, the chosen one last so it is on top
    QFont font(QStringLiteral("DejaVu Sans Mono"));
    font.setPixelSize(qRound(12 * m_unit));
    p->setFont(font);
    const QFontMetricsF fm(font);
    p->setRenderHint(QPainter::Antialiasing, true);
    QList<QJsonObject> marks;
    for (const QJsonValue v : m_marks)
        marks.append(v.toObject());
    std::stable_sort(marks.begin(), marks.end(), [](const QJsonObject &a, const QJsonObject &b) {
        return !a.value(QLatin1String("sel")).toBool() && b.value(QLatin1String("sel")).toBool();
    });
    for (const QJsonObject &m : marks) {
        if (!m.value(QLatin1String("lat")).isDouble() || !m.value(QLatin1String("lon")).isDouble())
            continue;
        const QPointF at = project(m.value(QLatin1String("lat")).toDouble(), m.value(QLatin1String("lon")).toDouble());
        if (at.x() < -40 || at.y() < -40 || at.x() > W + 40 || at.y() > H + 40)
            continue;
        const QString shape = m.value(QLatin1String("shape")).toString();
        const QColor colour(m.value(QLatin1String("color")).toString(QStringLiteral("#dddddd")));
        const bool sel = m.value(QLatin1String("sel")).toBool();
        const double u = m_unit;
        p->save();
        p->translate(at);
        if (sel) {
            p->setPen(QPen(QColor(0xff, 0xb6, 0x42), 2 * u));
            p->setBrush(Qt::NoBrush);
            p->drawEllipse(QPointF(0, 0), 15 * u, 15 * u);
        }
        p->setPen(QPen(Qt::black, 0.9 * u));
        p->setBrush(colour);
        if (shape == QLatin1String("plane")) {
            p->rotate(m.value(QLatin1String("rot")).toDouble());
            static const double pts[][2] = {{0, -11}, {2.2, -3}, {11, 2.5}, {11, 4.6}, {2.2, 2.2}, {1.6, 8}, {4.6, 10.2}, {4.6, 11.5}, {0, 10.4},
                                            {-4.6, 11.5}, {-4.6, 10.2}, {-1.6, 8}, {-2.2, 2.2}, {-11, 4.6}, {-11, 2.5}, {-2.2, -3}};
            QPolygonF poly;
            for (const auto &q : pts)
                poly << QPointF(q[0] * u, q[1] * u);
            p->drawPolygon(poly);
        } else if (shape == QLatin1String("ship")) {
            p->rotate(m.value(QLatin1String("rot")).toDouble());
            p->drawPolygon(QPolygonF() << QPointF(0, -10 * u) << QPointF(5 * u, 6 * u) << QPointF(0, 3 * u) << QPointF(-5 * u, 6 * u));
        } else if (shape == QLatin1String("square")) {
            p->drawRect(QRectF(-5 * u, -5 * u, 10 * u, 10 * u));
        } else if (shape == QLatin1String("diamond")) {
            p->drawPolygon(QPolygonF() << QPointF(0, -7 * u) << QPointF(7 * u, 0) << QPointF(0, 7 * u) << QPointF(-7 * u, 0));
        } else {
            p->drawEllipse(QPointF(0, 0), 5 * u, 5 * u);
        }
        p->restore();
        const QString label = m.value(QLatin1String("label")).toString();
        if (!label.isEmpty()) {
            const QRectF box(at.x() + 14 * u, at.y() - fm.height() / 2, fm.horizontalAdvance(label) + 8 * u, fm.height());
            p->fillRect(box, QColor(2, 4, 10, 204));
            p->setPen(sel ? QColor(0xff, 0xb6, 0x42) : QColor(0x68, 0xff, 0xe0));
            p->drawText(QPointF(box.x() + 4 * u, box.y() + fm.ascent()), label);
        }
    }
    p->setRenderHint(QPainter::Antialiasing, false);

    // whose map it is: always shown
    QFont small(QStringLiteral("DejaVu Sans"));
    small.setPixelSize(qRound(10 * m_unit));
    p->setFont(small);
    const QString credit = QStringLiteral("© OpenStreetMap contributors");
    const QFontMetricsF sm(small);
    const QRectF cbox(W - sm.horizontalAdvance(credit) - 8 * m_unit, H - sm.height() - 2 * m_unit, sm.horizontalAdvance(credit) + 8 * m_unit, sm.height() + 2 * m_unit);
    p->fillRect(cbox, QColor(2, 4, 10, 190));
    p->setPen(QColor(0xb0, 0xc4, 0xcc));
    p->drawText(QPointF(cbox.x() + 4 * m_unit, cbox.y() + sm.ascent() + m_unit), credit);
}

void MapView::mousePressEvent(QMouseEvent *event)
{
    m_press = m_last = event->position();
    m_dragged = false;
}

void MapView::mouseMoveEvent(QMouseEvent *event)
{
    const QPointF d = event->position() - m_last;
    if (!m_dragged && (event->position() - m_press).manhattanLength() < 8)
        return;
    m_dragged = true;
    m_last = event->position();
    const double scale = Tile * m_unit * std::pow(2.0, m_zoom);
    setView(latOf(qBound(0.0, worldY(m_lat) - d.y() / scale, 1.0)), (worldX(m_lon) - d.x() / scale) * 360.0 - 180.0, m_zoom);
}

void MapView::mouseReleaseEvent(QMouseEvent *event)
{
    if (m_dragged)
        return;
    QString best;
    double near = 22 * m_unit;
    for (const QJsonValue v : m_marks) {
        const QJsonObject m = v.toObject();
        const QPointF at = project(m.value(QLatin1String("lat")).toDouble(), m.value(QLatin1String("lon")).toDouble());
        const double d = std::hypot(at.x() - event->position().x(), at.y() - event->position().y());
        if (d < near) {
            near = d;
            best = m.value(QLatin1String("key")).toString();
        }
    }
    if (!best.isEmpty())
        emit picked(best);
}

void MapView::wheelEvent(QWheelEvent *event)
{
    if (event->angleDelta().y() != 0)
        zoomBy(event->angleDelta().y() > 0 ? 0.5 : -0.5);
}
