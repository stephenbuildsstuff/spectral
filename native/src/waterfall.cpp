// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "waterfall.h"

#include <QDateTime>
#include <QElapsedTimer>
#include <QFontMetricsF>
#include <QMouseEvent>
#include <QPainter>
#include <QQuickWindow>
#include <QScreen>
#include <QSet>
#include <QWheelEvent>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace {
const QRgb Blank = qRgb(1, 3, 3);

struct Stop { double t; int r, g, b; };
const Stop Spectral[] = {{0, 2, 5, 4}, {0.1, 4, 14, 11}, {0.22, 9, 38, 27}, {0.36, 17, 92, 58}, {0.5, 31, 174, 104},
                         {0.66, 61, 255, 154}, {0.8, 255, 178, 30}, {0.92, 255, 92, 60}, {1, 255, 242, 222}};
const int SpectralStops = int(sizeof(Spectral) / sizeof(Spectral[0]));
// the web page's other waterfall ramps, so the two windows can look the same
const Stop Classic[] = {{0, 0, 0, 0}, {0.25, 0, 0, 140}, {0.5, 0, 160, 160}, {0.7, 220, 220, 0}, {0.86, 230, 80, 0}, {1, 255, 255, 255}};
const int ClassicStops = int(sizeof(Classic) / sizeof(Classic[0]));
const Stop Grey[] = {{0, 0, 0, 0}, {0.5, 120, 120, 120}, {1, 255, 255, 255}};
const int GreyStops = int(sizeof(Grey) / sizeof(Grey[0]));
const Stop Amber[] = {{0, 6, 3, 0}, {0.3, 60, 22, 0}, {0.6, 180, 90, 0}, {0.85, 255, 180, 40}, {1, 255, 246, 214}};
const int AmberStops = int(sizeof(Amber) / sizeof(Amber[0]));
const Stop Ice[] = {{0, 2, 4, 10}, {0.3, 10, 40, 90}, {0.6, 40, 130, 200}, {0.85, 140, 215, 245}, {1, 255, 255, 255}};
const int IceStops = int(sizeof(Ice) / sizeof(Ice[0]));

quint16 to565(QRgb c)
{
    return quint16(((qRed(c) & 0xf8) << 8) | ((qGreen(c) & 0xfc) << 3) | (qBlue(c) >> 3));
}

QString trimmed(double v, int decimals)             // 12.50 -> "12.5", 3.00 -> "3"
{
    QString s = QString::number(v, 'f', decimals);
    if (s.contains(QLatin1Char('.'))) {
        while (s.endsWith(QLatin1Char('0')))
            s.chop(1);
        if (s.endsWith(QLatin1Char('.')))
            s.chop(1);
    }
    return s;
}

QString hzText(double hz)
{
    if (hz < 1000)
        return QString::number(qRound(hz)) + QStringLiteral(" Hz");
    if (hz < 1e6)
        return trimmed(hz / 1000, 2) + QStringLiteral(" kHz");
    return trimmed(hz / 1e6, 3) + QStringLiteral(" MHz");
}

QString mhzText(double hz)                          // MHz with 3 to 6 decimals: 462.5625, 101.100
{
    QString s = QString::number(hz / 1e6, 'f', 6);
    while (s.endsWith(QLatin1Char('0')) && s.size() - s.indexOf(QLatin1Char('.')) > 4)
        s.chop(1);
    return s;
}
}

Waterfall::Waterfall(QQuickItem *parent) : QQuickPaintedItem(parent)
{
    setOpaquePainting(true);
    m_timing = qEnvironmentVariableIsSet("SPECTRAL_NATIVE_TIMING");
    setAcceptedMouseButtons(Qt::LeftButton);
    connect(this, &QQuickItem::widthChanged, this, [this] { update(); });
    connect(this, &QQuickItem::heightChanged, this, [this] { update(); });
}

