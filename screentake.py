#!/usr/bin/python3
# SPDX-License-Identifier: MIT
import os
import shutil
import re
import json
import sys
import time
import threading
import uuid
from pathlib import Path
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gtk, Gst, Gdk

Gst.init(None)
DEST = "org.freedesktop.portal.Desktop"
ROOT = "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"
V = GLib.Variant
VIDEOS = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or Path.home() / "Videos") / "ScreenTake"


TITLE = 'ScreenTake — Simple Screen Recorder for Linux'
VERSION = '1.4.2'
SAVE_TIMEOUT_MS = 10000
MIN_FREE = 128 * 1024 * 1024
CACHE = Path(GLib.get_user_cache_dir()) / 'screentake' / 'latest.txt'
PRESETS = [('Compact', 30, 12000, 26), ('Balanced', 60, 36000, 23), ('High', 60, 80000, 20)]
HARDWARE = ('vah264enc', 'vah264lpenc', 'nvh264enc', 'qsvh264enc')
CPU = 'x264enc'


def encoder_chain(encoder, quality):
    _, fps, kbps, qp = PRESETS[quality]
    if encoder == CPU:
        return ('video/x-raw,format=I420 ! x264enc speed-preset=ultrafast tune=zerolatency '
                f'pass=qual quantizer={qp} bitrate={kbps*5//4} vbv-buf-capacity=1500 '
                f'key-int-max={fps} threads=8')
    if encoder not in HARDWARE:
        raise ValueError('Unknown encoder')
    key = 'key-int-max' if encoder.startswith('va') else 'gop-size'
    tuning = ' target-usage=7 ref-frames=1' if encoder.startswith('va') else ''
    return (f'video/x-raw,format=NV12 ! queue max-size-buffers=3 max-size-bytes=0 '
            f'leaky=downstream ! {encoder} bitrate={kbps} {key}={fps}{tuning}')


def detect_gpu(width, height):
    import subprocess
    notes = []
    for name in HARDWARE:
        factory = Gst.ElementFactory.find(name)
        if not factory:
            continue
        # Keep driver initialisation and timeouts isolated from the GTK process.
        cmd = ['gst-launch-1.0', '-q', 'videotestsrc', 'num-buffers=8', '!',
               f'video/x-raw,width={width},height={height},framerate=60/1', '!', 'videoconvert', '!']
        try:
            r = subprocess.run(cmd + encoder_chain(name, 1).split() + ['!', 'h264parse', '!', 'fakesink'],
                               capture_output=True, timeout=6)
            if r.returncode == 0:
                notes.append(factory.get_metadata('long-name') + f' available at {width} × {height}')
                return name, '\n'.join(notes)
            notes.append(name + ' failed the test encode')
        except (OSError, subprocess.TimeoutExpired) as e:
            notes.append(f'{name} unavailable ({type(e).__name__})')
    return None, '\n'.join(notes) or 'No supported GPU encoder detected. Using CPU.'


def pipeline(filename, video, audio, encoder=CPU, quality=2):
    fps = PRESETS[quality][1]
    # Do not spend GPU time encoding copies while fresh buffers are discarded upstream.
    pacing = 'drop-only=true' if encoder != CPU else ''
    rate = f'[0/1,{fps}/1]' if encoder != CPU else f'{fps}/1'
    convert = 'videoconvert n-threads=4 ! video/x-raw,format=I420 ! videocrop name=trim ! '
    convert += 'videoscale add-borders=true ! capsfilter name=clip_size ! '
    if encoder != CPU:
        convert += 'videoconvert n-threads=4 ! '
    p = Gst.parse_launch(
        'mp4mux name=mux fragment-duration=1000 ! filesink name=file buffer-mode=unbuffered '
        + video + ' ! queue name=incoming max-size-buffers=4 max-size-bytes=0 leaky=downstream '
        f'! videorate name=pace {pacing} skip-to-first=true ! video/x-raw,framerate={rate} '
        '! ' + convert + encoder_chain(encoder, quality) +
        ' ! h264parse ! identity name=encoded silent=true ! queue ! mux.video_0 '
        + audio + ' ! queue name=sound_in ! audioconvert ! audioresample ! audio/x-raw,channels=2,rate=48000 '
        '! voaacenc bitrate=192000 ! aacparse ! identity name=encoded_audio silent=true ! queue ! mux.audio_0')
    # Fragmented MP4 needs a single encoded geometry for the lifetime of each clip.
    locked = False
    def align_size(pad, info):
        nonlocal locked
        event = info.get_event()
        if event.type == Gst.EventType.CAPS:
            size = event.parse_caps().get_structure(0)
            width, height = size.get_value('width'), size.get_value('height')
            trim = pad.get_parent()
            trim.set_properties(right=width % 2, bottom=height % 2)
            if not locked:
                output = trim.get_parent().get_by_name('clip_size')
                output.props.caps = Gst.Caps.from_string(
                    f'video/x-raw,width={max(2,width & ~1)},height={max(2,height & ~1)},pixel-aspect-ratio=1/1')
                locked = True
        return Gst.PadProbeReturn.OK
    p.get_by_name('trim').get_static_pad('sink').add_probe(Gst.PadProbeType.EVENT_DOWNSTREAM, align_size)
    p.get_by_name('file').set_property('location', str(filename))
    return p


CONFIG = Path(GLib.get_user_config_dir()) / 'screentake' / 'settings.json'


def load_settings():
    try:
        settings = json.loads(CONFIG.read_text())
        if isinstance(settings, dict):
            return settings
    except (ValueError, OSError):
        pass
    return {}


def store(settings):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', dir=CONFIG.parent, delete=False) as out:
        temp = Path(out.name)
        json.dump(settings, out)
    temp.replace(CONFIG)


CAPTURE_NAME = re.compile(r'ScreenCapture_\d{4}-\d\d-\d\d_(?:\d\d-\d\d-\d\d_)?([0-9]+)\.mp4(?:\.part)?', re.I)


def reserve(directory):
    # All dates and both filename formats share one numbering pool per folder.
    used = set()
    with os.scandir(directory) as entries:
        for item in entries:
            match = CAPTURE_NAME.fullmatch(item.name)
            if match:
                used.add(int(match[1]))
    prefix = time.strftime('ScreenCapture_%Y-%m-%d_')
    number = 1
    while True:
        while number in used:
            number += 1
        path = directory / f'{prefix}{number:04d}.mp4'
        part = path.with_suffix('.mp4.part')
        try:
            part.touch(exist_ok=False)
        except FileExistsError:
            number += 1
            continue
        if not os.path.lexists(path):
            return path, part
        part.unlink()
        number += 1


