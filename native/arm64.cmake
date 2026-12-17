# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
# Cross-build for the kit (arm64) on a Debian 13 x86 machine with multiarch:
#   dpkg --add-architecture arm64 && apt install crossbuild-essential-arm64 qt6-base-dev:arm64 \
#       qt6-declarative-dev:arm64 qt6-svg-dev:arm64 qt6-base-dev-tools qt6-declarative-dev-tools
#   cmake -S . -B build-arm64 -DCMAKE_TOOLCHAIN_FILE=arm64.cmake && cmake --build build-arm64
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR aarch64)
set(CMAKE_C_COMPILER aarch64-linux-gnu-gcc)
set(CMAKE_CXX_COMPILER aarch64-linux-gnu-g++)
set(CMAKE_LIBRARY_ARCHITECTURE aarch64-linux-gnu)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(QT_HOST_PATH /usr)
set(QT_HOST_PATH_CMAKE_DIR /usr/lib/x86_64-linux-gnu/cmake)
set(CMAKE_PREFIX_PATH /usr/lib/aarch64-linux-gnu/cmake)
