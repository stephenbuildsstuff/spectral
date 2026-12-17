// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "hub.h"

#include <QJSEngine>
#include <QJsonArray>
#include <QJsonDocument>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QRegularExpression>
#include <QUrl>

namespace {
const int StateMs = 1000;           // the page's own rate
const int StateAsleepMs = 5000;     // another window is in front: the status line may lag, nothing else is shown
const int SpectrumMs = 70;          // the first looks, until the receiver's own pace is known
const int SpectrumSoonMs = 45;      // "nothing newer yet": look again shortly
const int SpectrumRetryMs = 1000;
const int NudgeMs = 80;

QNetworkRequest request(const QString &url, int timeoutMs)
{
    QNetworkRequest req{QUrl(url)};
    req.setTransferTimeout(timeoutMs);
    req.setAttribute(QNetworkRequest::CacheLoadControlAttribute, QNetworkRequest::AlwaysNetwork);
    return req;
}

int status(QNetworkReply *reply)
{
    return reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
}
}

Hub::Hub(const QString &hostPort, QObject *parent)
    : QObject(parent), m_hostPort(hostPort), m_base(QStringLiteral("http://") + hostPort)
{
    m_nam.setProxy(QNetworkProxy::NoProxy);     // the server is on this machine: never through a proxy
    m_stateTimer.setInterval(StateMs);
    connect(&m_stateTimer, &QTimer::timeout, this, &Hub::pollState);
    m_stateTimer.start();
    m_specTimer.setSingleShot(true);
    connect(&m_specTimer, &QTimer::timeout, this, &Hub::pollSpectrum);
    m_clock.start();
    m_nudgeTimer.setSingleShot(true);
    m_nudgeTimer.setInterval(NudgeMs);
    connect(&m_nudgeTimer, &QTimer::timeout, this, &Hub::sendNudge);
    QTimer::singleShot(0, this, &Hub::pollState);
}

void Hub::setAwake(bool on)
{
    if (on == m_awake)
        return;
    m_awake = on;
    m_stateTimer.setInterval(on ? StateMs : StateAsleepMs);
    if (on)
        pollState();
    emit awakeChanged();
}

void Hub::setSpectrumWanted(bool on)
{
    if (on == m_specWanted)
        return;
    m_specWanted = on;
    if (on) {
        m_rowAt = 0;
        m_specTimer.start(SpectrumMs);
    } else {
        m_specTimer.stop();
    }
    emit spectrumWantedChanged();
}

void Hub::setStateQuery(const QString &query)
{
    static const QRegularExpression safe(QStringLiteral("^[a-z0-9=&_.:-]{0,64}$"));
    if (query == m_stateQuery || !safe.match(query).hasMatch())
        return;
    m_stateQuery = query;
    emit stateQueryChanged();
    QTimer::singleShot(0, this, &Hub::pollState);
}

void Hub::setOnline(bool on)
{
    if (on == m_online)
        return;
    m_online = on;
    if (!on)
        m_token.clear();                        // a new run of the server has a new token
    emit onlineChanged();
}

void Hub::refresh()
{
    pollState();
}

void Hub::fetchJson(const QString &path, const std::function<void(const QJsonObject &)> &then)
{
    QNetworkReply *reply = m_nam.get(request(m_base + path, 4000));
    connect(reply, &QNetworkReply::finished, this, [reply, then] {
        reply->deleteLater();
        QJsonObject obj;
        if (reply->error() == QNetworkReply::NoError && status(reply) == 200)
            obj = QJsonDocument::fromJson(reply->readAll()).object();
        then(obj);
    });
}

