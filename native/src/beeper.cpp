// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#include "beeper.h"

#include <QByteArray>
#include <QVector>
#include <QtMath>
#include <atomic>

#ifdef SPECTRAL_HAVE_ALSA
#include <alsa/asoundlib.h>
#endif

namespace {

constexpr int RATE = 48000;

// Web Audio's exponentialRampToValueAtTime between two values: v0 * (v1/v0)^(u/T), held at v1 after T.
double ramp(double v0, double v1, double u, double T)
{
    if (u <= 0) return v0;
    if (u >= T) return v1;
    return v0 * std::pow(v1 / v0, u / T);
}

// A few milliseconds of raised cosine at each end. The browser started and stopped its oscillators square, which
// clicks; on the kit's own speaker that click is louder than the tone, so it is taken off here.
double edge(int i, int n, int fadeSamples)
{
    if (fadeSamples <= 0) return 1.0;
    if (i < fadeSamples) return 0.5 - 0.5 * std::cos(M_PI * double(i) / fadeSamples);
    if (i >= n - fadeSamples) return 0.5 - 0.5 * std::cos(M_PI * double(n - 1 - i) / fadeSamples);
    return 1.0;
}

void put(QVector<qint16> &buf, int at, double v)
{
    if (at < 0 || at >= buf.size()) return;
    const double s = qBound(-1.0, double(buf.at(at)) / 32767.0 + v, 1.0);
    buf[at] = qint16(qRound(s * 32767.0));
}

// 1200 Hz, 50 ms, gain 0.06 - the page's near-tracker beep.
QVector<qint16> renderBeep()
{
    const int n = int(0.05 * RATE);
    QVector<qint16> buf(n, 0);
    const int fade = int(0.002 * RATE);
    for (int i = 0; i < n; i++)
        put(buf, i, 0.06 * std::sin(2 * M_PI * 1200.0 * i / RATE) * edge(i, n, fade));
    return buf;
}

// The movement chirp: 1500 -> 650 Hz over 0.28 s, gain 0.07 -> 0.001 over 0.32 s, stopping at 0.33 s.
QVector<qint16> renderPing()
{
    const int n = int(0.33 * RATE);
    QVector<qint16> buf(n, 0);
    const int fade = int(0.003 * RATE);
    double phase = 0;
    for (int i = 0; i < n; i++) {
        const double u = double(i) / RATE;
        const double f = ramp(1500.0, 650.0, u, 0.28);
        const double g = ramp(0.07, 0.001, u, 0.32);
        put(buf, i, g * std::sin(phase) * edge(i, n, fade));
        phase += 2 * M_PI * f / RATE;
    }
    return buf;
}

// A HIGH Flock match: 990, 740, 990, 740 Hz at 0, 0.16, 0.38, 0.54 s, each falling 0.07 -> 0.001 over 0.14 s.
QVector<qint16> renderFlock()
{
    const int n = int(0.69 * RATE);
    QVector<qint16> buf(n, 0);
    const double tones[4][2] = {{990, 0.0}, {740, 0.16}, {990, 0.38}, {740, 0.54}};
    const int len = int(0.15 * RATE), fade = int(0.002 * RATE);
    for (const auto &t : tones) {
        const int at = int(t[1] * RATE);
        for (int i = 0; i < len; i++) {
            const double u = double(i) / RATE;
            const double g = ramp(0.07, 0.001, u, 0.14);
            put(buf, at + i, g * std::sin(2 * M_PI * t[0] * i / RATE) * edge(i, len, fade));
        }
    }
    return buf;
}

} // namespace

// ---------------------------------------------------------------------------------------------- the worker
class Beeper::Worker : public QObject
{
    Q_OBJECT
public:
    Worker() : m_wave{renderBeep(), renderPing(), renderFlock()} {}
    ~Worker() override { shut(); }

