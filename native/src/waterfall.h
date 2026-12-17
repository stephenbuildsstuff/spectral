// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QByteArray>
#include <QFont>
#include <QHash>
#include <QImage>
#include <QJsonArray>
#include <QJsonObject>
#include <QList>
#include <QQuickPaintedItem>
#include <QVector>

// The Listen screen's spectrum and waterfall, drawn as the web page draws them: the newest row's trace on top
// (with the passband, the squelch line and the list's channels), a frequency scale, and the rows below it,
// newest at the top. The rows come from the server's /api/spectrum; each new one costs one line of pixels.
class Waterfall : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QObject *server READ hub WRITE setHub NOTIFY hubChanged)
    Q_PROPERTY(QJsonObject receiver READ listen WRITE setListen NOTIFY listenChanged)
    Q_PROPERTY(qreal unit READ unit WRITE setUnit NOTIFY unitChanged)
    Q_PROPERTY(QJsonArray channels READ channels WRITE setChannels NOTIFY channelsChanged)
    Q_PROPERTY(double tuned READ tuned NOTIFY rowChanged)
    Q_PROPERTY(double rowTime READ rowTime NOTIFY rowChanged)
    Q_PROPERTY(int rowCount READ rowCount NOTIFY rowChanged)
    Q_PROPERTY(QString ramp READ ramp WRITE setRamp NOTIFY rampChanged)   // not "palette": QQuickItem already has one

public:
    explicit Waterfall(QQuickItem *parent = nullptr);

    QObject *hub() const { return m_hub; }
    void setHub(QObject *hub);
    QJsonObject listen() const { return m_listen; }
    void setListen(const QJsonObject &listen);
    qreal unit() const { return m_unit; }
    void setUnit(qreal unit);
    QJsonArray channels() const { return m_channels; }
    void setChannels(const QJsonArray &channels);
    double tuned() const { return m_last.value(QLatin1String("tuned")).toDouble(); }
    double rowTime() const { return m_last.value(QLatin1String("t")).toDouble(); }
    int rowCount() const { return int(m_rows.size()); }

    void paint(QPainter *painter) override;
    QString ramp() const { return m_ramp; }
    void setRamp(const QString &name);
    Q_INVOKABLE void clear();

signals:
    void hubChanged();
    void listenChanged();
    void channelsChanged();
    void unitChanged();
    void rowChanged();
    void rampChanged();
    void tuneTo(double hz);          // a tap: there, to the step
    void stepBy(int steps);          // the trackball's roll

protected:
    void mousePressEvent(QMouseEvent *event) override;
    void wheelEvent(QWheelEvent *event) override;

private slots:
    void onRow(const QJsonObject &row);

private:
    QString m_ramp = QStringLiteral("spectral");
    struct Row { double lo = 0, bin = 1; int n = 0; QByteArray d; };

    bool ensureSize();
    void makeLut();
    const QVector<qint16> &columns(const Row &row);
    void rowPixels(const Row &row, int y);
    void drawTrace(const Row &row, double yTop, double yBot);
    void repaintRows();

    QObject *m_hub = nullptr;
    QJsonObject m_listen, m_last;
    QJsonArray m_channels;
    QList<Row> m_rows;                       // newest first
    QImage m_ring;                           // the waterfall's pixels: a ring, m_top is the newest line
    int m_top = 0;
    QImage m_trace;                          // the spectrum trace of the newest row, on a clear ground
    int m_traceTop = 0, m_traceBottom = 0;
    int m_W = 0, m_H = 0, m_sh = 0, m_ah = 0, m_wh = 0;
    qreal m_dpr = 1, m_unit = 1;         // m_unit: the size of a page pixel on this screen (1.5 on the kit)
    double m_vlo = 0, m_vhi = 0;
    QString m_viewKey, m_lutKey;
    // The spectrum pane's furniture - the dB grid, the channel ticks and names, the frequency scale - changes
    // only when the view, the list or the size does, but it was being drawn line by line and letter by letter
    // on every row. It is kept as two pictures now (under the trace and over it) and rebuilt only when this
    // key changes: measured on the kit, that furniture was 8 of a paint's 9 milliseconds.
    QString m_furnitureKey;
    int m_channelsGen = 0;                   // bumped when the list changes, so the key need not hash it
    QImage m_under, m_over;
    int m_overY = 0;                         // where the strip on top begins
    QFont m_font;                            // the scale's type, made once per size
    qreal m_fontUnit = 0;
    void rebuildFurniture();                 // the grid, the marks and the scale, into m_under and m_over
    QVector<quint32> m_lut32;
    QVector<quint16> m_lut16;
    QHash<QString, QVector<qint16>> m_maps;
    bool m_timing = false;                   // SPECTRAL_NATIVE_TIMING=1: rows, paints and their cost, every 5 s
    int m_tRows = 0, m_tPaints = 0;
    qint64 m_tPaintNs = 0, m_tRowNs = 0, m_tRingNs = 0, m_tSince = 0;   // of a paint, how much is the ring copy
};
