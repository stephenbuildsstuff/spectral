// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "scope.h"

#include <QFontMetricsF>
#include <QJsonObject>
#include <QPainter>
#include <QRadialGradient>
#include <QPainterPath>
#include <cmath>

namespace {
const double TAU = 6.283185307179586;
QColor rgba(int r, int g, int b, double a) { return QColor(r, g, b, int(std::round(255 * qBound(0.0, a, 1.0)))); }
struct Rgb { int r, g, b; };
Rgb methodColour(const QString &m)
{
    if (m == QLatin1String("ble")) return {139, 157, 255};
    if (m == QLatin1String("csi")) return {232, 121, 249};
    return {255, 107, 107};
}
}

Scope::Scope(QQuickItem *parent) : QQuickPaintedItem(parent)
{
    setAntialiasing(true);
    // The scope itself is painted when what it shows changes (once a second), and four times a second only while
    // something on it pulses. The sweep is a separate small item (Sweep, below): the painter is the processor's,
    // not a GPU's, and repainting the whole scope for every step of the sweep cost a third of a core on the kit.
    //
    // It used to paint its whole square opaque for that reason, and the square is what a person saw: a block of
    // flat colour with a hard edge where the dial should have ended. The dial is glass now and the item paints
    // NOTHING outside it - no fill, no square, nothing but the circle and what is on it.
    m_timer.setInterval(250);
    connect(&m_timer, &QTimer::timeout, this, [this] { if (pulsing()) update(); });
    connect(this, &Scope::changed, this, [this] { update(); });
    m_clock.start();
}

void Scope::setRunning(bool on)
{
    if (on == m_timer.isActive())
        return;
    if (on) m_timer.start(); else m_timer.stop();
    emit runningChanged();
}

bool Scope::pulsing() const
{
    if (m_motion == QLatin1String("moving") || (m_router >= 0 && m_routerMoving))
        return true;
    for (const QJsonValue &v : m_marks)
        if (v.toObject().value(QLatin1String("hit")).toBool()) return true;
    for (const QJsonValue &v : m_flock)
        if (v.toObject().value(QLatin1String("lv")).toString() == QLatin1String("high")) return true;
    return false;
}

double Scope::angleOf(const QString &id)         // the page's own hash, so a mark sits where it does there
{
    quint32 h = 0;
    for (const QChar c : id)
        h = h * 31u + c.unicode();
    return (h % 3600u) / 3600.0 * TAU;
}

double Scope::radius(double metres)
{
    return std::min(1.0, std::log10(1 + std::max(0.0, metres)) / std::log10(61.0));
}