void Waterfall::setHub(QObject *hub)
{
    if (hub == m_hub)
        return;
    if (m_hub)
        disconnect(m_hub, nullptr, this, nullptr);
    m_hub = hub;
    if (m_hub)
        connect(m_hub, SIGNAL(spectrumRow(QJsonObject)), this, SLOT(onRow(QJsonObject)));
    emit hubChanged();
}

void Waterfall::setListen(const QJsonObject &listen)
{
    const QJsonObject set = listen.value(QLatin1String("set")).toObject();
    const QString lutKey = QString::number(set.value(QLatin1String("wfmin")).toDouble(0)) + QLatin1Char('|')
                           + QString::number(set.value(QLatin1String("wfmax")).toDouble(40));
    // only what the drawing uses: the state arrives every second, the picture need not be redrawn for its clock
    const auto sig = [](const QJsonObject &o) {
        return QJsonArray{o.value(QLatin1String("sql")), o.value(QLatin1String("step")), o.value(QLatin1String("i")),
                          o.value(QLatin1String("g")), o.value(QLatin1String("locked"))};
    };
    const bool redraw = sig(listen) != sig(m_listen);
    m_listen = listen;
    if (lutKey != m_lutKey) {
        m_lutKey = lutKey;
        makeLut();
        repaintRows();
        update();
    } else if (redraw) {
        update();
    }
    emit listenChanged();
}

void Waterfall::setUnit(qreal unit)
{
    unit = qBound(0.5, unit, 8.0);
    if (qFuzzyCompare(unit, m_unit))
        return;
    m_unit = unit;
    update();
    emit unitChanged();
}

void Waterfall::setChannels(const QJsonArray &channels)
{
    if (channels == m_channels)
        return;
    m_channels = channels;
    m_channelsGen++;
    update();
    emit channelsChanged();
}

void Waterfall::clear()
{
    m_rows.clear();
    m_last = QJsonObject();
    m_viewKey.clear();
    if (!m_ring.isNull())
        m_ring.fill(QColor(Blank));
    update();
    emit rowChanged();
}

void Waterfall::setRamp(const QString &name)
{
    if (name == m_ramp)
        return;
    m_ramp = name;
    makeLut();
    update();
    emit rampChanged();
}

void Waterfall::makeLut()                           // a row's byte -> colour: wfmin..wfmax dB over the noise floor
{
    const QJsonObject set = m_listen.value(QLatin1String("set")).toObject();
    const double lo = set.value(QLatin1String("wfmin")).toDouble(0), hi = set.value(QLatin1String("wfmax")).toDouble(40);
    const double span = qMax(1.0, hi - lo);
    m_lut32.resize(256);
    m_lut16.resize(256);
    for (int q = 0; q < 256; q++) {
        const double t = qBound(0.0, (q / 4.0 - 10 - lo) / span, 1.0);
        int i = 0;
        const Stop *ramp = Spectral;
        int stops = SpectralStops;
        if (m_ramp == QLatin1String("classic")) { ramp = Classic; stops = ClassicStops; }
        else if (m_ramp == QLatin1String("grey")) { ramp = Grey; stops = GreyStops; }
        else if (m_ramp == QLatin1String("amber")) { ramp = Amber; stops = AmberStops; }
        else if (m_ramp == QLatin1String("ice")) { ramp = Ice; stops = IceStops; }
        while (i < stops - 2 && t > ramp[i + 1].t)
            i++;
        const Stop &a = ramp[i], &b = ramp[i + 1];
        const double u = qBound(0.0, (t - a.t) / (b.t - a.t), 1.0);
        const QRgb c = qRgb(int(a.r + (b.r - a.r) * u), int(a.g + (b.g - a.g) * u), int(a.b + (b.b - a.b) * u));
        m_lut32[q] = c;
        m_lut16[q] = to565(c);
    }
}

