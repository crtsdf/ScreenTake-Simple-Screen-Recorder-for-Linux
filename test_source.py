# SPDX-License-Identifier: MIT
import tempfile, time, re
from subprocess import check_output
import screentake as s
from screentake import Gio, GLib, Gtk, Gst, Path

def until(ok, timeout=6):
    end = time.monotonic()+timeout
    while not ok():
        assert time.monotonic()<end, (w.state,w.status.get_text(),w.info.get_text())
        GLib.MainContext.default().iteration(False)
        time.sleep(.001)

with tempfile.TemporaryDirectory() as tmp:
    s.CONFIG = Path(tmp)/'config.json'
    s.CACHE = Path(tmp)/'latest'
    s.VIDEOS = Path(tmp)
    s.cue = lambda name, then=None: then and GLib.idle_add(then)
    app = Gtk.Application(application_id='local.screentake.SourceTest')
    app.register()
    w = s.Recorder(app)
    w.present()
    until(lambda: w.checked_gpu)
    w.audio_source = 'audiotestsrc is-live=true'
    if w.gpu:
        w.engine.set_selected(1)
    for mode in (0,1):
        if mode: w.engine.set_selected(0)
        w.mode.set_selected(mode)
        assert not w.button.get_sensitive()
        w.state='select'
        w.connect_feed('videotestsrc is-live=true horizontal-speed=5 ! video/x-raw,format=BGRx,width=2560,height=1440,framerate=60/1 ! capssetter caps=video/x-raw,framerate=0/1', 'Test')
        until(lambda: w.state=='idle')
        assert w.button.get_sensitive()
        feed = w.feed
        for n in range(2):
            w.toggle()
            until(lambda: w.state=='live' and w.confirmed)
            GLib.timeout_add(2000,w.toggle)
            until(lambda: w.state=='idle')
            print(w.status.get_text(),w.info.get_text(),s.CACHE.read_text()[:190],flush=True)
            assert w.file.exists() and w.feed is feed
            assert re.fullmatch(r'ScreenCapture_\d{4}-\d\d-\d\d_\d{4}.mp4',w.file.name)
            info = check_output(['gst-discoverer-1.0', str(w.file)],text=True)
            assert 'H.264' in info and 'AAC' in info and '2560' in info
        w.deselect()
        assert w.feed is None and not w.button.get_sensitive()