void Scope::paint(QPainter *g)
{
    const double W = std::min(width(), height()), k = W / 740.0, R = W / 2 - 14 * k;
    if (W < 20)
        return;
    const QSize want(int(std::ceil(W)), int(std::ceil(W)));
    if (m_back.size() != want) {
        m_back = QImage(want, QImage::Format_ARGB32_Premultiplied);
        m_back.fill(Qt::transparent);
        QPainter b(&m_back);
        b.setRenderHint(QPainter::Antialiasing);
        b.translate(W / 2, W / 2);
        const double RB = R + 10 * k;            // the glass: the dial's own edge, inside the item's square

        // The glass, and the reason it is not a filled disc. A flat near-black shape with no rim reads as a
        // grey box somebody forgot to finish - which is what it was called, from a photograph of the kit,
        // whose panel lifts its blacks far more than any container render shows. What makes a dial an
        // instrument is an EDGE and some DEPTH. And it is glass rather than paint: the window's own
        // background and its stars read through it, so the dial sits ON the screen instead of cutting a
        // square hole in it. Nothing here is opaque, and the item paints no square at all.
        QRadialGradient glass(QPointF(0, -RB * 0.22), RB * 1.15, QPointF(0, -RB * 0.22));
        glass.setColorAt(0.00, rgba(0x12, 0x27, 0x34, 0.60));
        glass.setColorAt(0.55, rgba(0x08, 0x15, 0x1f, 0.70));
        glass.setColorAt(1.00, rgba(0x02, 0x06, 0x0b, 0.86));
        b.setPen(Qt::NoPen); b.setBrush(glass);
        b.drawEllipse(QPointF(0, 0), RB, RB);

        b.setBrush(Qt::NoBrush);                 // the bezel: a dark body with one lit hairline inside it
        b.setPen(QPen(rgba(0x0a, 0x18, 0x1e, 0.95), 7 * k));
        b.drawEllipse(QPointF(0, 0), RB - 3 * k, RB - 3 * k);
        b.setPen(QPen(rgba(0x34, 0xb0, 0x9e, 0.80), std::max(1.0, 1.6 * k)));
        b.drawEllipse(QPointF(0, 0), RB - 7 * k, RB - 7 * k);
        b.setPen(QPen(rgba(0x68, 0xff, 0xe0, 0.10), std::max(1.0, 1.2 * k)));
        b.drawEllipse(QPointF(0, 0), RB - 11 * k, RB - 11 * k);

        for (int d = 0; d < 360; d += 15) {      // bearing ticks, longer on the quarters
            const double a = d * TAU / 360.0, r1 = RB - 10 * k, r0 = r1 - (d % 90 == 0 ? 17 : 8) * k;
            b.setPen(QPen(rgba(0x34, 0xb0, 0x9e, d % 90 == 0 ? 0.85 : 0.42), std::max(1.0, (d % 90 == 0 ? 2.2 : 1.5) * k)));
            b.drawLine(QPointF(std::cos(a) * r0, std::sin(a) * r0), QPointF(std::cos(a) * r1, std::sin(a) * r1));
        }

        // The rings are a scale, not the subject, so they are dimmed and the crosshair dimmer still.
        b.setPen(QPen(rgba(0x1a, 0x3a, 0x46, 0.60), std::max(1.0, 1.5 * k)));
        for (int m : {1, 3, 10, 30}) b.drawEllipse(QPointF(0, 0), radius(m) * R, radius(m) * R);
        b.setPen(QPen(rgba(0x1a, 0x3a, 0x46, 0.38), std::max(1.0, 1.3 * k)));
        b.drawLine(QPointF(-R, 0), QPointF(R, 0)); b.drawLine(QPointF(0, -R), QPointF(0, R));

        // Each label on its own patch of glass, so a ring does not run through the lettering.
        QFont f(QStringLiteral("DejaVu Sans Mono")); f.setPixelSize(std::max(8, int(std::round(22 * k)))); b.setFont(f);
        const QFontMetricsF fm(f);
        for (int m : {1, 3, 10, 30}) {
            const QString s = QString::number(m) + QStringLiteral(" m");
            const QPointF at(6 * k, -radius(m) * R + 22 * k);
            QRectF patch = fm.boundingRect(s).translated(at).adjusted(-4 * k, -2 * k, 4 * k, 2 * k);
            b.setPen(Qt::NoPen); b.setBrush(rgba(0x02, 0x06, 0x0b, 0.62));
            b.drawRoundedRect(patch, 3 * k, 3 * k);
            b.setBrush(Qt::NoBrush); b.setPen(rgba(0x34, 0xb0, 0x9e, 0.90));
            b.drawText(at, s);
        }
    }
    g->drawImage(QPointF((width() - W) / 2, (height() - W) / 2), m_back);
    g->translate(width() / 2, height() / 2);
    g->setRenderHint(QPainter::Antialiasing);
    const double t = m_clock.elapsed() / 1000.0;

    for (const QJsonValue &v : std::as_const(m_marks)) {
        const QJsonObject d = v.toObject();
        const QString kind = d.value(QLatin1String("k")).toString();
        const double a = angleOf(d.value(QLatin1String("id")).toString()), r = radius(d.value(QLatin1String("m")).toDouble()) * R;
        const QPointF p(std::cos(a) * r, std::sin(a) * r);
        const double glow = std::max(0.3, 1 - d.value(QLatin1String("age")).toDouble() / 30);      // fainter the longer it has not been heard
        if (kind == QLatin1String("wifi-dev")) { // Monitor: a Wi-Fi device that is not an access point is a ring
            g->setBrush(Qt::NoBrush); g->setPen(QPen(rgba(122, 216, 255, glow * 0.8), 3 * k));
            g->drawEllipse(p, 7 * k, 7 * k);
            continue;
        }
        const bool tag = kind == QLatin1String("find-my");
        const QColor c = tag ? rgba(255, 182, 66, glow) : kind == QLatin1String("wifi") ? rgba(122, 216, 255, glow * 0.7) : rgba(143, 157, 255, glow);
        g->setPen(Qt::NoPen); g->setBrush(c);
        g->drawEllipse(p, (tag ? 13 : 8) * k, (tag ? 13 : 8) * k);
        g->setBrush(Qt::NoBrush);
        if (tag) { g->setPen(QPen(c, 2 * k)); g->drawEllipse(p, 21 * k, 21 * k); }
        if (d.value(QLatin1String("hit")).toBool()) {      // its level wobbles: Bluetooth sees movement here
            g->setPen(QPen(rgba(143, 157, 255, 0.55 + 0.45 * std::sin(t * 6.25)), 4 * k)); g->drawEllipse(p, 17 * k, 17 * k);
        }
    }

    for (const QJsonValue &v : std::as_const(m_flock)) {   // Flock matches: a red diamond
        const QJsonObject f = v.toObject();
        const QString lv = f.value(QLatin1String("lv")).toString();
        const QJsonValue mv = f.value(QLatin1String("m"));
        const double a = angleOf(f.value(QLatin1String("id")).toString()), r = radius(mv.isDouble() ? mv.toDouble() : 30) * R;
        const double x = std::cos(a) * r, y = std::sin(a) * r;
        const bool hi = lv == QLatin1String("high"), wk = lv == QLatin1String("low");
        const double pulse = hi ? 0.55 + 0.45 * std::sin(t * 7.7) : 0.8, z = (hi ? 19 + 4 * pulse : wk ? 11 : 16) * k;
        QPainterPath path; path.moveTo(x, y - z); path.lineTo(x + z, y); path.lineTo(x, y + z); path.lineTo(x - z, y); path.closeSubpath();
        g->setBrush(wk ? QBrush(Qt::NoBrush) : QBrush(rgba(255, 59, 59, hi ? 0.18 + 0.2 * pulse : 0.14)));
        g->setPen(QPen(rgba(255, 59, 59, hi ? pulse : wk ? 0.35 : 0.75), (hi ? 4 : wk ? 2 : 3) * k));
        g->drawPath(path);
    }

    if (m_router >= 0) {                         // Sensing: the router it listens to, and the path to it
        const double a = angleOf(QStringLiteral("router")), r = radius(m_router) * R, x = std::cos(a) * r, y = std::sin(a) * r;
        const bool mv = m_routerMoving; const double pulse = mv ? 0.6 + 0.4 * std::sin(t * 7.1) : 0;
        if (mv) { g->setPen(QPen(rgba(232, 121, 249, 0.16 + 0.12 * pulse), 48 * k, Qt::SolidLine, Qt::RoundCap)); g->drawLine(QPointF(0, 0), QPointF(x, y)); }
        QPen pen(rgba(232, 121, 249, mv ? 0.95 : 0.6), (mv ? 6 : 3) * k, mv ? Qt::SolidLine : Qt::DashLine, Qt::RoundCap);
        g->setPen(pen); g->drawLine(QPointF(0, 0), QPointF(x, y));
        g->setPen(Qt::NoPen); g->setBrush(QColor(232, 121, 249)); g->drawEllipse(QPointF(x, y), (mv ? 12 + 4 * pulse : 10) * k, (mv ? 12 + 4 * pulse : 10) * k);
        QFont f(QStringLiteral("DejaVu Sans")); f.setPixelSize(std::max(8, int(std::round(22 * k)))); g->setFont(f);
        g->setPen(QColor(232, 121, 249));
        const QPointF at(x - std::sin(a) * 32 * k, y + std::cos(a) * 32 * k + 8 * k);
        g->drawText(QRectF(at.x() - 60 * k, at.y() - 22 * k, 120 * k, 28 * k), Qt::AlignHCenter | Qt::AlignBottom, QStringLiteral("router"));
    }

    g->setBrush(Qt::NoBrush);
    if (m_motion == QLatin1String("moving")) {   // movement near the kit: rings running out from the centre, one colour per method
        const double kk = std::min(1.0, 0.4 + m_score * 0.2), ph0 = std::fmod(t, 1.6) / 1.6;
        const QStringList list = m_by.isEmpty() ? QStringList{QStringLiteral("wifi")} : m_by;
        for (int n = 0; n < list.size(); n++) {
            const Rgb c = methodColour(list[n]);
            for (int j = 0; j < 3; j++) {
                const double ph = std::fmod(ph0 + j / 3.0 + n / (3.0 * list.size()), 1.0);
                g->setPen(QPen(rgba(c.r, c.g, c.b, kk * (1 - ph)), 7 * k));
                g->drawEllipse(QPointF(0, 0), 12 * k + ph * R * 0.85, 12 * k + ph * R * 0.85);
            }
        }
        const Rgb c = methodColour(list[0]);
        g->setPen(Qt::NoPen); g->setBrush(rgba(c.r, c.g, c.b, 0.12 * kk)); g->drawEllipse(QPointF(0, 0), R * 0.22, R * 0.22);
    } else if (m_motion == QLatin1String("learning")) {
        g->setPen(QPen(rgba(104, 140, 154, 0.6), 3 * k, Qt::DashLine)); g->drawEllipse(QPointF(0, 0), R * 0.22, R * 0.22);
    }
    // The kit itself: a lit point, so the middle of the dial is a place rather than a gap.
    g->setPen(Qt::NoPen);
    g->setBrush(rgba(0x68, 0xff, 0xe0, 0.16)); g->drawEllipse(QPointF(0, 0), 15 * k, 15 * k);
    g->setBrush(rgba(0x68, 0xff, 0xe0, 0.34)); g->drawEllipse(QPointF(0, 0), 10 * k, 10 * k);
    g->setBrush(QColor(0x68, 0xff, 0xe0)); g->drawEllipse(QPointF(0, 0), 5 * k, 5 * k);
}

