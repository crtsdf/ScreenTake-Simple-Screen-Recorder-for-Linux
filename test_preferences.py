# SPDX-License-Identifier: MIT
import tempfile
from pathlib import Path
import screentake as s

with tempfile.TemporaryDirectory() as tmp:
    s.CONFIG = Path(tmp)/'settings.json'
    s.store({'shortcut':'CTRL+r','monitor_token':'sample'})
    app = s.Gtk.Application(application_id='local.screentake.PreferencesTest')
    app.register()
    def launch(gpu):
        s.detect_gpu = lambda *args: (gpu, 'Test')
        w = s.Recorder(app)
        w.present()
        while not w.checked_gpu:
            s.GLib.MainContext.default().iteration(True)
        print(w.quality.get_selected_item().get_string(),w.hardware.get_text())
        return w
    gpu = 'vah264enc'
    w = launch(gpu)
    assert w.quality.get_selected()==2 and w.encoder==s.CPU
    w.engine.set_selected(1)
    w.quality.set_selected(1)
    w.close()
    w = launch(gpu)
    assert w.quality.get_selected()==1 and w.encoder==gpu
    w.close()
    w = launch(None)
    assert w.encoder==s.CPU and not w.engine.get_sensitive()
    w.quality.set_selected(0)
    w.close()
    w = launch(gpu)
    assert w.encoder==gpu and w.quality.get_selected()==0
    w.engine.set_selected(0)
    w.close()
    w = launch(gpu)
    assert w.encoder==s.CPU and w.quality.get_selected()==0
    assert s.load_settings()['monitor_token']=='sample'
    w.close()
