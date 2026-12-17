// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Stephen Paul
//
// Spectral's native window: a proof of concept with two screens, Home and Listen.
// The radio work stays where it is, in Spectral's page server; this is a second face on it, beside the web page.
#include "beeper.h"
#include "dump.h"
#include "hub.h"
#include "icons.h"
#include "pad.h"
#include "prefs.h"
#include "mapview.h"
#include "scope.h"
#include "svgview.h"
#include "waterfall.h"

#include <QDateTime>
#include <QFile>
#include <QGuiApplication>
#include <QIcon>
#include <QJsonDocument>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QScreen>
#include <QStringList>
#include <QTimer>
#include <cstdio>
#include <cstring>

namespace {
const char Usage[] =
    "spectral-native [options]\n"
    "  --hub HOST:PORT   Spectral's page server (default 127.0.0.1:8090, or $SPECTRAL_HUB)\n"
    "  --screen NAME     open on home (default), listen, scan, ham, police, adsb, ais, aprs, sat, sensors, radar, remotes, files, mesh, wifi, net, index or kit\n"
    "  --windowed        an 854x480 window instead of the whole screen\n"
    "  --scale N         the size of everything (default: the desktop's own setting, Xft.dpi / 96)\n"
    "  --gpu             draw with OpenGL (the default where X reports an accelerated GL)\n"
    "  --software        draw with the plain painter, whatever the screen can do\n"
    "  --run SCRIPT      for tests: steps separated by ';' -- wait MS | key NAME [TEXT] | keyrep NAME | keyup NAME | shot FILE |\n"
    "                    dump FILE (what is on screen, as JSON, for the audit) | quit |\n"
    "                    waitfor listening MS (until the receiver is on) | do JSON (one action for the server)\n"
    "  --version\n";

// For tests and pictures: a list of steps, run one after another.
class Script : public QObject
{
public:
    Script(const QString &text, QQuickWindow *window, Pad *pad, Hub *hub)
        : QObject(window), m_steps(text.split(QLatin1Char(';'), Qt::SkipEmptyParts)), m_window(window), m_pad(pad), m_hub(hub)
    {
        QTimer::singleShot(0, this, &Script::next);
    }

private:
    void next()
    {
        if (m_steps.isEmpty())
            return;
        const QString step = m_steps.takeFirst().trimmed();
        const QString word = step.section(QLatin1Char(' '), 0, 0), rest = step.section(QLatin1Char(' '), 1).trimmed();
        int wait = 0;
        if (word == QLatin1String("wait")) {
            wait = rest.toInt();
        } else if (word == QLatin1String("key")) {
            emit m_pad->key(rest.section(QLatin1Char(' '), 0, 0), rest.section(QLatin1Char(' '), 1));
            wait = 120;
        } else if (word == QLatin1String("keyrep")) {           // what a held key sends after its first press
            emit m_pad->key(rest, QString(), true);
            wait = 60;
        } else if (word == QLatin1String("keyup")) {            // the release of a held key (Ham radio's push-to-talk)
            emit m_pad->released(rest);
            wait = 120;
        } else if (word == QLatin1String("waitfor")) {          // "waitfor listening 20000": until that is true, or the time is up
            const QByteArray what = rest.section(QLatin1Char(' '), 0, 0).toLatin1();
            if (m_deadline == 0)
                m_deadline = QDateTime::currentMSecsSinceEpoch() + rest.section(QLatin1Char(' '), 1).toInt();
            if (!m_window->property(what.constData()).toBool() && QDateTime::currentMSecsSinceEpoch() < m_deadline) {
                m_steps.prepend(step);
                wait = 200;
            } else {
                m_deadline = 0;
            }
        } else if (word == QLatin1String("do")) {
            m_hub->act(QJsonDocument::fromJson(rest.toUtf8()).object());
            wait = 300;
        } else if (word == QLatin1String("shot")) {
            const bool ok = m_window->grabWindow().save(rest, nullptr, rest.endsWith(QLatin1String(".jpg")) ? 60 : -1);
            std::fprintf(stderr, "shot %s: %s\n", qPrintable(rest), ok ? "saved" : "FAILED");
        } else if (word == QLatin1String("dump")) {
            const bool ok = dumpWindow(m_window, rest);
            std::fprintf(stderr, "dump %s: %s\n", qPrintable(rest), ok ? "written" : "FAILED");
        } else if (word == QLatin1String("quit")) {
            QCoreApplication::quit();
            return;
        }
        QTimer::singleShot(wait, this, &Script::next);
    }