// ---------------------------------------------------------------- the sweep
Sweep::Sweep(QQuickItem *parent) : QQuickPaintedItem(parent)
{
    m_timer.setInterval(125);                    // eight steps a second
    connect(&m_timer, &QTimer::timeout, this, &Sweep::step);
    m_clock.start();
}

void Sweep::setRunning(bool on)
{
    if (on == m_timer.isActive())
        return;
    if (on) { m_timer.start(); step(); } else m_timer.stop();
    // Whether the sweep is SHOWN is the screen's business, not this item's. It used to make itself visible
    // here, which quietly overrode a `visible: false` in the QML - so the radar kept a sweeping wedge after
    // the screen had put it away.
    emit runningChanged();
}

void Sweep::step()                               // the item covers only the wedge's corner of the scope: that is all that is painted again
{
    m_angle = std::fmod(m_clock.elapsed() / 1000.0 * 2.7, TAU);
    const int rc = int(std::ceil(m_radius));
    if (rc < 4)
        return;
    if (m_rc != rc) {                            // each pixel's angle, once per size: a step is then a table look-up per pixel
        m_rc = rc;
        const int w = 2 * rc + 1;
        m_map.resize(w * w);
        for (int y = -rc; y <= rc; y++)
            for (int x = -rc; x <= rc; x++) {
                double a = std::atan2(double(y), double(x)); if (a < 0) a += TAU;
                m_map[(y + rc) * w + x + rc] = x * x + y * y > m_radius * m_radius ? 0x8000 : quint16(int(a / TAU * 32768) & 0x7fff);
            }
        // Premultiplied, and shaped like a sweep rather than like a triangle: a straight ramp down from one
        // alpha to another is a flat shape with a hard edge down both sides. What reads as a sweep is a bright
        // LINE where the beam is now and a trail that falls away behind it - a spike over the first 5 % of the
        // wedge, and (1-u)^2.2 for the rest.
        for (int i = 0; i < 256; i++) {
            const double u = i / 255.0, tail = 0.30 * std::pow(1.0 - u, 2.2);
            const double amp = u < 0.05 ? tail + (0.62 - tail) * (1.0 - u / 0.05) : tail;
            const int al = int(std::round(255 * amp));
            m_fade[i] = qRgba(104 * al / 255, 255 * al / 255, 224 * al / 255, al);
        }
    }
    double x0 = 0, y0 = 0;
    for (int i = 0; i <= 12; i++) {
        const double a = m_angle - WEDGE + WEDGE * i / 12;
        x0 = std::min(x0, std::cos(a) * m_radius); y0 = std::min(y0, std::sin(a) * m_radius);
    }
    const int side = rc + 2;                     // a wedge this wide never needs more
    m_bx = int(std::floor(x0)); m_by = int(std::floor(y0));
    const QPointF c(std::round(m_centre.x()), std::round(m_centre.y()));
    setPosition(c + QPointF(m_bx, m_by));
    if (width() != side) setSize(QSizeF(side, side));
    update();
}

void Sweep::paint(QPainter *g)
{
    const int side = int(width()), rc = m_rc, w = 2 * rc + 1;
    if (rc < 4 || side < 2)
        return;
    if (m_frame.width() != side)
        m_frame = QImage(side, side, QImage::Format_ARGB32_Premultiplied);
    const int at = int(m_angle / TAU * 32768) & 0x7fff, wide = int(WEDGE / TAU * 32768);
    for (int y = 0; y < side; y++) {
        QRgb *line = reinterpret_cast<QRgb *>(m_frame.scanLine(y));
        const int my = m_by + y + rc;
        if (my < 0 || my >= w) { std::fill(line, line + side, 0u); continue; }
        const quint16 *map = m_map.constData() + my * w;
        for (int x = 0; x < side; x++) {
            const int mx = m_bx + x + rc;
            const quint16 a = mx < 0 || mx >= w ? 0x8000 : map[mx];
            const int d = (at - a) & 0x7fff;
            line[x] = (a & 0x8000) || d >= wide ? 0u : m_fade[d * 256 / wide];
        }
    }
    g->setCompositionMode(QPainter::CompositionMode_Source);
    g->drawImage(0, 0, m_frame);
}