def shortcut_connection():
    db = Gio.DBusConnection.new_for_address_sync(
        Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION),
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    try:
        db.call_sync(DEST, ROOT, 'org.freedesktop.host.portal.Registry', 'Register',
                     V('(sa{sv})', ('local.screentake.Recorder', {})), None, Gio.DBusCallFlags.NONE, 3000, None)
    except GLib.Error:
        pass  # Some desktops already associate the application with its launcher.
    return db


def cue(name, then=None):
    def play():
        import subprocess
        try:
            subprocess.run(['pw-play', '/usr/share/sounds/freedesktop/stereo/device-' + name + '.oga'],
                           timeout=2, check=True)
        except (OSError, subprocess.SubprocessError) as e:
            print('Sound cue unavailable', e, file=sys.stderr)
        finally:
            if then:
                GLib.idle_add(then)
    threading.Thread(target=play, daemon=True).start()


KEYS = 'org.freedesktop.portal.GlobalShortcuts'


DEFAULT_KEY = 'CTRL+r'
MODIFIERS = [('CTRL', Gdk.ModifierType.CONTROL_MASK), ('ALT', Gdk.ModifierType.ALT_MASK),
             ('SHIFT', Gdk.ModifierType.SHIFT_MASK)]
RESERVED = {'CTRL+' + c for c in 'acdfhlnopqstvwxyz'}
RESERVED.update({'CTRL+SHIFT+' + c for c in 'cnpqrtvwz'})
RESERVED.update({'ALT+F4', 'ALT+F2', 'ALT+F1', 'CTRL+F4', 'CTRL+ALT+l',
                 'CTRL+ALT+t', 'CTRL+ALT+d', 'CTRL+ALT+r', 'ALT+SHIFT+F4'})


def validate_key(text):
    parts = text.split('+')
    key = parts.pop()
    mods = [name for name, flag in MODIFIERS if name in parts]
    if len(parts) != len(mods) or not re.fullmatch(r'[a-z0-9]|F(?:[1-9]|1[0-2])', key):
        raise ValueError('Use a letter, number or F1–F12 with Ctrl or Alt.')
    if 'CTRL' not in mods and 'ALT' not in mods:
        raise ValueError('Hold Ctrl or Alt as well. Try Ctrl+Shift+K.')
    combo = '+'.join(mods + [key])
    if (combo in RESERVED or ('ALT' in mods and key in ('F4','F2')) or
            ('CTRL' in mods and 'ALT' in mods and key.startswith('F'))):
        raise ValueError('That combination is commonly reserved. Try Ctrl+Shift+K.')
    return combo


def shortcut_label(combo):
    return combo.replace('CTRL', 'Ctrl').replace('ALT', 'Alt').replace('SHIFT', 'Shift')[:-1] + combo[-1].upper()


def accelerator(combo):
    return combo.replace('CTRL+', '<Control>').replace('ALT+', '<Alt>').replace('SHIFT+', '<Shift>')


def portal_key(description):
    # Portals return a human-readable label, sometimes in GTK accelerator syntax.
    text = description.strip().lower().removeprefix('press ').replace('control', 'ctrl').replace('primary', 'ctrl')
    text = text.replace('<', '').replace('>', '+').replace(' ', '')
    parts = text.split('+')
    last = parts.pop()
    return validate_key('+'.join([p.upper() for p in parts] + [last.upper() if len(last)>1 else last]))


class Shortcut:
    """Portal session lasts only while this application is running."""
    def __init__(self, db, toggle, notify):
        self.db, self.toggle, self.notify = db, toggle, notify
        self.session = self.request = None
        self.active = False
        self.last = 0
        try:
            self.preferred = validate_key(str(load_settings().get('shortcut', DEFAULT_KEY)))
        except ValueError:
            self.preferred = DEFAULT_KEY
        self.rebinding = False
        self.listener = db.signal_subscribe(DEST, KEYS, None, ROOT, None,
            Gio.DBusSignalFlags.NONE, self.signal)

    def signal(self, db, sender, path, interface, signal, params):
        args = params.unpack()
        if args[0] != self.session:
            return
        if signal == 'ShortcutsChanged':
            self.show(args[1])
        elif signal == 'Activated' and self.active and args[1] == 'toggle' and time.monotonic() - self.last > .4:
            self.last = time.monotonic()
            self.toggle()

    def show(self, entries):
        for name, options in entries:
            if name == 'toggle' and options.get('trigger_description'):
                try:
                    actual = portal_key(options['trigger_description'])
                except ValueError:
                    self.close()
                    self.notify('In app only · ' + shortcut_label(self.preferred))
                    return
                self.active = True
                self.notify('Global shortcut  ·  ' + shortcut_label(actual))
                if self.rebinding and actual != self.preferred:
                    self.rebinding = False
                    self.enable()
                self.rebinding = False
                return
        self.active = False
        self.notify(shortcut_label(self.preferred) + ' · in app only')

    def enable(self):
        if self.request:
            return
        if self.session:
            try:
                self.db.call_sync(DEST, ROOT, KEYS, 'ConfigureShortcuts',
                    V('(osa{sv})', (self.session, '', {})), None, Gio.DBusCallFlags.NONE, 3000, None)
                return
            except GLib.Error:
                self.close()
        self.notify('Setting up shortcut…')
        self.ask('CreateSession', '', (), {'session_handle_token': V('s', 'k'+uuid.uuid4().hex)})

    def ask(self, method, sig, args, options):
        token = 'k'+uuid.uuid4().hex
        options['handle_token'] = V('s', token)
        sender = self.db.get_unique_name()[1:].replace('.', '_')
        path = f'{ROOT}/request/{sender}/{token}'
        self.request = self.db.signal_subscribe(DEST, 'org.freedesktop.portal.Request', 'Response',
            path, None, Gio.DBusSignalFlags.NONE, self.response, method)
        try:
            self.db.call_sync(DEST, ROOT, KEYS, method, V('('+sig+'a{sv})', args+(options,)),
                              None, Gio.DBusCallFlags.NONE, 5000, None)
        except GLib.Error as e:
            self.close()
            self.notify(shortcut_label(self.preferred) + ' · in app only')
            print(e, file=sys.stderr)

    def response(self, db, sender, path, interface, signal, params, method):
        if not self.request:
            return
        db.signal_unsubscribe(self.request)
        self.request = None
        code, data = params.unpack()
        if code:
            self.close()
            self.notify(shortcut_label(self.preferred) + ' · in app only')
        elif method == 'CreateSession':
            self.session = data['session_handle']
            self.ask('ListShortcuts', 'o', (self.session,), {})
        else:
            entries = data.get('shortcuts', [])
            if method == 'ListShortcuts' and not any(k == 'toggle' for k, _ in entries):
                item = ('toggle', {'description': V('s', 'Start or stop recording'),
                                   'preferred_trigger': V('s', self.preferred)})
                self.ask('BindShortcuts', 'oa(sa{sv})s', (self.session, [item], ''), {})
            else:
                self.show(entries)

    def close(self):
        if self.request:
            self.db.signal_unsubscribe(self.request)
            self.request = None
        if self.session:
            self.db.call(DEST, self.session, 'org.freedesktop.portal.Session', 'Close', None,
                         None, Gio.DBusCallFlags.NONE, 5000, None, None)
        self.session = None
        self.active = False


