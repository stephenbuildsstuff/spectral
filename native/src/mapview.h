// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QHash>
#include <QImage>
#include <QJsonArray>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QQuickPaintedItem>
#include <QMutex>
#include <QSet>

// A map for the screens that show things at places (aircraft, ships, stations): OpenStreetMap tiles with marks on
// them. The tiles come from Spectral's own server (/tiles/z/x/y.png), which fetches, keeps and serves them, so
// this talks to nothing but that server, like the rest of the window. Web Mercator, as every slippy map.
//
// marks: [{key, lat, lon, shape: "plane" | "ship" | "dot" | "square" | "diamond", rot (degrees), color, label, sel}]
class MapView : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QString server READ server WRITE setServer NOTIFY serverChanged)
    Q_PROPERTY(qreal unit READ unit WRITE setUnit NOTIFY unitChanged)
    Q_PROPERTY(QJsonArray marks READ marks WRITE setMarks NOTIFY marksChanged)
    Q_PROPERTY(QJsonArray track READ track WRITE setTrack NOTIFY trackChanged)   // [[lat, lon], ...]: the way walked
    Q_PROPERTY(QJsonObject here READ here WRITE setHere NOTIFY hereChanged)      // {lat, lon}: where the kit is now
    Q_PROPERTY(double lat READ lat NOTIFY viewChanged)
    Q_PROPERTY(double lon READ lon NOTIFY viewChanged)
    Q_PROPERTY(double zoom READ zoom NOTIFY viewChanged)
    Q_PROPERTY(bool placed READ placed NOTIFY viewChanged)

public:
    explicit MapView(QQuickItem *parent = nullptr);

    QString server() const { return m_server; }
    void setServer(const QString &hostPort);
    qreal unit() const { return m_unit; }
    void setUnit(qreal unit);
    QJsonArray marks() const { return m_marks; }
    void setMarks(const QJsonArray &marks);
    QJsonArray track() const { return m_track; }
    void setTrack(const QJsonArray &track);
    QJsonObject here() const { return m_here; }
    void setHere(const QJsonObject &here);
    double lat() const { return m_lat; }
    double lon() const { return m_lon; }
    double zoom() const { return m_zoom; }
    bool placed() const { return m_placed; }

    Q_INVOKABLE void setView(double lat, double lon, double zoom);
    Q_INVOKABLE void panTo(double lat, double lon);
    Q_INVOKABLE void zoomBy(double steps);
    Q_INVOKABLE bool fit(double maxZoom = 10);       // every mark in view, with room around them; false when there are none

    void paint(QPainter *painter) override;

signals:
    void serverChanged();
    void unitChanged();
    void marksChanged();
    void trackChanged();
    void hereChanged();
    void viewChanged();
    void picked(const QString &key);                 // a mark was tapped

protected:
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void wheelEvent(QWheelEvent *event) override;

private:
    QPointF project(double lat, double lon) const;   // to the item's own pixels
    void wantTile(int z, int x, int y);              // called while painting: on the GPU path that is the render thread
    void fetchTile(int z, int x, int y);             // always on this object's own thread
    static quint64 tileKey(int z, int x, int y) { return (quint64(z) << 48) | (quint64(x) << 24) | quint64(y); }

    QString m_server;
    qreal m_unit = 1;
    QJsonArray m_marks;
    QJsonArray m_track;
    QJsonObject m_here;
    double m_lat = 20, m_lon = 0, m_zoom = 2;
    bool m_placed = false;
    QNetworkAccessManager m_nam;
    QMutex m_lock;                                   // m_tiles, m_order and m_pending are read while painting and
                                                     // written when a tile arrives, and with the GPU those are two threads
    QHash<quint64, QImage> m_tiles;
    QList<quint64> m_order;                          // oldest first: the cache holds the last hundred tiles
    QSet<quint64> m_pending;
    QPointF m_press, m_last;
    bool m_dragged = false;
};
