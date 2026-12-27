#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
cd "$(dirname "$0")"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
id=io.github.crtsdf.screentake
version=1.4.2-1
docs="$stage/usr/share/doc/screentake"
install -Dm755 screentake.py "$stage/usr/bin/screentake"
install -Dm644 local.screentake.Recorder.desktop "$stage/usr/share/applications/local.screentake.Recorder.desktop"
install -Dm644 "$id.metainfo.xml" "$stage/usr/share/metainfo/$id.metainfo.xml"
for size in 16 24 32 48 64 96 128 256 512; do
    install -Dm644 "icons/$size.png" "$stage/usr/share/icons/hicolor/${size}x${size}/apps/$id.png"
done
install -Dm644 README.md "$docs/README.md"
install -Dm644 LICENSE "$docs/copyright"
gzip -9n < CHANGELOG.md > "$docs/changelog.gz"
for name in main shortcut; do
    install -Dm644 "docs/screenshots/$name.png" "$docs/docs/screenshots/$name.png"
done
installed=$(du -sk --apparent-size "$stage/usr" | cut -f1)
mkdir -p "$stage/DEBIAN"
cat > "$stage/DEBIAN/control" <<EOF
Package: screentake
Version: $version
Architecture: all
Maintainer: crtsdf
Installed-Size: $installed
Homepage: https://github.com/crtsdf/ScreenTake-Simple-Screen-Recorder-for-Linux
Section: video
Priority: optional
Depends: python3 (>= 3.9), python3-gi, gir1.2-gtk-4.0, gir1.2-gstreamer-1.0, gstreamer1.0-tools, gstreamer1.0-pipewire, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-plugins-bad, gstreamer1.0-plugins-ugly, gstreamer1.0-pulseaudio | gstreamer1.0-plugins-good, xdg-desktop-portal, pipewire-bin, sound-theme-freedesktop
Recommends: xwayland, libx11-6, libxext6, gstreamer1.0-plugins-extra, pipewire-pulse
Description: ScreenTake — simple screen recorder for Linux
 Record a monitor or window with computer sound to an MP4 file.
 Start and stop clips with a configurable shortcut. Choose from three
 quality presets and use CPU or supported GPU encoding.
 .
 ScreenTake remembers approved sources on supported desktops and
 includes a workaround for frozen fullscreen game footage. Recording
 uses PipeWire and a desktop screen-sharing portal. The microphone stays off.
EOF
chmod 755 "$stage"
mkdir -p Releases/1.4.2
dpkg-deb --root-owner-group --build "$stage" "Releases/1.4.2/screentake_${version}_all.deb"