class MonitorRefresh:
    """Request compositor redraws with a transparent, click-through XWayland surface."""
    def __init__(self, position):
        import ctypes as c
        lib = c.CDLL('libX11.so.6')
        ext = c.CDLL('libXext.so.6')
        P, U, I = c.c_void_p, c.c_ulong, c.c_int
        def bind(fn, result, *args):
            fn.restype, fn.argtypes = result, args
            return fn
        self.d = bind(lib.XOpenDisplay, P, P)(None)
        if not self.d:
            raise RuntimeError('XWayland unavailable')
        root = bind(lib.XDefaultRootWindow, U, P)(self.d)
        class Visual(c.Structure):
            _fields_ = [('visual', P), ('id', U), ('screen', I), ('depth', I), ('kind', I),
                        ('red', U), ('green', U), ('blue', U), ('entries', I), ('bits', I)]

        class Attr(c.Structure):
            _fields_ = [('background_pixmap', U), ('background_pixel', U), ('border_pixmap', U),
                        ('border_pixel', U), ('gravity', I*3), ('planes', U*2), ('save_under', I),
                        ('masks', c.c_long*2), ('override_redirect', I), ('colormap', U), ('cursor', U)]

        self.disconnect = bind(lib.XCloseDisplay,I,P)
        screen = bind(lib.XDefaultScreen,I,P)(self.d)
        visual = Visual()
        if not bind(lib.XMatchVisualInfo,I,P,I,I,I,P)(self.d,screen,32,4,c.byref(visual)):
            self.disconnect(self.d)
            raise RuntimeError('No transparent X11 visual')
        cmap = bind(lib.XCreateColormap,U,P,U,P,I)(self.d,root,visual.visual,0)
        attrs = Attr(override_redirect=1, colormap=cmap, background_pixel=0, border_pixel=0)
        mask = (1<<1) | (1<<3) | (1<<9) | (1<<13)
        self.win = bind(lib.XCreateWindow,U,P,U,I,I,I,I,I,I,I,P,U,P)(
            self.d,root,*position,4,4,0,32,1,visual.visual,mask,c.byref(attrs))
        bind(ext.XShapeCombineRectangles,None,P,U,I,I,I,P,I,I,I)(self.d,self.win,2,0,0,None,0,0,0)
        bind(lib.XMapRaised,I,P,U)(self.d,self.win)
        self.raise_win = bind(lib.XRaiseWindow,I,P,U)
        self.clear = bind(lib.XClearWindow,I,P,U)
        self.flush = bind(lib.XFlush,I,P)
        self.flush(self.d)
        self.frame = 0
        self.source = GLib.timeout_add(16, self.paint)

    def paint(self):
        self.frame += 1
        if self.frame % 30 == 0:
            self.raise_win(self.d,self.win)
        self.clear(self.d,self.win)
        self.flush(self.d)
        return True

    def close(self):
        GLib.source_remove(self.source)
        self.disconnect(self.d)