bool Waterfall::ensureSize()
{
    // The window is not scaled by Qt (see main.cpp): the item's size is in screen pixels already, and the sizes
    // of what is drawn (type, ticks, line widths) follow the screens' own unit.
    const qreal dpr = m_unit;
    const int W = qRound(width()), H = qRound(height());
    if (W < 50 || H < 50)
        return false;
    if (W == m_W && H == m_H && dpr == m_dpr && !m_ring.isNull())
        return true;
    m_W = W;
    m_H = H;
    m_dpr = dpr;
    m_sh = qRound(qMax(40 * dpr, H * 0.4));
    m_ah = qRound(14 * dpr);
    m_wh = qMax(1, H - m_sh - m_ah);
    // on a 16-bit screen (the kit's) the ring is kept in the screen's own format: nothing to convert per frame
    const bool deep16 = window() && window()->screen() && window()->screen()->depth() == 16;
    m_ring = QImage(W, m_wh, deep16 ? QImage::Format_RGB16 : QImage::Format_RGB32);
    m_ring.fill(QColor(Blank));
    m_maps.clear();
    if (m_lut32.isEmpty())
        makeLut();
    while (m_rows.size() > m_wh)
        m_rows.removeLast();
    repaintRows();
    return true;
}

const QVector<qint16> &Waterfall::columns(const Row &row)   // per pixel column: the first and last value it covers
{
    const QString key = QString::number(row.lo, 'f', 0) + QLatin1Char('|') + QString::number(row.bin, 'f', 3) + QLatin1Char('|')
                        + QString::number(row.n) + QLatin1Char('|') + QString::number(m_vlo, 'f', 0) + QLatin1Char('|')
                        + QString::number(m_vhi, 'f', 0);
    auto it = m_maps.constFind(key);
    if (it != m_maps.constEnd())
        return *it;
    if (m_maps.size() > 60)
        m_maps.clear();
    QVector<qint16> m(2 * m_W);
    const double hpp = (m_vhi - m_vlo) / m_W;
    for (int x = 0; x < m_W; x++) {
        const double a = (m_vlo + x * hpp - row.lo) / row.bin, b = a + hpp / row.bin;
        int k0 = int(std::ceil(a - 0.5)), k1 = int(std::ceil(b - 0.5)) - 1;
        if (k1 < k0)
            k0 = k1 = int(std::floor((a + b) / 2 + 0.5));
        if (k1 < 0 || k0 > row.n - 1) {
            m[2 * x] = m[2 * x + 1] = -1;
            continue;
        }
        m[2 * x] = qint16(qMax(0, k0));
        m[2 * x + 1] = qint16(qMin(row.n - 1, k1));
    }
    return *m_maps.insert(key, m);
}

void Waterfall::rowPixels(const Row &row, int y)
{
    const QVector<qint16> &m = columns(row);
    const uchar *d = reinterpret_cast<const uchar *>(row.d.constData());
    const bool deep16 = m_ring.format() == QImage::Format_RGB16;
    quint16 *p16 = deep16 ? reinterpret_cast<quint16 *>(m_ring.scanLine(y)) : nullptr;
    quint32 *p32 = deep16 ? nullptr : reinterpret_cast<quint32 *>(m_ring.scanLine(y));
    const quint16 blank16 = to565(Blank);
    for (int x = 0; x < m_W; x++) {
        const int k0 = m[2 * x];
        if (k0 < 0) {
            if (deep16) p16[x] = blank16; else p32[x] = Blank;
            continue;
        }
        uchar q = d[k0];
        for (int k = k0 + 1, k1 = m[2 * x + 1]; k <= k1; k++)
            if (d[k] > q)
                q = d[k];
        if (deep16) p16[x] = m_lut16[q]; else p32[x] = m_lut32[q];
    }
}