    QStringList m_steps;
    QQuickWindow *m_window;
    Pad *m_pad;
    Hub *m_hub;
    qint64 m_deadline = 0;
};
}

int main(int argc, char *argv[])
{
    QString hubAddress = qEnvironmentVariable("SPECTRAL_HUB", QStringLiteral("127.0.0.1:8090"));
    QString screen = QStringLiteral("home"), script;
    QByteArray scale = qgetenv("SPECTRAL_NATIVE_SCALE");
    // Drawing: the GPU when the screen really has one. The kit's run script looks that up once with glxinfo and
    // sets SPECTRAL_NATIVE_GPU=1; --gpu and --software say so by hand.
    bool windowed = false, gpu = qEnvironmentVariableIntValue("SPECTRAL_NATIVE_GPU") == 1;
    for (int i = 1; i < argc; i++) {
        const auto value = [&]() -> QString { return i + 1 < argc ? QString::fromLocal8Bit(argv[++i]) : QString(); };
        if (!std::strcmp(argv[i], "--hub")) hubAddress = value();
        else if (!std::strcmp(argv[i], "--screen")) screen = value();
        else if (!std::strcmp(argv[i], "--scale")) scale = value().toLatin1();
        else if (!std::strcmp(argv[i], "--run")) script = value();
        else if (!std::strcmp(argv[i], "--windowed")) windowed = true;
        else if (!std::strcmp(argv[i], "--gpu")) gpu = true;
        else if (!std::strcmp(argv[i], "--software")) gpu = false;
        else if (!std::strcmp(argv[i], "--version")) { std::printf("spectral-native %s (Qt %s)\n", SPECTRAL_NATIVE_VERSION, qVersion()); return 0; }
        else { std::fputs(Usage, !std::strcmp(argv[i], "--help") ? stdout : stderr); return std::strcmp(argv[i], "--help") ? 2 : 0; }
    }
    // Size: the screens scale themselves (qml/Theme.qml) by the desktop's own setting, Xft.dpi / 96: 1.5 on the kit,
    // the same as Spectral's page. Qt's own window scaling is switched off: with the plain painter a fractional
    // scale smears rounded borders, while whole screen pixels stay sharp.
    qputenv("QT_ENABLE_HIGHDPI_SCALING", "0");
    // The plain painter is the right choice where X has no OpenGL of its own: Mesa would then do OpenGL on the
    // processor (llvmpipe), which on this kit cost 66% of a core against 4.5% for the painter. Where X draws on
    // the V3D GPU - the modesetting driver on vc4-kms-v3d - the GPU path is used instead.
    if (!gpu && !qEnvironmentVariableIsSet("QT_QUICK_BACKEND"))
        QQuickWindow::setSceneGraphBackend(QStringLiteral("software"));

    QGuiApplication app(argc, argv);
    QGuiApplication::setApplicationName(QStringLiteral("spectral-native"));
    QGuiApplication::setApplicationDisplayName(QStringLiteral("Spectral"));
    QGuiApplication::setApplicationVersion(QStringLiteral(SPECTRAL_NATIVE_VERSION));
    QGuiApplication::setDesktopFileName(QStringLiteral("spectral-native"));
    // The window's own icon, for the task bar and the window list: Spectral's, the same one its menu entry
    // uses. The theme is asked first so a themed copy wins; the file is the fallback on a kit without one.
    {
        QIcon icon = QIcon::fromTheme(QStringLiteral("spectral"));
        if (icon.isNull())
            icon = QIcon(QStringLiteral("/usr/share/icons/hicolor/scalable/apps/spectral.svg"));
        if (!icon.isNull())
            QGuiApplication::setWindowIcon(icon);
    }

    Hub hub(hubAddress);
    Pad pad;
    qmlRegisterType<Waterfall>("Spectral", 1, 0, "Waterfall");
    qmlRegisterType<MapView>("Spectral", 1, 0, "MapView");
    qmlRegisterType<Scope>("Spectral", 1, 0, "Scope");
    qmlRegisterType<Sweep>("Spectral", 1, 0, "Sweep");
    qmlRegisterType<SvgView>("Spectral", 1, 0, "SvgView");

    QQmlApplicationEngine engine;
    hub.setEngine(&engine);
    engine.addImageProvider(QStringLiteral("icon"), new IconProvider);
    QQmlContext *ctx = engine.rootContext();
    double ui = scale.toDouble();
    if (ui <= 0 && QGuiApplication::primaryScreen())
        ui = QGuiApplication::primaryScreen()->logicalDotsPerInch() / 96.0;
    ui = qBound(1.0, ui > 0 ? ui : 1.0, 4.0);
    ctx->setContextProperty(QStringLiteral("uiScale"), ui);
    ctx->setContextProperty(QStringLiteral("hub"), &hub);
    ctx->setContextProperty(QStringLiteral("pad"), &pad);
    // The Index screen's table: a file of this program (qml/index.json, made from build397/entries.py), read here
    // because QML's own fetch will not open a file inside the program.
    QJsonObject book;
    {
        QFile f(QStringLiteral(":/qml/index.json"));
        if (f.open(QIODevice::ReadOnly))
            book = QJsonDocument::fromJson(f.readAll()).object();
    }
    static Prefs prefs;
    ctx->setContextProperty(QStringLiteral("prefs"), &prefs);
    static Beeper beeper;                                  // the radar's Sound option
    ctx->setContextProperty(QStringLiteral("beeper"), &beeper);
    ctx->setContextProperty(QStringLiteral("indexBook"), book.toVariantMap());
    ctx->setContextProperty(QStringLiteral("startScreen"), (screen == QLatin1String("listen") || screen == QLatin1String("scan") || screen == QLatin1String("ham") || screen == QLatin1String("police") || screen == QLatin1String("adsb") || screen == QLatin1String("ais") || screen == QLatin1String("aprs") || screen == QLatin1String("sat") || screen == QLatin1String("sensors") || screen == QLatin1String("radar") || screen == QLatin1String("remotes") || screen == QLatin1String("files") || screen == QLatin1String("mesh") || screen == QLatin1String("wifi") || screen == QLatin1String("net") || screen == QLatin1String("index") || screen == QLatin1String("kit") || screen == QLatin1String("wardrive")) ? screen : QStringLiteral("home"));
    ctx->setContextProperty(QStringLiteral("startWindowed"), windowed);
    // With another window in front the screens rest (the status line every 5 s, no waterfall). A test script keeps
    // them awake, since a virtual screen has no window manager to make the window active; SPECTRAL_NATIVE_AWAKE=1
    // or =0 holds them awake or resting, for measuring.
    const QByteArray awake = qgetenv("SPECTRAL_NATIVE_AWAKE");
    ctx->setContextProperty(QStringLiteral("awakeMode"), awake == "0" ? QStringLiteral("never")
                            : (awake == "1" || !script.isEmpty()) ? QStringLiteral("always") : QStringLiteral("active"));
    // The window's name. digi-radio and the Select key look for one that starts with "Spectral"; a copy that
    // must not be found (the trial in /opt, or a second window for a test) is started with its own name.
    ctx->setContextProperty(QStringLiteral("startTitle"),
                            qEnvironmentVariableIsSet("SPECTRAL_NATIVE_TITLE")
                                ? qEnvironmentVariable("SPECTRAL_NATIVE_TITLE") : QStringLiteral("Spectral"));
    ctx->setContextProperty(QStringLiteral("drawBackend"), gpu ? QStringLiteral("gpu") : QStringLiteral("software"));
    ctx->setContextProperty(QStringLiteral("appVersion"), QStringLiteral(SPECTRAL_NATIVE_VERSION));
    engine.load(QUrl(QStringLiteral("qrc:/qml/Main.qml")));
    if (engine.rootObjects().isEmpty())
        return 1;
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().constFirst());
    if (!window)
        return 1;
    window->installEventFilter(&pad);
    std::fprintf(stderr, "spectral-native %s: Qt %s, %s, scale %.2f, screen depth %d, server %s\n", SPECTRAL_NATIVE_VERSION, qVersion(),
                 qPrintable(QQuickWindow::sceneGraphBackend().isEmpty() ? QStringLiteral("OpenGL") : QQuickWindow::sceneGraphBackend()),
                 ui, window->screen() ? window->screen()->depth() : 0, qPrintable(hubAddress));
    if (!script.isEmpty())
        new Script(script, window, &pad, &hub);
    return QGuiApplication::exec();
}
