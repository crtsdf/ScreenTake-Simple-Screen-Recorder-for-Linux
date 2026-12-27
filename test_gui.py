# SPDX-License-Identifier: MIT
import screentake as s
import tempfile
import os
from subprocess import check_output
with tempfile.TemporaryDirectory() as tmp:
    s.VIDEOS = s.Path(tmp)
    s.CONFIG = s.Path(tmp) / 'settings.json'
    saved = s.Path(tmp) / 'My videos'
    saved.mkdir()
    s.store({'directory':str(saved)})
    first, part = s.reserve(saved)
    assert first.name.endswith('_0001.mp4')
    s.CACHE = s.Path(tmp) / "latest.txt"
    app = s.Gtk.Application(application_id='local.screentake.Test')
    app.register()
    w = s.Recorder(app)
    w.present()
    while not w.checked_gpu:
        s.GLib.MainContext.default().iteration(True)
    print(w.probe, w.encoder)
    assert w.encoder == s.CPU and w.quality.get_selected() == 2
    if w.gpu:
        w.engine.set_selected(1)
        assert w.encoder == w.gpu
    w.about()
    w.diagnostics()
    for window in s.Gtk.Window.list_toplevels():
        if window != w:
            window.close()
    assert w.directory == saved
    assert w.mode.get_model().get_n_items() == 2
    assert w.mode.get_selected() == 0 and 'graphics card' in w.engine.get_tooltip_text()
    w.keys.session = '/test'
    w.keys.show([('toggle', {'trigger_description':'Ctrl+R'})])
    def shortcut():
        w.keys.signal(None,None,None,None,'Activated',s.V('(osta{sv})',('/test','toggle',1,{})))
    assert w.key_button.get_label().endswith('Ctrl+R')
    loop = s.GLib.MainLoop()
    def done(*a):
        if w.state == 'idle':
            loop.quit()
    w.status.connect('notify::label', done)
    w.start('videotestsrc is-live=true ! video/x-raw,width=1280,height=720,framerate=60/1','audiotestsrc is-live=true')
    import time
    original = w.send_stop
    def delayed_stop(pipe):
        time.sleep(0.4)
        original(pipe)
    w.send_stop = delayed_stop
    checks = []
    def saving():
        row = w.button.get_child()
        checks.append(w.state == 'saving' and not w.button.get_sensitive()
            and not w.folder.get_sensitive() and not w.file.exists()
            and row.get_first_child().get_spinning()
            and row.get_last_child().get_text() == 'Saving video…')
    s.GLib.timeout_add(2100, shortcut)
    s.GLib.timeout_add(2250, saving)
    s.GLib.timeout_add(8000, loop.quit)
    loop.run()
    print(w.status.get_text(), w.info.get_text())
    assert checks == [True] and w.file.exists() and not w.partial.exists()
    assert w.status.get_text() == 'Ready to watch' and w.folder.get_sensitive()
    assert w.button.get_label() == 'Start recording' and not w.button.get_sensitive()
    assert w.file.parent == saved and w.file.name.endswith('_0002.mp4')
    assert 'number' not in s.load_settings()
    w.keys.session = None
    print(s.CACHE.read_text())
    out = check_output(['gst-discoverer-1.0',str(w.file)],text=True)
    print(out)
    assert 'H.264' in out and 'AAC' in out
    w.ask('CreateSession','',(),{'session_handle_token':s.V('s','s'+s.uuid.uuid4().hex)})
    w.state='select'
    def check(method,*args):
        assert method=='SelectSources'
        w.finish('Closed','OK')
    w.ask=check
    loop.run()
    assert w.status.get_text()=='Closed'
    s.cue = lambda *args: None
    # A source that never produces its first buffer must not leave a phantom MP4.
    w.send_stop = original
    w.start('appsrc is-live=true format=time caps=video/x-raw,format=BGRx,width=640,height=480,framerate=30/1','audiotestsrc is-live=true')
    s.GLib.timeout_add(400, w.stop)
    s.GLib.timeout_add(12500, loop.quit)
    loop.run()
    print('No video:',w.state,w.status.get_text())
    assert w.state == 'idle' and not w.file.exists()
    # Simulate an unresponsive stop driver, then allow a late completion.
    w.send_stop = lambda pipe: None
    s.SAVE_TIMEOUT_MS = 500
    w.start('videotestsrc is-live=true ! video/x-raw,width=640,height=480,framerate=30/1','audiotestsrc is-live=true')
    s.GLib.timeout_add(500, w.stop)
    def late():
        checks.append(w.state == 'stalled' and w.button.get_sensitive() and w.button.get_label() == 'Close ScreenTake')
        original(w.pipe)
    s.GLib.timeout_add(1300, late)
    loop.run()
    print('Stalled save recovered:',w.state,checks)
    assert checks == [True,True] and w.file.exists()