// The newest row as a line with the area under it shaded. Qt's painter needs 40 ms for a thousand-point antialiased
// line with a glow on a 16-bit screen; written straight into the pixels it is a fraction of a millisecond. Each
// column is a vertical run from where the line enters it to where it leaves, softened at both ends, with a faint
// wider run around it (the glow) and the gradient below.
void Waterfall::drawTrace(const Row &row, double yTop, double yBot)
{
    const int W = m_W, sh = m_sh;
    if (m_trace.width() != W || m_trace.height() != sh)
        m_trace = QImage(W, sh, QImage::Format_ARGB32_Premultiplied);
    const QVector<qint16> &m = columns(row);
    const uchar *d = reinterpret_cast<const uchar *>(row.d.constData());
    QVector<float> ys(W);
    float top = float(yBot);
    for (int x = 0; x < W; x++) {
        const int k0 = m[2 * x];
        if (k0 < 0) {
            ys[x] = -1;
            continue;
        }
        uchar q = d[k0];
        for (int k = k0 + 1, k1 = m[2 * x + 1]; k <= k1; k++)
            if (d[k] > q)
                q = d[k];
        const double db = qBound(-6.0, q / 4.0 - 10, 50.0);
        ys[x] = float(yBot - (db + 6) / 56 * (yBot - yTop));
        top = qMin(top, ys[x]);
    }
    const float half = float(qMax(1.0, m_unit) / 2), glow = float(2 * m_unit);
    m_traceTop = qBound(0, int(std::floor(top - half - glow)) - 1, sh);
    m_traceBottom = qBound(0, int(std::ceil(yBot)) + 1, sh);
    for (int y = m_traceTop; y < m_traceBottom; y++)
        std::memset(m_trace.scanLine(y), 0, size_t(W) * 4);
    const int stride = int(m_trace.bytesPerLine() / 4);
    quint32 *px = reinterpret_cast<quint32 *>(m_trace.bits());
    const auto put = [](quint32 *at, float a) {     // the trace's green at this strength, premultiplied
        const int v = int(a * 255 + 0.5f);
        *at = (quint32(v) << 24) | (quint32(61 * v / 255) << 16) | (quint32(v) << 8) | quint32(154 * v / 255);
    };
    for (int x = 0; x < W; x++) {
        if (ys[x] < 0)
            continue;
        float lo = ys[x], hi = ys[x];
        if (x > 0 && ys[x - 1] >= 0) {
            const float mid = (ys[x - 1] + ys[x]) / 2;
            lo = qMin(lo, mid);
            hi = qMax(hi, mid);
        }
        if (x + 1 < W && ys[x + 1] >= 0) {
            const float mid = (ys[x] + ys[x + 1]) / 2;
            lo = qMin(lo, mid);
            hi = qMax(hi, mid);
        }
        const float a = lo - half, b = hi + half;                 // the line itself, in this column
        const int from = qMax(m_traceTop, int(std::floor(a - glow))), to = qMin(m_traceBottom - 1, int(yBot));
        for (int y = from; y <= to; y++) {
            const float core = qBound(0.0f, qMin(y + 1.0f, b) - qMax(float(y), a), 1.0f);
            const float halo = qBound(0.0f, qMin(y + 1.0f, b + glow) - qMax(float(y), a - glow), 1.0f) * 0.22f;
            const float fill = y + 0.5f > hi ? 0.42f + (0.03f - 0.42f) * float((y - yTop) / (yBot - yTop)) : 0.0f;
            const float under = qMax(halo, qBound(0.0f, fill, 0.42f));
            put(px + y * stride + x, core + (1 - core) * under);
        }
    }
}

void Waterfall::repaintRows()
{
    if (m_ring.isNull())
        return;
    m_ring.fill(QColor(Blank));         // a colour, not a raw pixel value: the ring may be 16-bit
    m_top = 0;
    if (m_vhi <= m_vlo)
        return;
    for (int y = 0; y < m_rows.size() && y < m_wh; y++)
        rowPixels(m_rows.at(y), y);
}