class Recorder(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=TITLE, resizable=False)
        self.db = shortcut_connection()
        self.close_after_save = self.low_space = False
        self.auto_select = app.get_application_id() == 'local.screentake.Recorder'
        self.parked = self.position = None
        self.restore = False
        self.session = self.pipe = self.fd = self.request = self.closed_id = None
        self.state = 'idle'
        self.connect("close-request", self.close_window)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(box, 'set_margin_' + side)(26)
        self.set_child(box)
        self.status = Gtk.Label(label="Ready to record")
        self.status.add_css_class('title-2')
        self.timer = Gtk.Label()
        self.timer.set_markup('<span size="30000" font_family="monospace">00:00:00</span>')
        self.info = Gtk.Label(label="Choose a monitor when prompted. Everything on it\nwill be recorded, even when you switch windows.",
                              wrap=True, max_width_chars=48, justify=Gtk.Justification.CENTER, selectable=True)
        self.refresh = None
        self.refresh_note = 'Off'
        self.feed = self.sink = self.target = None
        self.ready = self.checked_gpu = False
        self.audio_source = 'pulsesrc device=@DEFAULT_MONITOR@ provide-clock=false'
        self.choosing = False
        saved = load_settings().get('directory')
        self.directory = Path(saved) if isinstance(saved, str) and Path(saved).is_absolute() else VIDEOS
        self.mode = Gtk.DropDown.new_from_strings([
            'Full monitor', 'Window only'])
        self.mode.set_selected(0)
        self.mode.connect('notify::selected', self.switch_mode)
        self.describe()
        self.button = Gtk.Button(label='Start recording')
        self.button.set_size_request(350, 48)
        self.button.add_css_class('suggested-action')
        self.button.connect('clicked', self.click)
        folder = Gtk.Button(label='Open recordings folder')
        self.folder = folder
        folder.connect('clicked', self.open_folder)
        self.gpu = None
        self.probe = 'Checking hardware…'
        self.quality = Gtk.DropDown.new_from_strings([f'{name}  ·  {fps} fps' for name, fps, *_ in PRESETS])
        names = [preset[0] for preset in PRESETS]
        saved_quality = load_settings().get('quality')
        self.quality.set_selected(names.index(saved_quality) if saved_quality in names else 2)
        self.quality.connect('notify::selected', self.save_preference)
        self.engine = Gtk.DropDown.new_from_strings(['CPU only', 'GPU'])
        self.engine.set_tooltip_text(
            'GPU uses your graphics card to save video. It leaves more CPU power for other apps.\n'
            'CPU uses your main processor. Try it if GPU recording stutters or is unavailable.')
        self.engine.set_sensitive(False)
        self.hardware = Gtk.Label(label=self.probe, wrap=True, max_width_chars=44)
        self.hardware.add_css_class('dim-label')
        grid = Gtk.Grid(column_spacing=16, row_spacing=8)
        for i, (name, control) in enumerate([('Capture', self.mode), ('Quality', self.quality), ('Encoder', self.engine)]):
            label = Gtk.Label(label=name, xalign=0)
            label.set_mnemonic_widget(control)
            if control is self.engine:
                label.set_tooltip_text(self.engine.get_tooltip_text())
            control.set_hexpand(True)
            grid.attach(label, 0, i, 1, 1)
            grid.attach(control, 1, i, 1, 1)
        self.destination = Gtk.Label(xalign=0, ellipsize=2, max_width_chars=28)
        self.update_folder()
        change = Gtk.Button(label='Change…')
        change.connect('clicked', self.choose_folder)
        dest = Gtk.Box(spacing=6)
        self.destination.set_hexpand(True)
        dest.append(self.destination)
        dest.append(change)
        grid.attach(Gtk.Label(label='Save to', xalign=0), 0, 3, 1, 1)
        grid.attach(dest, 1, 3, 1, 1)
        self.choose = Gtk.Button(label='Choose source…')
        self.choose.connect('clicked', self.select_source)
        self.release = Gtk.Button(label='Release')
        self.release.connect('clicked', self.release_all)
        self.release.set_tooltip_text('Stop sharing and forget both saved choices.')
        row = Gtk.Box(spacing=6)
        self.choose.set_hexpand(True)
        row.append(self.choose)
        row.append(self.release)
        grid.insert_row(1)
        grid.attach(row, 0, 1, 2, 1)
        self.source_label = Gtk.Label()
        self.source_label.add_css_class('dim-label')
        self.controls = grid
        self.status.set_text('Choose a source')
        self.refresh_source()
        self.key_button = Gtk.Button(label='Enable global Ctrl+R')
        self.key_button.add_css_class('flat')
        self.keys = Shortcut(self.db, self.toggle, self.shortcut_status)
        self.key_button.connect('clicked', self.edit_shortcut)
        self.key_button.set_tooltip_text('Change the keyboard shortcut for starting and stopping a recording.')
        self.desktop_keys = Gtk.Button(label='Desktop…', css_classes=['flat'])
        self.desktop_keys.set_tooltip_text('Configure the global assignment in desktop settings.')
        self.desktop_keys.connect('clicked', lambda *_: self.keys.enable())
        self.key_row = Gtk.Box(spacing=4)
        self.key_button.set_hexpand(True)
        self.key_row.append(self.key_button)
        self.key_row.append(self.desktop_keys)
        self.key_button.set_label('Change shortcut  ·  ' + shortcut_label(self.keys.preferred))
        action = Gio.SimpleAction.new('toggle', None)
        action.connect('activate', self.toggle)
        self.add_action(action)
        app.set_accels_for_action('win.toggle', [accelerator(self.keys.preferred)])
        if app.get_application_id() == 'local.screentake.Recorder':
            GLib.idle_add(self.keys.enable)

        links = Gtk.Box(spacing=8, homogeneous=True)
        for name, callback in [('Diagnostics', self.diagnostics), ('About', self.about)]:
            link = Gtk.Button(label=name)
            link.add_css_class('flat')
            link.connect('clicked', callback)
            links.append(link)
        for w in (self.status, self.timer, Gtk.Label(label='MP4   •   Computer sound   •   Microphone off'),
                  grid, self.source_label, self.hardware, self.info, self.button, self.key_row, folder, links):
            box.append(w)
        self.button.set_sensitive(False)
        monitors = self.get_display().get_monitors()
        sizes = [(1280, 720)]
        for i in range(monitors.get_n_items()):
            monitor = monitors.get_item(i)
            rect, scale = monitor.get_geometry(), monitor.get_scale_factor()
            sizes.append((rect.width * scale, rect.height * scale))
        threading.Thread(target=self.check_gpu, args=max(sizes, key=lambda pair: pair[0]*pair[1]), daemon=True).start()
        GLib.timeout_add(250, self.tick)

    def edit_shortcut(self, *_):
        if self.choosing or self.state != 'idle':
            return
        self.choosing = True
        window = Gtk.Window(title='Recording shortcut', transient_for=self, modal=True, resizable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for side in ('top','bottom','start','end'):
            getattr(box,'set_margin_'+side)(22)
        window.set_child(box)
        box.append(Gtk.Label(label='Press a new keyboard shortcut', css_classes=['title-3']))
        preview = Gtk.Label(label=shortcut_label(self.keys.preferred), css_classes=['title-1'])
        box.append(preview)
        note = Gtk.Label(wrap=True, max_width_chars=46, justify=Gtk.Justification.CENTER,
                         label='Hold Ctrl or Alt and press a letter, number or F1–F12. Shift is optional. Escape cancels.')
        box.append(note)
        box.append(Gtk.Label(wrap=True, max_width_chars=46, justify=Gtk.Justification.CENTER,
                             label='Global shortcuts can override other apps. Your desktop may ask for approval.'))
        row = Gtk.Box(spacing=8, homogeneous=True)
        box.append(row)
        reset = Gtk.Button(label='Reset to Ctrl+R')
        cancel = Gtk.Button(label='Cancel')
        save = Gtk.Button(label='Apply', css_classes=['suggested-action'])
        for b in (reset,cancel,save):
            row.append(b)
        choice = self.keys.preferred

        def select(value):
            nonlocal choice
            try:
                choice = validate_key(value)
            except ValueError as e:
                preview.set_text('Choose another')
                note.set_text(str(e))
                save.set_sensitive(False)
                return
            preview.set_text(shortcut_label(choice))
            note.set_text('Ctrl+R also means Reload in browsers.' if choice == DEFAULT_KEY else
                          'Press Apply to request this shortcut.')
            save.set_sensitive(True)

        def pressed(controller, key, code, state):
            if key == Gdk.KEY_Escape:
                window.close()
                return True
            name = Gdk.keyval_name(Gdk.keyval_to_lower(key)) or ''
            if name.startswith(('Control_', 'Shift_', 'Alt_', 'Super_', 'Meta_')):
                return True
            if state & (Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK | Gdk.ModifierType.HYPER_MASK):
                select('unsupported')
            elif key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Return, Gdk.KEY_space) and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
                return False
            else:
                select('+'.join([n for n,mask in MODIFIERS if state & mask] + [name]))
            return True

        def apply(*_):
            try:
                store(dict(load_settings(), shortcut=choice))
            except OSError as e:
                note.set_text(str(e))
                return
            self.keys.close()
            self.keys.preferred = choice
            self.keys.rebinding = True
            window.close()
            self.keys.enable()

        events = Gtk.EventControllerKey()
        events.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        events.connect('key-pressed', pressed)
        window.add_controller(events)
        window.connect('close-request', lambda *_: setattr(self, 'choosing', False))
        reset.connect('clicked', lambda *_: select(DEFAULT_KEY))
        cancel.connect('clicked', lambda *_: window.close())
        save.connect('clicked', apply)
        window.present()

    def shortcut_status(self, text):
        self.key_button.set_label('Change  ·  ' + text)
        self.desktop_keys.set_sensitive(not bool(self.keys.request))
        self.key_button.set_sensitive(not bool(self.keys.request))
        self.get_application().set_accels_for_action('win.toggle', [] if self.keys.active else [accelerator(self.keys.preferred)])

    def toggle(self, *_):
        if self.state in ('idle', 'live') and self.button.get_sensitive() and not self.choosing:
            self.click()

    def choose_folder(self, *_):
        picker = Gtk.FileChooserNative.new('Save recordings in', self,
            Gtk.FileChooserAction.SELECT_FOLDER, 'Choose folder', 'Cancel')
        self.choosing = True
        self.picker = picker
        if self.directory.exists():
            picker.set_current_folder(Gio.File.new_for_path(str(self.directory)))
        picker.connect('response', self.folder_chosen)
        picker.show()

    def folder_chosen(self, picker, response):
        self.choosing = False
        if response == Gtk.ResponseType.ACCEPT:
            try:
                path = picker.get_file().get_path()
                if not path or not os.access(path, os.W_OK | os.X_OK):
                    raise OSError('Choose a writable local folder.')
                store(dict(load_settings(), directory=path))
                self.directory = Path(path)
                self.update_folder()
                self.describe()
            except OSError as e:
                self.info.set_text(str(e))
        picker.destroy()
        self.picker = None

    def update_folder(self):
        self.destination.set_text(str(self.directory))
        self.destination.set_tooltip_text(str(self.directory))

    def ensure_folder(self):
        if self.directory == VIDEOS:
            self.directory.mkdir(parents=True, exist_ok=True)
        if not self.directory.is_dir() or not os.access(self.directory, os.W_OK | os.X_OK):
            raise OSError('Save folder unavailable. Choose another folder or reconnect the drive.')

    def refresh_source(self):
        ready = self.feed is not None and self.ready
        self.choose.set_label('Change source…' if self.feed else 'Choose source…')
        self.release.set_label('Release & forget')
        self.release.set_sensitive(bool(self.feed or self.parked or any(k in load_settings() for k in ('monitor_token', 'window_token'))))
        self.source_label.set_text((self.source_name if ready else 'No source selected') + ('  ·  2 sources shared' if self.parked and ready else ('  ·  Other source shared' if self.parked else '')))
        self.button.set_sensitive(ready and self.state == 'idle' and self.checked_gpu)
        self.choose.set_sensitive(self.checked_gpu)

    def remember(self, token):
        settings = load_settings()
        key = 'window_token' if self.mode.get_selected() else 'monitor_token'
        if token:
            settings[key] = token
        else:
            settings.pop(key, None)
        store(settings)

    def switch_mode(self, *_):
        if self.state != 'idle':
            return
        previous, self.parked = self.parked, None
        # When the portal remembers this source, close it instead of holding a second feed.
        old_key = "monitor_token" if self.mode.get_selected() else "window_token"
        if self.feed and load_settings().get(old_key):
            self.release_session()
        if self.feed:
            if self.refresh:
                self.refresh.close()
                self.refresh = None
            self.refresh_note = 'Off'
            self.parked = (self.feed, self.fd, self.session, self.closed_id,
                           self.sink, self.base_name, self.position)
            self.sink = self.feed = self.fd = self.session = self.closed_id = None
            self.ready = False
        if previous:
            (self.feed, self.fd, self.session, self.closed_id,
             self.sink, self.source_name, self.position) = previous
            self.base_name = self.source_name
            self.state = 'select'
            self.controls.set_sensitive(False)
            self.status.set_text('Resuming source…')
            self.refresh_source()
            if self.position is not None:
                self.enable_refresh(self.position)
            GLib.timeout_add(7000, self.feed_timeout, self.feed)
            self.feed.set_state(Gst.State.PLAYING)
        else:
            self.refresh_source()
            self.describe()
            if self.auto_select and self.checked_gpu:
                self.select_source(restore=True)

    def drop_parked(self):
        if self.parked:
            feed, fd, session, closed, *_ = self.parked
            self.parked = None
            if closed:
                self.db.signal_unsubscribe(closed)
            self.disconnect_feed(feed, fd, session)
            self.refresh_source()

    def release_all(self, *_):
        self.drop_parked()
        self.deselect()
        settings = load_settings()
        for key in ('monitor_token','window_token'):
            settings.pop(key, None)
        try:
            store(settings)
            self.refresh_source()
        except OSError as e:
            self.info.set_text('Sharing stopped. Could not forget saved sources. ' + str(e))

    def deselect(self, *_):
        if self.state != 'idle':
            return
        self.release_session()
        self.refresh_source()
        self.status.set_text('Choose a source')
        self.describe()

    def enable_refresh(self, position):
        try:
            self.refresh = MonitorRefresh(position)
            self.refresh_note = 'Transparent redraw enabled'
        except (OSError, RuntimeError, AttributeError) as error:
            self.refresh_note = str(error)

    def connect_feed(self, video, name):
        self.feed = Gst.parse_launch(video + ' ! video/x-raw ! appsink name=frames sync=false '
                                    'emit-signals=true max-buffers=1 drop=true enable-last-sample=false')
        self.base_name = self.source_name = name
        self.status.set_text('Checking video…')
        self.info.set_text('Waiting for the first frame. Keep the selected screen visible.')
        self.sink = self.feed.get_by_name('frames')
        self.sink.connect('new-sample', self.frame)
        bus = self.feed.get_bus()
        bus.add_signal_watch()
        bus.connect('message', self.feed_message)
        GLib.timeout_add(7000, self.feed_timeout, self.feed)
        self.feed.set_state(Gst.State.PLAYING)

    def frame(self, sink):
        sample = sink.emit('pull-sample')
        if sample is None or sink != self.sink:
            return Gst.FlowReturn.OK
        if not self.ready:
            self.ready = True
            GLib.idle_add(self.feed_ready, sink, sample.get_caps())
        target = self.target
        if target is not None:
            buf = sample.get_buffer()
            # Preserve the video layout but timestamp against this clip's own clock.
            fresh = buf.copy_region(Gst.BufferCopyFlags.MEMORY | Gst.BufferCopyFlags.META, 0, buf.get_size())
            target.emit('push-sample', Gst.Sample.new(fresh, sample.get_caps(), None, None))
        return Gst.FlowReturn.OK

    def feed_ready(self, sink, caps):
        if sink != self.sink or self.state != 'select':
            return
        size = caps.get_structure(0)
        self.source_name += f"  ·  {size.get_value('width')} × {size.get_value('height')}  ·  Sharing"
        self.state = 'idle'
        self.controls.set_sensitive(True)
        self.refresh_source()
        self.status.set_text('Ready to record')
        self.info.set_text('Use Start recording or your shortcut. Close to keep saved choices. Release & forget clears both.')

    def feed_timeout(self, feed):
        if self.feed is feed and not self.ready:
            self.finish('No video received', 'Try selecting the monitor with the game in the background, or choose Window only.')

    def feed_message(self, bus, msg):
        if self.parked and bus == self.parked[0].get_bus() and msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            self.drop_parked()
            return
        if self.feed and bus == self.feed.get_bus() and msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            self.lost()

    def begin_capture(self, feed):
        if self.state != 'starting' or self.feed is not feed:
            return
        try:
            self.start('appsrc name=clip is-live=true format=time do-timestamp=true max-buffers=3 '
                       'max-bytes=0 leaky-type=downstream', self.audio_source)
        except Exception as e:
            self.finish('Could not start', str(e))

    def check_gpu(self, width, height):
        try:
            result = detect_gpu(width, height)
        except Exception as e:
            result = None, 'Hardware test failed. ' + str(e)
        GLib.idle_add(self.checked, *result)

    def checked(self, gpu, note):
        self.gpu, self.probe = gpu, note
        prefer_gpu = load_settings().get('encoder') == 'GPU'
        self.engine.set_selected(int(bool(gpu) and prefer_gpu))
        self.engine.set_sensitive(bool(gpu))
        self.engine.connect('notify::selected', self.save_preference)
        self.update_engine()
        if prefer_gpu and not gpu:
            self.hardware.set_text('GPU unavailable · Using CPU for this session')
        self.checked_gpu = True
        self.refresh_source()
        if self.auto_select and self.get_visible():
            self.select_source(restore=True)

    def save_preference(self, control, *_):
        settings = load_settings()
        if control is self.engine:
            self.update_engine()
            settings['encoder'] = 'GPU' if control.get_selected() else 'CPU'
        else:
            settings['quality'] = PRESETS[control.get_selected()][0]
        try:
            store(settings)
        except OSError as error:
            self.info.set_text(f'Could not save your preference. {error}')

    def update_engine(self, *_):
        self.encoder = self.gpu if self.gpu and self.engine.get_selected() else CPU
        self.hardware.set_text('CPU  ·  x264' if self.encoder == CPU else 'GPU  ·  ' + self.encoder)

    def about(self, *_):
        dialog = Gtk.AboutDialog(transient_for=self, modal=True, program_name='ScreenTake',
            version=VERSION, logo_icon_name='io.github.crtsdf.screentake',
            website='https://github.com/crtsdf/ScreenTake-Simple-Screen-Recorder-for-Linux',
            website_label='ScreenTake on GitHub',
            license_type=Gtk.License.MIT_X11,
            copyright='Copyright (c) 2026 crtsdf',
            comments='Simple Screen Recorder for Linux\n\n'
                     'ScreenTake was created and coded entirely by ChatGPT (OpenAI). '
                     'It was 100% vibe-coded. The person who requested it described the problem, '
                     'tested recordings and gave feedback. ChatGPT wrote all the application code.\n\n'
                     'An independent project built with Python, GTK, GStreamer and PipeWire.',
            authors=['ChatGPT (OpenAI)'])
        dialog.present()

    def diagnostics(self, *_):
        dialog = Gtk.Window(title='ScreenTake diagnostics', transient_for=self, modal=True,
                            default_width=470, default_height=390)
        try:
            last = CACHE.read_text()[:4000]
        except OSError:
            last = 'No recording report yet.'
        text = (f'ScreenTake {VERSION}  •  {Gst.version_string()}\n'
                f"{os.getenv('XDG_CURRENT_DESKTOP', 'Unknown desktop')}  •  {os.getenv('XDG_SESSION_TYPE', 'Unknown session')}\n"
                f'{self.probe}\nSelected encoder  ·  {self.encoder}\n\n'
                'Latest recording attempt\n' + last +
                '\n\nRepeated frames are normal on a still desktop. Incoming buffers can also contain the same picture. '
                'If games freeze, try Window only. For encoder errors try CPU only. '
                'This report stays on this computer.')
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(box, 'set_margin_' + side)(18)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(Gtk.Label(label=text, selectable=True, wrap=True, xalign=0, yalign=0))
        box.append(scroll)
        copy = Gtk.Button(label='Copy report')
        def copy_report(button):
            self.get_clipboard().set(text)
            button.set_label('Copied')
        copy.connect('clicked', copy_report)
        box.append(copy)
        dialog.set_child(box)
        dialog.present()

    def report(self, title, detail):
        pace = self.pipe.get_by_name('pace')
        counts = [pace.get_property(k) for k in ('in', 'out', 'duplicate', 'drop')]
        caps = self.pipe.get_by_name('clip_size').get_static_pad('src').get_current_caps()
        size = 'Unknown size'
        if caps:
            st = caps.get_structure(0)
            size = f"{st.get_value('width')} × {st.get_value('height')}"
        duration = time.monotonic() - self.started
        frames = self.pipe.get_by_name('encoded').get_property('stats').get_value('num-buffers')
        summary = (f'{title}  •  {duration:.1f} s\n{self.mode.get_selected_item().get_string()}\n'
                   f'{size}  •  {self.quality.get_selected_item().get_string()}  •  {self.encoder}\n'
                   f'Encoded frames  {frames}  •  {frames/max(duration,0.01):.1f} fps including save time\n'
                   f'Monitor refresh  {self.refresh_note}\n'
                   f'Incoming buffers  {sum(self.rates.values())}\n'
                   f'After queue  {counts[0]}  •  Output  {counts[1]}\n'
                   f'Repeated by videorate  {counts[2]}  •  Dropped by videorate  {counts[3]}\n'
                   'Incoming per second (last 30 seconds)\n' +
                   ', '.join(str(self.rates.get(i, 0)) for i in range(max(0,int(duration)-29), int(duration)+1)))
        return summary

    def write_report(self, summary, title, detail):
        if title != 'Saved':
            summary += '\n' + detail
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(summary)
        except OSError:
            pass

    def describe(self, *_):
        self.info.set_text([
            'Records everything on the monitor. If fullscreen footage freezes, try Window only.',
            'Select an open window. Keep it open. Resizing fits the picture inside the original frame.',

        ][self.mode.get_selected()])

    def open_folder(self, *_):
        try:
            self.ensure_folder()
            Gio.AppInfo.launch_default_for_uri(self.directory.as_uri(), None)
        except Exception as e:
            self.info.set_text(str(e))

    def check_space(self, pipe, directory):
        try:
            if shutil.disk_usage(directory).free < MIN_FREE:
                GLib.idle_add(self.stop_for_space, pipe)
        except OSError:
            pass  # File sink reports actual write errors.
        finally:
            GLib.idle_add(self.space_checked, pipe)

    def space_checked(self, pipe):
        if self.pipe is pipe:
            self.checking_space = False

    def stop_for_space(self, pipe):
        if self.pipe is pipe and self.state == 'live':
            self.low_space = True
            self.stop()
            self.info.set_text('Low disk space. Saving the recording now.')

    def tick(self):
        if self.state == 'live':
            t = int(time.monotonic() - self.started)
            if t != self.last_check and not self.checking_space:
                self.last_check, self.checking_space = t, True
                threading.Thread(target=self.check_space, args=(self.pipe, self.directory), daemon=True).start()
            self.timer.set_markup(f'<span size="30000" font_family="monospace">{t//3600:02}:{t//60%60:02}:{t%60:02}</span>')
        return True

    def close_window(self, *_):
        if self.state in ('live', 'saving', 'closing'):
            self.close_after_save = True
        if self.state == 'stalled':
            # Only an explicit close can abandon a wedged media worker.
            os._exit(1)
        if self.state == 'live':
            self.stop()
        if self.state in ('select', 'starting'):
            self.finish('Cancelled', 'No recording started.')
        if self.state == 'idle':
            self.drop_parked()
            self.release_session()
            self.keys.close()
        return self.state != 'idle'

    def click(self, *_):
        if self.state == 'stalled':
            self.close_window()
            return
        if self.state == 'live':
            self.stop()
        elif self.state == 'idle' and self.ready and self.feed:
            try:
                self.ensure_folder()
                self.controls.set_sensitive(False)
                self.button.set_sensitive(False)
                self.state = 'starting'
                feed = self.feed
                self.status.set_text('Starting recording…')
                cue('added', lambda: self.begin_capture(feed))
            except OSError as e:
                self.info.set_text(str(e))

    def select_source(self, *_, restore=False):
        self.restore = restore
        if self.state == 'idle':
            self.release_session()
            self.refresh_source()
            self.state = 'select'
            self.button.set_sensitive(False)
            self.controls.set_sensitive(False)
            self.status.set_text('Choose a window' if self.mode.get_selected() == 1 else 'Choose your monitor')
            self.info.set_text('Approve screen sharing in your desktop’s sharing dialog.')
            try:
                self.ensure_folder()
                self.ask('CreateSession', '', (), {'session_handle_token': V('s', 's'+uuid.uuid4().hex)})
            except Exception as e:
                self.finish('Could not start', str(e))

    def ask(self, method, sig, args, options):
        token = 'r'+uuid.uuid4().hex
        options['handle_token'] = V('s', token)
        sender = self.db.get_unique_name()[1:].replace('.', '_')
        path = f'{ROOT}/request/{sender}/{token}'
        self.request = self.db.signal_subscribe(DEST, 'org.freedesktop.portal.Request', 'Response', path,
            None, Gio.DBusSignalFlags.NONE, self.response, method)
        self.db.call_sync(DEST, ROOT, CAST, method, V('('+sig+'a{sv})', args+(options,)),
                          None, Gio.DBusCallFlags.NONE, 5000, None)

    def response(self, db, sender, path, interface, name, params, method):
        if self.state != 'select':
            return
        db.signal_unsubscribe(self.request)
        self.request = None
        code, data = params.unpack()
        if code:
            self.finish('Cancelled' if code == 1 else 'Sharing failed', 'Choose a source to try again.')
            return
        try:
            if method == 'CreateSession':
                self.session = data['session_handle']
                self.closed_id = db.signal_subscribe(DEST, 'org.freedesktop.portal.Session', 'Closed',
                    self.session, None, Gio.DBusSignalFlags.NONE, self.lost)
                window = self.mode.get_selected() == 1
                options = {'types': V('u', 2 if window else 1), 'cursor_mode': V('u', 2),
                           'persist_mode': V('u', 2)}
                token = load_settings().get('window_token' if window else 'monitor_token')
                if self.restore and isinstance(token, str) and token:
                    options['restore_token'] = V('s', token)
                self.ask('SelectSources', 'o', (self.session,), options)
            elif method == 'SelectSources':
                self.ask('Start', 'os', (self.session, ''), {})
            else:
                try:
                    self.remember(data.get('restore_token'))
                except OSError as e:
                    print('Could not save selection', e, file=sys.stderr)
                reply, fds = db.call_with_unix_fd_list_sync(DEST, ROOT, CAST, 'OpenPipeWireRemote',
                    V('(oa{sv})', (self.session, {})), None, Gio.DBusCallFlags.NONE, 5000, None, None)
                self.fd = fds.get(reply.unpack()[0])
                node = data['streams'][0][0]
                self.position = None
                if self.mode.get_selected() == 0:
                    self.position = data['streams'][0][1].get('position', (0, 0))
                    self.enable_refresh(self.position)
                self.connect_feed(f'pipewiresrc fd={self.fd} path={node} use-bufferpool=false keepalive-time=100',
                                  self.mode.get_selected_item().get_string())
        except Exception as e:
            self.finish('Could not start', str(e))

    def start(self, video, audio):
        if shutil.disk_usage(self.directory).free < MIN_FREE:
            raise OSError('Less than 128 MiB free. Clear space or choose a different folder.')
        self.last_check, self.checking_space, self.low_space = 0, False, False
        self.file, self.partial = reserve(self.directory)
        self.controls.set_sensitive(False)
        self.pipe = pipeline(self.partial, video, audio, self.encoder, self.quality.get_selected())
        bus = self.pipe.get_bus()
        bus.add_signal_watch()
        bus.connect('message', self.message)
        self.state = 'live'
        self.key_row.set_sensitive(False)
        self.started = time.monotonic()
        self.tick()
        self.status.set_text('Waiting for video…')
        self.confirmed = False
        GLib.timeout_add(8000, self.start_check, self.pipe)
        self.info.set_text('Use the shortcut or return here to stop and save.')
        self.button.set_label('Stop and save')
        self.button.remove_css_class('suggested-action')
        self.button.add_css_class('destructive-action')
        self.button.set_sensitive(True)
        self.rates = {}
        def count_frames(pad, info):
            sec = int(time.monotonic() - self.started)
            self.rates[sec] = self.rates.get(sec, 0) + 1
            return Gst.PadProbeReturn.OK
        self.pipe.get_by_name('incoming').get_static_pad('sink').add_probe(Gst.PadProbeType.BUFFER, count_frames)
        self.pipe.set_state(Gst.State.PLAYING)
        self.target = self.pipe.get_by_name('clip')

    def start_check(self, pipe):
        if self.pipe is pipe and self.state == 'live' and not self.confirmed:
            self.stop()

    def lost(self, *args):
        if args and self.parked and args[2] == self.parked[2]:
            self.drop_parked()
            return
        if args and args[2] != self.session:
            return
        self.release_session()
        if self.state == 'live':
            self.stop()
        elif self.state in ('idle', 'starting', 'select'):
            self.finish('Sharing ended', 'Choose a source to record again.')

    def stop(self):
        self.target = None
        self.state = 'saving'
        self.status.set_text('Finishing recording')
        self.info.set_text('Please wait until you see “Ready to watch” before opening the video.')
        self.folder.set_sensitive(False)
        self.button.set_sensitive(False)
        self.button.remove_css_class('destructive-action')
        row = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        spinner = Gtk.Spinner()
        row.append(spinner)
        row.append(Gtk.Label(label='Saving video…'))
        self.button.set_child(row)
        spinner.start()
        GLib.timeout_add(SAVE_TIMEOUT_MS, self.watchdog, self.pipe)
        threading.Thread(target=self.send_stop, args=(self.pipe,), daemon=True).start()

    def send_stop(self, pipe):
        # Stop at the queues, bypassing capture drivers that may be waiting for data.
        # Each stream can drain even if the other stream has stopped producing.
        for name in ('incoming', 'sound_in'):
            pad = pipe.get_by_name(name).get_static_pad('sink')
            threading.Thread(target=pad.send_event, args=(Gst.Event.new_eos(),), daemon=True).start()

    def watchdog(self, pipe):
        if self.pipe is not pipe or self.state not in ('saving', 'closing'):
            return
        self.state = 'stalled'
        self.release_session()
        self.source_label.set_text('Sharing ended')
        self.status.set_text('Save stalled')
        detail = 'Saving has taken over 10 seconds. You can wait or close ScreenTake. Any unfinished file will keep its .part extension.'
        self.info.set_text(detail)
        self.button.set_child(None)
        self.button.set_label('Close ScreenTake')
        self.button.set_sensitive(True)
        self.folder.set_sensitive(True)
        self.write_report(f'Save stalled • {sum(self.rates.values())} incoming buffers', 'Save stalled', detail)

    def message(self, bus, msg):
        if not self.pipe or self.state == 'closing' or bus != self.pipe.get_bus():
            return
        if msg.type == Gst.MessageType.STATE_CHANGED and msg.src == self.pipe:
            if msg.parse_state_changed()[1] == Gst.State.PLAYING and self.state == 'live':
                self.confirmed = True
                self.status.set_text('Recording')
        if msg.type == Gst.MessageType.ERROR:
            error, debug = msg.parse_error()
            print(debug, file=sys.stderr)
            if error.matches(Gst.ResourceError.quark(), Gst.ResourceError.WRITE):
                self.finish('Write failed', 'Check free space and folder access. Completed sections may remain in ' + self.partial.name)
            elif error.matches(Gst.ResourceError.quark(), Gst.ResourceError.NO_SPACE_LEFT):
                self.finish('Disk full', 'Free some space. Completed sections may be recoverable from ' + self.partial.name)
            else:
                self.finish('Recording failed', error.message + (' Try CPU only.' if self.encoder != CPU else ''))
        elif msg.type == Gst.MessageType.EOS:
            self.finish('Saved', self.file.name, True)

    def finish(self, title, detail, save=False):
        self.target = None
        if self.pipe:
            pipe = self.pipe
            if self.state == 'closing':
                return
            self.state = 'closing'
            self.button.set_sensitive(False)
            GLib.timeout_add(SAVE_TIMEOUT_MS, self.watchdog, pipe)
            pipe.get_bus().remove_signal_watch()
            if save and not all(pipe.get_by_name(n).get_property('stats').get_value('num-buffers')
                                for n in ('encoded', 'encoded_audio')):
                title, detail, save = ('Capture incomplete', 'No usable video or audio arrived. Choose a visible window or try Full monitor.', False)
            summary = self.report(title, detail)
            def shutdown():
                result = pipe.set_state(Gst.State.NULL)
                if result == Gst.StateChangeReturn.FAILURE:
                    return
                GLib.idle_add(self.complete, title, detail, save, summary)
            threading.Thread(target=shutdown, daemon=True).start()
        else:
            self.complete(title, detail, save, None)

    def release_session(self):
        if self.refresh:
            self.refresh.close()
            self.refresh = None
        self.refresh_note = 'Off'
        for sub in (self.request, self.closed_id):
            if sub:
                self.db.signal_unsubscribe(sub)
        self.request = self.closed_id = None
        self.ready = False
        self.target = self.sink = None
        feed, fd = self.feed, self.fd
        self.feed = self.fd = None
        session, self.session = self.session, None
        self.disconnect_feed(feed, fd, session)

    def disconnect_feed(self, feed, fd, session):
        if feed:
            feed.get_bus().remove_signal_watch()
        def disconnect():
            if feed:
                feed.set_state(Gst.State.NULL)
            if fd is not None:
                os.close(fd)
        if feed or fd is not None:
            threading.Thread(target=disconnect, daemon=True).start()
        if session:
            self.db.call(DEST, session, 'org.freedesktop.portal.Session', 'Close', None,
                         None, Gio.DBusCallFlags.NONE, 5000, None, None)

    def complete(self, title, detail, save, summary):
        self.pipe = None
        self.key_row.set_sensitive(True)
        self.state = 'idle'
        self.controls.set_sensitive(True)
        if not save:
            self.release_session()
        if save:
            try:
                if not self.partial.stat().st_size:
                    raise OSError('The recording file is empty.')
                if self.file.exists():
                    raise FileExistsError('Filename already in use. Video retained as ' + self.partial.name)
                self.partial.rename(self.file)
                cue('removed')
            except OSError as e:
                title, detail = 'Could not save', str(e)
                summary = None
                self.write_report('Could not save', title, detail)
        if title == 'Saved' and self.low_space:
            detail = 'Stopped early because disk space was low. ' + detail
            summary += '\nStopped early due to low disk space.'
        if summary:
            self.write_report(summary, title, detail)
        self.folder.set_sensitive(True)
        self.button.set_child(None)
        self.status.set_text('Ready to watch' if title == 'Saved' else title)
        self.info.set_text(detail)
        self.button.set_label('Start recording')
        self.button.remove_css_class('destructive-action')
        self.button.add_css_class('suggested-action')
        self.refresh_source()
        close, self.close_after_save = self.close_after_save, False
        if close and title == 'Saved':
            self.close()


if __name__ == '__main__':
    GLib.set_application_name(TITLE)
    app = Gtk.Application(application_id='local.screentake.Recorder')
    app.connect('activate', lambda a: (a.get_active_window() or Recorder(a)).present())
    sys.exit(app.run())
