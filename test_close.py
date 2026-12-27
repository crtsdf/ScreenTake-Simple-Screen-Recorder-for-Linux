# SPDX-License-Identifier: MIT
import tempfile, time
from pathlib import Path
from subprocess import check_output
import screentake as s

def wait(condition):
    end = time.monotonic() + 8
    while not condition():
        assert time.monotonic() < end, (w.state,w.status.get_text())
        s.GLib.MainContext.default().iteration(False)
        time.sleep(.002)

with tempfile.TemporaryDirectory() as tmp:
    s.VIDEOS=Path(tmp)
    s.CONFIG=Path(tmp)/'settings.json'
    s.CACHE=Path(tmp)/'latest.txt'
    s.cue=lambda *args: None
    app=s.Gtk.Application(application_id='local.screentake.CloseTest')
    app.register()
    for case in ('low','live','saving'):
        w=s.Recorder(app)
        w.present()
        wait(lambda: w.checked_gpu)
        w.start('videotestsrc is-live=true ! video/x-raw,width=1281,height=721,framerate=60/1','audiotestsrc is-live=true')
        wait(lambda: w.confirmed)
        previous=s.MIN_FREE
        if case=='low':
            s.MIN_FREE=10**24
            wait(lambda: w.state=='idle')
            assert w.low_space and w.get_visible() and 'low' in w.info.get_text()
            s.MIN_FREE=previous
        else:
            wait(lambda: time.monotonic()-w.started>1.5)
            if case=='saving':
                w.stop()
            w.close()
            wait(lambda: not w.get_visible())
        assert w.file.exists() and not w.partial.exists()
        result=check_output(['gst-discoverer-1.0',str(w.file)],text=True)
        assert all(k in result for k in ('H.264','AAC','1280','720')), result
        print(case, 'saved',flush=True)
        if case=='low':
            w.close()