void Waterfall::onRow(const QJsonObject &row)
{
    QElapsedTimer timer;
    timer.start();
    Row r;
    r.lo = row.value(QLatin1String("lo")).toDouble();
    r.bin = qMax(1e-6, row.value(QLatin1String("bin")).toDouble(1));
    r.d = QByteArray::fromBase64(row.value(QLatin1String("q")).toString().toLatin1());
    r.n = qMin(int(r.d.size()), row.value(QLatin1String("n")).toInt());
    if (r.n <= 0)
        return;
    m_last = row;
    m_last.remove(QLatin1String("q"));
    m_rows.prepend(r);
    const double vlo = row.value(QLatin1String("vlo")).toDouble(), vhi = row.value(QLatin1String("vhi")).toDouble();
    const QString key = QString::number(vlo, 'f', 0) + QLatin1Char('|') + QString::number(vhi, 'f', 0);
    if (ensureSize()) {
        while (m_rows.size() > m_wh)
            m_rows.removeLast();
        if (key != m_viewKey) {                  // another span (a zoom, another band): every row is drawn again
            m_viewKey = key;
            m_vlo = vlo;
            m_vhi = vhi;
            repaintRows();
        } else {
            m_top = (m_top - 1 + m_wh) % m_wh;
            rowPixels(m_rows.first(), m_top);
        }
    }
    update();
    emit rowChanged();
    if (m_timing) {
        m_tRows++;
        m_tRowNs += timer.nsecsElapsed();
    }
}


// The spectrum pane's furniture: the dB grid under the trace, and the channel ticks, their names and the
// frequency scale over it. None of it changes from one row to the next - only the view, the list and the size
// move it - so it is drawn into two pictures and blitted. On the kit this was 8 of a paint's 9 milliseconds.
void Waterfall::rebuildFurniture()
{
    const qreal dpr = m_dpr;
    const int W = m_W, sh = m_sh, ah = m_ah;
    if (W <= 0 || sh <= 0 || m_vhi <= m_vlo)
        return;
    const double span = m_vhi - m_vlo, hpp = span / W;
    const auto xOf = [&](double f) { return (f - m_vlo) / hpp; };
    const double yTop = 14 * dpr, yBot = sh - 1 * dpr;
    const auto ydb = [&](double db) { return yBot - (qBound(-6.0, db, 50.0) + 6) / 56 * (yBot - yTop); };
    const QFontMetricsF fm(m_font);

    // The one underneath is opaque and carries the pane's own background with it, so the paint neither fills
    // the pane first nor blends this over anything: it is a straight copy. The one on top has to blend, since
    // it sits over the trace, so it is only the strip it actually uses - the channel ticks and the scale.
    m_under = QImage(W, sh, QImage::Format_RGB32);
    m_under.fill(QColor(2, 6, 4));
    m_overY = qMax(0, sh - qRound(18 * dpr));
    m_over = QImage(W, sh + ah - m_overY, QImage::Format_ARGB32_Premultiplied);
    m_over.fill(Qt::transparent);
    QPainter g(&m_under);
    g.setFont(m_font);
    QPainter *p = &g;
    for (int db = 0; db <= 40; db += 10) {
        const double y = qRound(ydb(db)) + 0.5;
        p->setPen(QPen(db ? QColor(27, 45, 38, 217) : QColor(40, 70, 58, 230), 1));
        p->drawLine(QPointF(0, y), QPointF(W, y));
        if (db) {
            p->setPen(QColor(0x3c, 0x5a, 0x4e));
            p->drawText(QPointF(3 * dpr, y - 2 * dpr), QString::number(db));
        }
    }
    g.end();

    QPainter o(&m_over);
    o.translate(0, -m_overY);                     // the code below keeps the pane's own coordinates
    o.setFont(m_font);
    p = &o;
    // the list's channels in view: ticks, and names when there are few
    const QString group = m_listen.value(QLatin1String("g")).toObject().value(QLatin1String("id")).toString();
    const int cur = m_last.value(QLatin1String("i")).isDouble() ? m_last.value(QLatin1String("i")).toInt() : -1;
    struct Mark { double x; int i; QString name; bool locked; };
    QList<Mark> inview;
    if (!group.isEmpty() && group == m_last.value(QLatin1String("g")).toString()) {
        QSet<int> locked;
        for (const QJsonValue v : m_listen.value(QLatin1String("locked")).toArray())
            locked.insert(v.toInt());
        for (int i = 0; i < m_channels.size() && inview.size() < 400; i++) {
            const QJsonObject it = m_channels.at(i).toObject();
            const double f = it.value(QLatin1String("f")).toDouble(), x = xOf(f);
            if (x < 0 || x > W)
                continue;
            const QString n = it.value(QLatin1String("n")).toString();
            inview.append({x, i, n.isEmpty() ? mhzText(f) : n.split(QLatin1Char(' ')).mid(0, 2).join(QLatin1Char(' ')),
                           locked.contains(i)});
        }
    }
    for (const Mark &k : inview) {
        const QColor c = k.i == cur ? QColor(0xff, 0xb2, 0x1e) : k.locked ? QColor(0xff, 0x4f, 0x4f) : QColor(0x6f, 0x92, 0x85);
        p->fillRect(QRectF(qRound(k.x - dpr / 2), sh - 5 * dpr, qMax(1, qRound(dpr)), 5 * dpr), c);
    }
    if (inview.size() <= 40) {                    // the tuned one first, then left to right without overlap
        QList<Mark> order = inview;
        std::stable_sort(order.begin(), order.end(), [cur](const Mark &a, const Mark &b) {
            if ((a.i == cur) != (b.i == cur))
                return a.i == cur;
            return a.x < b.x;
        });
        QList<QPointF> placed;
        for (const Mark &k : order) {
            const double tw = fm.horizontalAdvance(k.name) + 4 * dpr, a = k.x - tw / 2, b = k.x + tw / 2;
            bool clash = a < 0 || b > W;
            for (const QPointF &q : placed)
                clash = clash || (a < q.y() + 2 * dpr && b > q.x() - 2 * dpr);
            if (clash)
                continue;
            placed.append(QPointF(a, b));
            p->fillRect(QRectF(a, sh - 16 * dpr, tw, 10 * dpr), QColor(2, 6, 4, 184));
            p->setPen(k.i == cur ? QColor(0xff, 0xb2, 0x1e) : QColor(0x8f, 0xb3, 0xa5));
            p->drawText(QPointF(a + 2 * dpr, sh - 8 * dpr), k.name);
        }
    }

    // the frequency scale
    p->fillRect(0, sh, W, ah, QColor(0x06, 0x10, 0x0c));
    static const double nice[] = {10, 20, 50, 100, 200, 500, 1e3, 2e3, 5e3, 1e4, 2e4, 25e3, 5e4, 1e5, 2e5, 5e5, 1e6};
    double tick = 1e6;
    for (double n : nice)
        if (n >= span / 5) {
            tick = n;
            break;
        }
    for (double f = std::ceil(m_vlo / tick) * tick; f <= m_vhi; f += tick) {
        const double x = qRound(xOf(f)) + 0.5;
        p->setPen(QColor(0x2b, 0x4a, 0x3e));
        p->drawLine(QPointF(x, sh), QPointF(x, sh + 3 * dpr));
        if (x > 26 * dpr && x < W - 26 * dpr) {
            QString t = f < 2e6 ? trimmed(f / 1000, 2) : mhzText(f);
            p->setPen(QColor(0x8f, 0xb3, 0xa5));
            p->drawText(QPointF(x - fm.horizontalAdvance(t) / 2, sh + ah - 3 * dpr), t);
        }
    }
    o.end();
}