void Hub::pollState()
{
    if (m_stateBusy)
        return;
    m_stateBusy = true;
    fetchJson(m_stateQuery.isEmpty() ? QStringLiteral("/api/state") : QStringLiteral("/api/state?") + m_stateQuery, [this](const QJsonObject &obj) {
        m_stateBusy = false;
        if (obj.isEmpty()) {
            setOnline(false);
            return;
        }
        m_state = obj;
        setOnline(true);
        emit stateChanged();
        if (m_meta.isEmpty() && !m_metaAsked) {
            m_metaAsked = true;
            fetchJson(QStringLiteral("/api/meta"), [this](const QJsonObject &meta) {
                m_metaAsked = false;
                if (meta.isEmpty())
                    return;
                m_meta = meta;
                emit metaChanged();
            });
        }
        // the lists (favorites, bands): once, and again when the receiver says they changed
        const QJsonValue seq = m_state.value(QLatin1String("data")).toObject().value(QLatin1String("favseq"));
        const double want = seq.isDouble() ? seq.toDouble() : 0;
        if ((m_favs.isEmpty() || want != m_favSeq) && !m_favsBusy) {
            m_favsBusy = true;
            fetchJson(QStringLiteral("/api/favs"), [this, want](const QJsonObject &favs) {
                m_favsBusy = false;
                if (favs.isEmpty())
                    return;
                m_favs = favs;
                m_favSeq = want;
                emit favsChanged();
            });
        }
    });
}

void Hub::pollSpectrum()
{
    if (m_specBusy || !m_specWanted)
        return;
    m_specBusy = true;
    QNetworkReply *reply = m_nam.get(request(m_base + QStringLiteral("/api/spectrum?since=") + QString::number(m_seq), 3000));
    connect(reply, &QNetworkReply::finished, this, [this, reply] {
        reply->deleteLater();
        m_specBusy = false;
        if (!m_specWanted)
            return;
        if (reply->error() != QNetworkReply::NoError) {
            m_specTimer.start(SpectrumRetryMs);
            return;
        }
        const QJsonObject row = status(reply) == 200 ? QJsonDocument::fromJson(reply->readAll()).object() : QJsonObject();
        if (row.isEmpty()) {                     // 204: nothing newer than the row we have
            m_specTimer.start(SpectrumSoonMs);
            return;
        }
        // The receiver writes a row 5 to 10 times a second. Asking at a fixed fast rate is mostly "nothing new"
        // answers, each a request the server has to serve: the next look is timed just before the next row is due.
        const qint64 now = m_clock.elapsed();
        if (m_rowAt && now - m_rowAt < 2000)
            m_rowPeriod = m_rowPeriod > 0 ? 0.8 * m_rowPeriod + 0.2 * double(now - m_rowAt) : double(now - m_rowAt);
        m_rowAt = now;
        m_specTimer.start(m_rowPeriod > 0 ? qBound(40, int(m_rowPeriod * 0.85), 400) : SpectrumMs);
        m_seq = qint64(row.value(QLatin1String("seq")).toDouble());
        // the receiver's own word ("Tuned to ...", "No signal ..."): shown once, and not one from before we looked
        const QJsonArray msg = row.value(QLatin1String("msg")).toArray();
        if (msg.size() == 2) {
            const double t = msg.at(0).toDouble();
            if (m_noteTime < 0) {
                m_noteTime = t;
            } else if (t > m_noteTime) {
                m_noteTime = t;
                const QString text = msg.at(1).toString();
                static const QRegularExpression bad(QStringLiteral("^(No |Not |.*outside)"));
                emit note(text, bad.match(text).hasMatch());
            }
        } else if (m_noteTime < 0) {
            m_noteTime = 0;
        }
        emit spectrumRow(row);
    });
}

void Hub::fetchToken(const std::function<void(bool)> &then)
{
    QNetworkReply *reply = m_nam.get(request(m_base + QStringLiteral("/"), 4000));
    connect(reply, &QNetworkReply::finished, this, [this, reply, then] {
        reply->deleteLater();
        m_token.clear();
        if (reply->error() == QNetworkReply::NoError && status(reply) == 200) {
            static const QRegularExpression meta(QStringLiteral("<meta name=\"digi-token\" content=\"([0-9a-f]{16,64})\">"));
            const QRegularExpressionMatch m = meta.match(QString::fromUtf8(reply->read(8192)));
            if (m.hasMatch())
                m_token = m.captured(1);
        }
        then(!m_token.isEmpty());
    });
}

void Hub::lcmd(const QJsonObject &command, const QJSValue &then)
{
    act(QJsonObject{{QStringLiteral("a"), QStringLiteral("lcmd")}, {QStringLiteral("c"), command}}, then);
}

