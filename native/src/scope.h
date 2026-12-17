// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QElapsedTimer>
#include <QImage>
#include <QJsonArray>
#include <QQuickPaintedItem>
#include <QStringList>
#include <QTimer>
#include <QVector>
#include <algorithm>
#include <cmath>

// The Radar screen's round scope, as the web page draws it: range rings at 1, 3, 10 and 30 m (a log scale), a
// sweep, and a mark for everything heard. A mark's distance is rough and its angle means nothing: the angle is
// only a hash of the device's id, so a mark stays where it is from one look to the next.
//
// marks: [{id, m, k: "find-my" | "wifi" | "wifi-dev" | other (Bluetooth), age, hit}]   hit: Bluetooth sees movement there
// flock: [{id, m (or null), lv: "high" | "probable" | "low"}]
class Scope : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QJsonArray marks MEMBER m_marks NOTIFY changed)
    Q_PROPERTY(QJsonArray flock MEMBER m_flock NOTIFY changed)
    Q_PROPERTY(double router MEMBER m_router NOTIFY changed)              // metres to the router Sensing listens to; below 0: none
    Q_PROPERTY(bool routerMoving MEMBER m_routerMoving NOTIFY changed)
    Q_PROPERTY(QString motion MEMBER m_motion NOTIFY changed)             // the movement layer's state: "moving", "learning", ...
    Q_PROPERTY(double score MEMBER m_score NOTIFY changed)
    Q_PROPERTY(QStringList by MEMBER m_by NOTIFY changed)                 // which methods see the movement: wifi, ble, csi
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)   // what pulses does so only while the screen shows
    Q_PROPERTY(qreal scopeRadius READ scopeRadius NOTIFY sizeChanged)

public:
    explicit Scope(QQuickItem *parent = nullptr);
    bool running() const { return m_timer.isActive(); }
    void setRunning(bool on);
    void paint(QPainter *painter) override;
    qreal scopeRadius() const { const double w = std::min(width(), height()); return w / 2 - 14 * w / 740.0; }
    bool pulsing() const;
    static double angleOf(const QString &id);
    static double radius(double metres);         // 0..1 of the scope's radius

signals:
    void changed();
    void runningChanged();
    void sizeChanged();

protected:
    void geometryChange(const QRectF &now, const QRectF &before) override { QQuickPaintedItem::geometryChange(now, before); emit sizeChanged(); }

private:
    QJsonArray m_marks, m_flock;
    double m_router = -1, m_score = 0;
    bool m_routerMoving = false;
    QString m_motion;
    QStringList m_by;
    QTimer m_timer;
    QElapsedTimer m_clock;
    QImage m_back;                               // the rings and their labels: drawn once per size
};

// The scope's sweep: a wedge that goes round. Its own small item, laid over the scope and moved with the wedge,
// so that a step of the sweep repaints the wedge's corner of the scope and not all of it.
class Sweep : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QPointF centre MEMBER m_centre NOTIFY changed)             // in the parent's coordinates
    Q_PROPERTY(qreal radius MEMBER m_radius NOTIFY changed)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)

public:
    explicit Sweep(QQuickItem *parent = nullptr);
    bool running() const { return m_timer.isActive(); }
    void setRunning(bool on);
    void paint(QPainter *painter) override;

signals:
    void changed();
    void runningChanged();

private:
    void step();
    static constexpr double WEDGE = 0.88;
    QPointF m_centre;
    qreal m_radius = 0;
    double m_angle = 0;
    int m_rc = 0, m_bx = 0, m_by = 0;            // the table's radius; where the item's corner is from the centre
    QVector<quint16> m_map;                      // each pixel's angle (15 bits); 0x8000: outside the scope
    QRgb m_fade[256];
    QImage m_frame;
    QTimer m_timer;
    QElapsedTimer m_clock;
};
