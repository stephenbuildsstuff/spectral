// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QElapsedTimer>
#include <QHash>
#include <QJSValue>
#include <QJsonObject>
#include <QList>
#include <QNetworkAccessManager>
#include <QObject>
#include <QSet>
#include <QTimer>
#include <functional>

// Spectral's page server (radio_hub.py, 127.0.0.1:8090), asked the way its own page asks: GET for state,
// POST /api/do with the token the server puts in its page (its guard against other web pages; local programs of
// this user may read it, as the page does). Nothing is started here: a missing server is simply "not running".
class QJSEngine;

class Hub : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QJsonObject state READ state NOTIFY stateChanged)
    Q_PROPERTY(QJsonObject meta READ meta NOTIFY metaChanged)
    Q_PROPERTY(QJsonObject favs READ favs NOTIFY favsChanged)
    Q_PROPERTY(bool online READ online NOTIFY onlineChanged)
    Q_PROPERTY(bool awake READ awake WRITE setAwake NOTIFY awakeChanged)
    Q_PROPERTY(bool spectrumWanted READ spectrumWanted WRITE setSpectrumWanted NOTIFY spectrumWantedChanged)
    Q_PROPERTY(QString address READ address CONSTANT)
    Q_PROPERTY(QString stateQuery READ stateQuery WRITE setStateQuery NOTIFY stateQueryChanged)

public:
    explicit Hub(const QString &hostPort, QObject *parent = nullptr);

    QJsonObject state() const { return m_state; }
    QJsonObject meta() const { return m_meta; }
    QJsonObject favs() const { return m_favs; }
    bool online() const { return m_online; }
    bool awake() const { return m_awake; }
    void setAwake(bool on);
    bool spectrumWanted() const { return m_specWanted; }
    void setSpectrumWanted(bool on);
    QString address() const { return m_hostPort; }
    QString stateQuery() const { return m_stateQuery; }
    void setStateQuery(const QString &query);     // the page's own extras: "ps=1", "radar=1", "sat=1"...

    // One action, as the page's act(): commands that step a value (the receiver's, a list change) go out one at
    // a time per kind, so a fast D-pad cannot land them out of order.
    // `then`, when given, is called with the server's answer ({ok, msg, x}) once it is in.
    Q_INVOKABLE void act(const QJsonObject &action, const QJSValue &then = QJSValue());
    Q_INVOKABLE void lcmd(const QJsonObject &command, const QJSValue &then = QJSValue());
    Q_INVOKABLE void get(const QString &path, const QJSValue &then);   // one of the server's /api/ answers, as an object
    Q_INVOKABLE void getText(const QString &path, const QJSValue &then);   // one that is not JSON (the Network screen's draft report)
    Q_INVOKABLE void reloadFavs();
    void setEngine(QJSEngine *engine) { m_engine = engine; }
    Q_INVOKABLE void nudge(double hz);          // a held key repeats fast: the sum goes out about 12 times a second
    Q_INVOKABLE void refresh();

signals:
    void stateChanged();
    void metaChanged();
    void favsChanged();
    void onlineChanged();
    void awakeChanged();
    void spectrumWantedChanged();
    void stateQueryChanged();
    void note(const QString &message, bool bad);
    void spectrumRow(const QJsonObject &row);

private:
    void pollState();
    void pollSpectrum();
    void fetchJson(const QString &path, const std::function<void(const QJsonObject &)> &then);
    void fetchToken(const std::function<void(bool)> &then);
    struct Job { QJsonObject action; QJSValue then; };
    void post(const Job &job, const QString &key, int attempt);
    void answer(const Job &job, const QJsonObject &result);
    void done(const QString &key);
    void setOnline(bool on);
    void sendNudge();

    QString m_hostPort, m_base, m_token, m_stateQuery;
    QNetworkAccessManager m_nam;
    QTimer m_stateTimer, m_specTimer, m_nudgeTimer;
    QElapsedTimer m_clock;
    QJsonObject m_state, m_meta, m_favs;
    bool m_online = false, m_awake = true, m_specWanted = false;
    bool m_stateBusy = false, m_specBusy = false, m_metaAsked = false, m_favsBusy = false;
    qint64 m_seq = 0, m_rowAt = 0;
    double m_rowPeriod = 0;                  // ms between the receiver's rows, as seen: the next look is timed by it
    double m_favSeq = -1, m_noteTime = -1, m_nudge = 0;
    QSet<QString> m_inflight;
    QHash<QString, QList<Job>> m_queue;
    QJSEngine *m_engine = nullptr;
};