void Hub::act(const QJsonObject &action, const QJSValue &then)
{
    const QString name = action.value(QLatin1String("a")).toString();
    QString key;
    if (name == QLatin1String("lcmd"))
        key = QStringLiteral("lcmd:") + action.value(QLatin1String("c")).toObject().value(QLatin1String("cmd")).toString();
    else if (name == QLatin1String("rx_group") || name == QLatin1String("ham_tune"))
        key = name;
    const Job job{action, then};
    if (!key.isEmpty()) {
        if (m_inflight.contains(key)) {
            m_queue[key].append(job);
            return;
        }
        m_inflight.insert(key);
    }
    post(job, key, 0);
}

void Hub::answer(const Job &job, const QJsonObject &result)
{
    if (!job.then.isCallable() || !m_engine)
        return;
    QJSValue fn = job.then;
    fn.call({m_engine->toScriptValue(result)});
}

void Hub::post(const Job &job, const QString &key, int attempt)
{
    if (m_token.isEmpty()) {
        fetchToken([this, job, key, attempt](bool ok) {
            if (ok) {
                post(job, key, attempt);
                return;
            }
            emit note(QStringLiteral("Spectral's radio server is not running."), true);
            answer(job, QJsonObject{{QStringLiteral("ok"), false}});
            m_queue.remove(key);
            m_inflight.remove(key);
        });
        return;
    }
    QNetworkRequest req = request(m_base + QStringLiteral("/api/do"), 30000);
    req.setHeader(QNetworkRequest::ContentTypeHeader, QByteArrayLiteral("application/json"));
    req.setRawHeader(QByteArrayLiteral("X-Digi-Token"), m_token.toLatin1());
    req.setRawHeader(QByteArrayLiteral("Origin"), m_base.toLatin1());
    QNetworkReply *reply = m_nam.post(req, QJsonDocument(job.action).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, job, key, attempt] {
        reply->deleteLater();
        const int code = status(reply);
        if (code == 403 && attempt == 0) {      // the server was restarted since we read its token: once more
            m_token.clear();
            post(job, key, 1);
            return;
        }
        QJsonObject result{{QStringLiteral("ok"), false}};
        if (code == 200) {
            result = QJsonDocument::fromJson(reply->readAll()).object();
            const QString msg = result.value(QLatin1String("msg")).toString();
            if (!msg.isEmpty())
                emit note(msg, !result.value(QLatin1String("ok")).toBool());
        } else {
            emit note(QStringLiteral("The radio server does not answer."), true);
        }
        done(key);
        answer(job, result);
        QTimer::singleShot(150, this, &Hub::pollState);
    });
}

void Hub::done(const QString &key)
{
    if (key.isEmpty())
        return;
    auto it = m_queue.find(key);
    if (it == m_queue.end() || it->isEmpty()) {
        m_inflight.remove(key);
        return;
    }
    const Job next = it->takeFirst();
    post(next, key, 0);
}

void Hub::get(const QString &path, const QJSValue &then)
{
    if (!path.startsWith(QLatin1String("/api/")))
        return;
    fetchJson(path, [this, then](const QJsonObject &obj) { answer(Job{QJsonObject(), then}, obj); });
}

void Hub::getText(const QString &path, const QJSValue &then)
{
    if (!path.startsWith(QLatin1String("/api/")) || !then.isCallable() || !m_engine)
        return;
    QNetworkReply *reply = m_nam.get(request(m_base + path, 8000));
    connect(reply, &QNetworkReply::finished, this, [this, reply, then] {
        reply->deleteLater();
        QString text;
        if (reply->error() == QNetworkReply::NoError && status(reply) == 200)
            text = QString::fromUtf8(reply->readAll());
        QJSValue fn = then;
        fn.call({m_engine->toScriptValue(text)});
    });
}

void Hub::reloadFavs()
{
    if (m_favsBusy)
        return;
    m_favsBusy = true;
    fetchJson(QStringLiteral("/api/favs"), [this](const QJsonObject &favs) {
        m_favsBusy = false;
        if (favs.isEmpty())
            return;
        m_favs = favs;
        emit favsChanged();
    });
}

void Hub::nudge(double hz)
{
    m_nudge += hz;
    if (!m_nudgeTimer.isActive())
        sendNudge();
}

void Hub::sendNudge()
{
    if (m_nudge == 0)
        return;
    const double d = m_nudge;
    m_nudge = 0;
    lcmd(QJsonObject{{QStringLiteral("cmd"), QStringLiteral("nudge")}, {QStringLiteral("d"), d}});
    m_nudgeTimer.start();
}
