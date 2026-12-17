// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
#pragma once
#include <QObject>
#include <QRandomGenerator>
#include <QSettings>
#include <QStringList>

// The window's own settings, kept beside the user's other settings on the kit (QSettings), as the web page keeps
// its own in the browser: which Home tiles are hidden, the screen it opens on, and the waterfall's colours.
// Nothing here belongs to the radio: the kit's own settings are the server's, and this file never holds a secret.
class Prefs : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QStringList hidden READ hidden NOTIFY changed)
    Q_PROPERTY(QString startOn READ startOn NOTIFY changed)
    Q_PROPERTY(QString palette READ palette NOTIFY changed)
    Q_PROPERTY(QString theme READ theme NOTIFY changed)

public:
    explicit Prefs(QObject *parent = nullptr)
        : QObject(parent), m_set(QStringLiteral("digitalis"), QStringLiteral("spectral-native")) {}

    QStringList hidden() const { return m_set.value(QStringLiteral("hidden")).toStringList(); }
    QString startOn() const { return m_set.value(QStringLiteral("startOn"), QStringLiteral("home")).toString(); }
    QString palette() const { return m_set.value(QStringLiteral("palette"), QStringLiteral("spectral")).toString(); }
    QString theme() const { return m_set.value(QStringLiteral("theme"), QStringLiteral("orbiter")).toString(); }   // Orbiter, Cyber or Terminal

    Q_INVOKABLE bool isHidden(const QString &key) const { return hidden().contains(key); }
    Q_INVOKABLE void toggleHidden(const QString &key)
    {
        QStringList h = hidden();
        if (h.contains(key)) h.removeAll(key); else h.append(key);
        m_set.setValue(QStringLiteral("hidden"), h);
        done();
    }
    Q_INVOKABLE void setStartOn(const QString &key) { m_set.setValue(QStringLiteral("startOn"), key); done(); }
    Q_INVOKABLE void setPalette(const QString &key) { m_set.setValue(QStringLiteral("palette"), key); done(); }
    Q_INVOKABLE void setTheme(const QString &key) { m_set.setValue(QStringLiteral("theme"), key); done(); }
    Q_INVOKABLE void reset()                         // only this window's own settings; nothing on the kit
    {
        m_set.clear();
        done();
    }
    // A password for a test credential during a job: from the system's own generator, not a toy one. It is shown
    // on the screen and kept nowhere.
    Q_INVOKABLE QString password(int n) const
    {
        static const QString set = QStringLiteral("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%^&*-_=+");
        const quint32 max = 256 - (256 % quint32(set.size()));
        QString out;
        while (out.size() < n) {
            const quint32 b = QRandomGenerator::system()->generate() & 0xff;
            if (b < max)
                out.append(set.at(int(b % quint32(set.size()))));
        }
        return out;
    }

signals:
    void changed();

private:
    void done() { m_set.sync(); emit changed(); }
    mutable QSettings m_set;
};