void Waterfall::paint(QPainter *p)
{
    QElapsedTimer timer;
    timer.start();
    struct Report {
        Waterfall *w; QElapsedTimer *t;
        ~Report() {
            if (!w->m_timing)
                return;
            w->m_tPaints++;
            w->m_tPaintNs += t->nsecsElapsed();
            const qint64 now = QDateTime::currentMSecsSinceEpoch();
            if (!w->m_tSince)
                w->m_tSince = now;
            if (now - w->m_tSince >= 5000) {
                std::fprintf(stderr, "waterfall: %.1f rows/s (%.2f ms each), %.1f paints/s (%.2f ms each: ring %.2f, the rest %.2f), %dx%d %s\n",
                             w->m_tRows * 1000.0 / (now - w->m_tSince), w->m_tRows ? w->m_tRowNs / 1e6 / w->m_tRows : 0.0,
                             w->m_tPaints * 1000.0 / (now - w->m_tSince), w->m_tPaintNs / 1e6 / w->m_tPaints,
                             w->m_tRingNs / 1e6 / w->m_tPaints, (w->m_tPaintNs - w->m_tRingNs) / 1e6 / w->m_tPaints,
                             w->m_W, w->m_H, w->m_ring.format() == QImage::Format_RGB16 ? "16-bit" : "32-bit");
                w->m_tRows = w->m_tPaints = 0;
                w->m_tPaintNs = w->m_tRowNs = w->m_tRingNs = 0;
                w->m_tSince = now;
            }
        }
    } report{this, &timer};
    if (!ensureSize()) {
        p->fillRect(boundingRect(), QColor(2, 6, 4));
        return;
    }
    const qreal dpr = m_dpr;
    const int W = m_W, H = m_H, sh = m_sh, ah = m_ah, wh = m_wh, y0 = sh + ah;
    p->save();
    if (m_fontUnit != dpr) {
        m_font = QFont(QStringLiteral("DejaVu Sans Mono"));
        m_font.setPixelSize(qRound(9 * dpr));
        m_fontUnit = dpr;
    }
    p->setFont(m_font);
    const QFontMetricsF fm(m_font);
    if (m_rows.isEmpty() || m_last.isEmpty() || m_vhi <= m_vlo) {
        p->fillRect(0, 0, W, sh, QColor(2, 6, 4));
        p->fillRect(0, sh, W, H - sh, QColor(1, 3, 3));
        p->setPen(QColor(0x6f, 0x92, 0x85));
        p->drawText(QRectF(0, 0, W, sh), Qt::AlignCenter, QStringLiteral("Waiting for the receiver…"));
        p->restore();
        return;
    }
    const double span = m_vhi - m_vlo, hpp = span / W;
    const auto xOf = [&](double f) { return (f - m_vlo) / hpp; };
    const double yTop = 14 * dpr, yBot = sh - 1 * dpr;
    const auto ydb = [&](double db) { return yBot - (qBound(-6.0, db, 50.0) + 6) / 56 * (yBot - yTop); };

    // What the furniture depends on: the size, the view, which list is shown, which channel is tuned, whether
    // the list itself changed, and which channels are locked out. Nothing else moves it.
    int lockedSum = 0;
    for (const QJsonValue v : m_listen.value(QLatin1String("locked")).toArray())
        lockedSum += v.toInt() + 1;
    const QString key = QStringLiteral("%1x%2x%3@%4|%5-%6|%7|%8|%9|%10|")
                            .arg(W).arg(sh).arg(ah).arg(dpr)
                            .arg(m_vlo, 0, 'f', 1).arg(m_vhi, 0, 'f', 1)
                            .arg(m_listen.value(QLatin1String("g")).toObject().value(QLatin1String("id")).toString())
                            .arg(m_last.value(QLatin1String("i")).isDouble() ? m_last.value(QLatin1String("i")).toInt() : -1)
                            .arg(m_channelsGen).arg(lockedSum)
                        + m_last.value(QLatin1String("g")).toString();
    if (key != m_furnitureKey || m_under.isNull() || m_over.isNull()) {
        m_furnitureKey = key;
        rebuildFurniture();
    }

    p->drawImage(0, 0, m_under);                  // the dB grid and its labels, drawn once per view
    // the passband and the tuned frequency
    const QJsonArray pb = m_last.value(QLatin1String("pb")).toArray();
    const double pb0 = xOf(pb.at(0).toDouble()), pb1 = xOf(pb.at(1).toDouble());
    const double xt = qRound(xOf(m_last.value(QLatin1String("tuned")).toDouble())) + 0.5;
    // Flooding the passband is a hint when it is a slice of the view and a wall when it is most of it: 150 kHz
    // of bandwidth on a 200 kHz zoom is three quarters of the pane, and the screen goes orange. Past half the
    // a third of the width it is drawn as its two edges with a strip inside each instead, and the middle is left
    // alone. The edges are drawn either way, so where the passband starts and stops is readable at any zoom.
    const double pbw = qMax(2.0, pb1 - pb0);
    const bool wideBand = pbw > W * 0.35;
    const auto band = [&](double y, double h, int fillA, int edgeA) {
        if (!wideBand) {
            p->fillRect(QRectF(pb0, y, pbw, h), QColor(255, 178, 30, fillA));
        } else {
            const double strip = qMin(10.0 * dpr, pbw / 3);
            p->fillRect(QRectF(pb0, y, strip, h), QColor(255, 178, 30, fillA));
            p->fillRect(QRectF(pb1 - strip, y, strip, h), QColor(255, 178, 30, fillA));
        }
        p->setPen(QPen(QColor(255, 178, 30, edgeA), qMax(1, qRound(dpr))));
        p->drawLine(QPointF(qRound(pb0) + 0.5, y), QPointF(qRound(pb0) + 0.5, y + h));
        p->drawLine(QPointF(qRound(pb1) - 0.5, y), QPointF(qRound(pb1) - 0.5, y + h));
    };
    band(0, sh, 36, 120);

    // the trace of the newest row: its own picture, drawn by hand (see drawTrace), laid over the grid
    drawTrace(m_rows.first(), yTop, yBot);
    if (m_traceTop < m_traceBottom)
        p->drawImage(QPoint(0, m_traceTop), m_trace, QRect(0, m_traceTop, W, m_traceBottom - m_traceTop));

    const double sql = m_listen.value(QLatin1String("sql")).toDouble();
    if (sql > 0) {
        const double y = qRound(ydb(sql)) + 0.5;
        QPen pen(QColor(255, 178, 30, 191), 1, Qt::CustomDashLine);
        pen.setDashPattern({4 * dpr, 3 * dpr});
        p->setPen(pen);
        p->drawLine(QPointF(0, y), QPointF(W, y));
    }
    p->setPen(QPen(QColor(0xff, 0xb2, 0x1e), qMax(1, qRound(dpr))));
    p->drawLine(QPointF(xt, 0), QPointF(xt, sh));

    p->drawImage(0, m_overY, m_over);             // the channel ticks, their names and the frequency scale

    // the waterfall, newest at the top. Timed on its own: the ring is a straight copy of pixels, while
    // everything above it is lines, text and marks, and knowing which half costs what decides where to spend.
    QElapsedTimer ringTimer;
    ringTimer.start();
    const int t = m_top;
    p->drawImage(QPoint(0, y0), m_ring, QRect(0, t, W, wh - t));
    if (t > 0)
        p->drawImage(QPoint(0, y0 + wh - t), m_ring, QRect(0, 0, W, t));
    m_tRingNs += ringTimer.nsecsElapsed();
    band(y0, wh, 18, 70);
    QPen dash(QColor(255, 178, 30, 140), 1, Qt::CustomDashLine);
    dash.setDashPattern({3 * dpr, 4 * dpr});
    p->setPen(dash);
    p->drawLine(QPointF(xt, y0), QPointF(xt, H));
    const QString legend = QStringLiteral("SPAN ") + hzText(span) + QStringLiteral(" · STEP ")
                           + hzText(m_listen.value(QLatin1String("step")).toDouble()) + QStringLiteral(" · BIN ")
                           + hzText(m_last.value(QLatin1String("bin")).toDouble());
    p->setPen(QColor(0x6f, 0x92, 0x85));
    p->drawText(QPointF(W - 4 * dpr - fm.horizontalAdvance(legend), 10 * dpr), legend);
    p->restore();
}

void Waterfall::mousePressEvent(QMouseEvent *event)
{
    if (m_vhi <= m_vlo || width() <= 0)
        return;
    const double step = qMax(1.0, m_listen.value(QLatin1String("step")).toDouble(1000));
    const double f = m_vlo + event->position().x() / width() * (m_vhi - m_vlo);
    emit tuneTo(std::round(f / step) * step);
}

void Waterfall::wheelEvent(QWheelEvent *event)
{
    if (event->angleDelta().y() != 0)
        emit stepBy(event->angleDelta().y() > 0 ? 1 : -1);
}
