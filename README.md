!!!SLOP WARNING!!!  
!!!RUN AWAY!!!  
!!!SLOP WARNING!!!

Made for Ubuntu to fix something to do with Wayland being a fucking pain in the arse.  
Record screen and audio together.  
Might work on your machine...

-What it do?-  
Capture full monitor, or select a specific program to record the window of it. Supports changing window size during recording.  
Record at 30 or 60 fps.  
Select which monitor you want to record.  
Choose CPU or GPU encoder.  
Choose where you want the videos saved.  
Change your shortcut for record and stop, default is ctrl+R. Has a generic sound play so you can tell.  
Make fuck huge file size mp4 file.  

-Why?-  
Ubuntu screen capture doesn't record the audio, and other screen capture programs seem to have trouble when switching tabs, so I had this slop vibe coded for my personal use when recording non-steam vidya games and Godot engine stuff.  
Made so idiots can use it. Let's get sloppy.


[Download ScreenTake for Ubuntu](https://github.com/crtsdf/ScreenTake-Simple-Screen-Recorder-for-Linux/releases/latest) · [Installation instructions](#ubuntu-installation)

---

# ScreenTake — Simple Screen Recorder for Linux

Version 1.4.2 • Community build • MP4 with H.264 video and stereo AAC computer sound

Record a monitor or window with computer sound. Choose a source, press **Ctrl+R** to start, then press it again to save. The microphone stays off.

[Project on GitHub](https://github.com/crtsdf/ScreenTake-Simple-Screen-Recorder-for-Linux) · [Issue tracker](https://github.com/crtsdf/ScreenTake-Simple-Screen-Recorder-for-Linux/issues)

This is a personal project with no scheduled updates or guaranteed support. Before posting an issue, check that screenshots and diagnostic reports contain no private information.

<details>
<summary>See the recorder and shortcut settings</summary>

![ScreenTake main window with capture, quality, encoder and folder settings](docs/screenshots/main.png)

![Recording shortcut editor with Ctrl+R selected](docs/screenshots/shortcut.png)

</details>

ChatGPT (OpenAI) created ScreenTake and wrote all the application code. It was entirely vibe-coded. The person who requested it described the problem, tested recordings and provided feedback. This is an independent project. GTK, GStreamer, PipeWire and other third-party components come from their respective projects.

## Licence

ScreenTake’s source code and documentation are available under the MIT Licence. See the LICENSE file in the source archive or the copyright file in the installed package documentation. Include the copyright and permission notices when redistributing copies or substantial portions. Third-party libraries, codecs and system sounds retain their own licences.

## Ubuntu installation

Open the supplied .deb in your software installer, or run the following in the download folder.

    sudo apt install ./screentake_1.4.2-1_all.deb

Search for ScreenTake in Applications. To remove the package, run `sudo apt remove screentake`. Uninstalling leaves recordings in your chosen folder. Close any older version before opening a new one. The package is unsigned and has no update service.

## Record a clip

1. ScreenTake starts in **Full monitor** and requests the last approved monitor. Choose screen 1 the first time. Switch to **Window only** to select an application. Monitor capture includes notifications and other visible windows.
2. To change the destination, press **Change…** beside **Save to**. The folder and shortcut preference are stored in the user configuration directory under screentake/settings.json. The default folder is Videos/ScreenTake.
3. Approve desktop sharing if prompted. Use **Change source…** to pick another source. After **Ready to record** appears, press **Start recording** or **Ctrl+R**. Recording starts after the first sound. Sound comes from the default computer output. The microphone is off.
4. Press the shortcut again or **Stop and save**. Wait for the second sound or **Ready to watch**. Use **Open recordings folder** to find the MP4.
5. Press Ctrl+R again for another clip without a new picker. While **Sharing** is shown the video feed stays connected. Between clips ScreenTake discards incoming frames and does not capture audio or write a video. Close ScreenTake to stop sharing and keep your choices. **Release & forget** stops sharing and clears both saved choices.

If capture never starts, ScreenTake stops waiting after eight seconds. If saving stalls for ten seconds, wait for a late finish or use **Close ScreenTake** to abandon the unfinished recording. A .part file may remain. A zero-byte file contains no playable media.

Files use the local date and recording number, for example `ScreenCapture_2026-12-28_0001.mp4`. Each recording uses the lowest free positive number in its folder across all dates. Older names with a time and unfinished .mp4.part files also reserve numbers. Deleting or moving a recording frees its number. Sort by modification time to see recording order. Numbers expand beyond four digits when necessary.

### Protecting recordings

Close the recording window once to finish saving and exit. If saving fails, the window stays open so you can read the error. ScreenTake checks disk space at the start and roughly once a second during capture. It tries to stop and save below 128 MiB free. A sudden write failure can still interrupt a clip.

ScreenTake writes one MP4 file in fragments targeting one second each. After a crash, wait until the recorder has stopped. Make a copy of the unfinished file on a drive with enough space, remove the final `.part` from the copy and try playing it. Keep the original. Some players or editors need the file remuxed first. Very short clips and the last incomplete fragment may be lost. The format does not guarantee recovery after a power failure. It cannot repair old clips that were missing their MP4 metadata.

If a window has an odd width or height, ScreenTake removes the rightmost column or bottom row as needed so the encoder receives even dimensions. For example, 1281 × 721 becomes 1280 × 720.

Each clip keeps the even dimensions of its first frame. Resizing a window fits the new picture inside that frame without stretching it. Black bars can appear when the aspect ratio changes. Stop and start a new recording to use the new dimensions.

### Keyboard shortcut

Click **Change** below the recording button and press a combination. Hold Ctrl or Alt and press a letter, digit or F1–F12. Shift is optional. Check the preview and click **Apply**. Escape cancels. **Reset to Ctrl+R** followed by **Apply** restores the default.

ScreenTake rejects mouse buttons, unmodified typing keys and common shortcuts such as Alt+F4. Other apps can still use the same combination. For example, Ctrl+R reloads a browser page. The desktop controls global shortcuts and may request approval or offer another combination. Check the displayed assignment and use **Desktop…** to configure or retry it. If the status says **in app only**, the shortcut works only when ScreenTake has focus.

Monitor and window choices are restored separately when your desktop supports it. A closed window, changed monitor or revoked permission may require a new selection. If a desktop does not provide restore tokens, both feeds can remain shared during mode switches. ScreenTake labels this state and discards inactive frames.

Full monitor uses a transparent, click-through 4×4 XWayland surface to keep the compositor updating fullscreen games. No red dot is drawn. This runs while the monitor is shared, including between clips, and may increase GPU use. Close the app when finished. With no compatible X display, libX11 or libXext, monitor recording continues without the workaround. If footage freezes, use **Window only**. Keep the selected window open and avoid minimising it. The desktop may show its own privacy indicators.

## Quality and hardware

Hover over **Encoder** for guidance. GPU encoding uses your graphics card and leaves more CPU time for other applications. CPU encoding uses the main processor and may help if the GPU is overloaded.

Compact uses 30 fps. Balanced and High use 60 fps. High preserves more detail and can use several hundred MB per minute. Make a short test before a long recording. Interrupted .mp4.part files may be unplayable.

ScreenTake checks available GStreamer VA-API, NVENC and Quick Sync H.264 encoders using generated frames at startup. New installations start with High quality and CPU encoding. ScreenTake remembers changes to Quality and Encoder immediately. If the saved GPU is unavailable, CPU encoding is used for that session and GPU is retried next time. GPU is optional when a check passes. Its output rate can vary up to the selected rate to avoid encoding repeated frames when busy. The test cannot guarantee every window size or driver will work. If a recording fails, select **CPU only** and start again. High with CPU only uses the 1.2 encoding settings.

**Diagnostics** shows the encoder, desktop, capture counters and latest pipeline result. The local report in the user cache (screentake/latest.txt) is overwritten on the next recording. Repeated frames can be normal. Counters cannot prove that the picture is changing. Review error text for local paths before sharing. No reporting service is connected.

## Other Linux desktops and source

Run `/usr/bin/python3 screentake.py` from the extracted folder. Requires Python 3.9+, PyGObject, GTK 4, GStreamer 1.x introspection and tools, PipeWire, a ScreenCast-capable XDG desktop portal backend and PulseAudio-compatible output monitoring. Install GStreamer base, good, bad, ugly, PipeWire and PulseAudio plugins, including x264enc, voaacenc and h264parse. GPU plugins and video drivers are optional. The sound cues use pw-play and sound-theme-freedesktop. Global shortcuts require a compatible desktop portal and may need the installed desktop entry. There is no separate X11 capture backend.

Tested on Ubuntu with GNOME on Wayland. CPU and VA-API GPU encoding were tested with synthetic footage. Window capture was tested with a real game, and with a window resized several times during recording. Other distributions, desktops and GPU encoders remain unverified.

Run `./build-deb.sh` on a Debian-based build machine with dpkg-deb to create the package in `Releases/1.4.2`. Run `/usr/bin/python3 test_resize.py` for the resize regression test. Optional tests use gst-discoverer-1.0 and avdec_h264. Run `/usr/bin/python3 test_encoders.py` for synthetic encodes or `/usr/bin/python3 test_gui.py` in a graphical session for GUI and portal tests.