    std::atomic<int> pending{0};

public slots:
    void open()
    {
        pending.store(0);
#ifdef SPECTRAL_HAVE_ALSA
        if (m_pcm) return;
        // default first, so PipeWire's own route is taken when it is there; then the kit's analogue out by name,
        // then by number. plughw converts rate and format for us.
        static const char *tries[] = {"default", "plughw:CARD=Headphones,DEV=0", "plughw:0,0", "sysdefault"};
        QByteArray why;
        for (const char *dev : tries) {
            snd_pcm_t *h = nullptr;
            int rc = snd_pcm_open(&h, dev, SND_PCM_STREAM_PLAYBACK, 0);
            if (rc < 0) { why += ' ' + QByteArray(dev) + ": " + snd_strerror(rc); continue; }
            rc = snd_pcm_set_params(h, SND_PCM_FORMAT_S16_LE, SND_PCM_ACCESS_RW_INTERLEAVED, 1, RATE, 1, 120000);
            if (rc < 0) { why += ' ' + QByteArray(dev) + " (settings): " + snd_strerror(rc); snd_pcm_close(h); continue; }
            m_pcm = h;
            qInfo("sound: %s", dev);
            return;
        }
        qWarning("sound: no device could be opened -%s", why.constData());
#endif
    }

    void shut()
    {
        pending.store(0);
#ifdef SPECTRAL_HAVE_ALSA
        if (!m_pcm) return;
        snd_pcm_drop(m_pcm);
        snd_pcm_close(m_pcm);
        m_pcm = nullptr;
#endif
    }

    void play(int which)
    {
        const int left = pending.fetch_sub(1) - 1;
        Q_UNUSED(left)
        if (which < 0 || which > 2) return;
#ifdef SPECTRAL_HAVE_ALSA
        if (!m_pcm) return;
        const snd_pcm_state_t was = snd_pcm_state(m_pcm);
        if (was != SND_PCM_STATE_PREPARED && was != SND_PCM_STATE_RUNNING)
            snd_pcm_prepare(m_pcm);
        const QVector<qint16> &w = m_wave[which];
        const qint16 *p = w.constData();
        snd_pcm_uframes_t n = snd_pcm_uframes_t(w.size());
        int retried = 0;
        while (n > 0) {
            const snd_pcm_sframes_t wrote = snd_pcm_writei(m_pcm, p, n);
            if (wrote < 0) {
                if (retried++ > 1) { qWarning("sound: it would not play - %s", snd_strerror(int(wrote))); break; }
                if (snd_pcm_recover(m_pcm, int(wrote), 1) < 0) break;
                continue;
            }
            p += wrote;
            n -= snd_pcm_uframes_t(wrote);
        }
        // These sounds are far shorter than the buffer, and ALSA only starts playing of its own accord once the
        // buffer is full - so a 50 ms beep would sit there in silence. Start it, wait for it out, and leave the
        // device ready for the next one.
        if (snd_pcm_state(m_pcm) == SND_PCM_STATE_PREPARED) snd_pcm_start(m_pcm);
        snd_pcm_drain(m_pcm);
        snd_pcm_prepare(m_pcm);
#else
        Q_UNUSED(which)
#endif
    }

private:
    QVector<qint16> m_wave[3];
#ifdef SPECTRAL_HAVE_ALSA
    snd_pcm_t *m_pcm = nullptr;
#endif
};

// ---------------------------------------------------------------------------------------------- the handle
Beeper::Beeper(QObject *parent) : QObject(parent)
{
    m_worker = new Worker;
    m_worker->moveToThread(&m_thread);
    connect(&m_thread, &QThread::finished, m_worker, &QObject::deleteLater);
    m_thread.start(QThread::LowPriority);
}

Beeper::~Beeper()
{
    QMetaObject::invokeMethod(m_worker, "shut", Qt::BlockingQueuedConnection);
    m_thread.quit();
    m_thread.wait(2000);
}

void Beeper::setEnabled(bool on)
{
    if (on == m_on) return;
    m_on = on;
    QMetaObject::invokeMethod(m_worker, on ? "open" : "shut", Qt::QueuedConnection);
}

void Beeper::fire(int which)
{
    if (!m_on) return;
    if (m_worker->pending.load() > 0) return;          // one at a time: a late beep is worse than a missed one
    m_worker->pending.fetch_add(1);
    QMetaObject::invokeMethod(m_worker, "play", Qt::QueuedConnection, Q_ARG(int, which));
}

void Beeper::beep()  { fire(0); }
void Beeper::ping()  { fire(1); }
void Beeper::flock() { fire(2); }

#include "beeper.moc"
