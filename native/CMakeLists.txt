# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
#
# Spectral's native window: a proof of concept (Home and Listen) in C++ and Qt Quick.
# It is a client of the page server (radio_hub.py), like the web page: nothing in the radio engine changes.
cmake_minimum_required(VERSION 3.21)
project(spectral-native VERSION 0.44.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

# Only public Qt API, and the QML is loaded from resources as text (no ahead-of-time compiled QML): a binary built
# against one Qt 6 runs on a newer one. The kit has Qt 6.11; Debian 13 builds with 6.8.
find_package(Qt6 6.4 REQUIRED COMPONENTS Core Gui Network Qml Quick Svg)
# The radar's Sound option writes its beeps straight to ALSA, which the kit already has (libasound2t64, and
# PipeWire in front of it, so the speaker is shared rather than taken). Without it the window still builds and
# every beep is silent - a test build on a machine with no sound card loses nothing else.
find_package(ALSA)

add_executable(spectral-native
  src/main.cpp
  src/hub.cpp src/hub.h
  src/pad.cpp src/pad.h
  src/waterfall.cpp src/waterfall.h
  src/mapview.cpp src/mapview.h
  src/icons.cpp src/icons.h
  src/scope.cpp src/scope.h
  src/beeper.cpp src/beeper.h
  src/dump.cpp src/dump.h
  src/svgview.h
  src/prefs.h
  qml/qml.qrc)
target_compile_definitions(spectral-native PRIVATE SPECTRAL_NATIVE_VERSION="${PROJECT_VERSION}"
  QT_NO_CAST_FROM_ASCII QT_NO_CAST_TO_ASCII)
target_compile_options(spectral-native PRIVATE -Wall -Wextra)
target_link_libraries(spectral-native PRIVATE Qt6::Core Qt6::Gui Qt6::Network Qt6::Qml Qt6::Quick Qt6::Svg)
if(ALSA_FOUND)
  target_compile_definitions(spectral-native PRIVATE SPECTRAL_HAVE_ALSA)
  target_link_libraries(spectral-native PRIVATE ALSA::ALSA)
  message(STATUS "Sound: ALSA found, the radar's Sound option will make sound")
else()
  message(STATUS "Sound: no ALSA, the radar's Sound option will be silent")
endif()
install(TARGETS spectral-native RUNTIME DESTINATION bin)
