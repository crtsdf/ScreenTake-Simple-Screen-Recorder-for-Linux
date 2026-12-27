# SPDX-License-Identifier: MIT
import tempfile
from pathlib import Path
import screentake as s
from screentake import Gtk,Gdk
for bad in ['ALT+F4','ALT+SHIFT+F4','CTRL+ALT+F1','CTRL+ALT+Delete','CTRL+q','CTRL+Button1','Mouse1','CTRL+SHIFT','SHIFT+r','r','F4','<Alt>F4','Ctrl+W','Alt+Tab','Ctrl+Alt+T','CTRL+SPACE']:
    try:
        s.portal_key(bad)
    except ValueError:
        continue
    raise AssertionError(bad)
assert s.portal_key("Press <Control>r") == "CTRL+r"
for key in ('CTRL+r','CTRL+SHIFT+k','ALT+F9','CTRL+ALT+7'):
    assert s.portal_key(s.shortcut_label(key)) == key
    assert s.portal_key(s.accelerator(key)) == key
print('Shortcut rules passed')
with tempfile.TemporaryDirectory() as tmp:
    s.CONFIG=Path(tmp)/'settings.json'
    app=Gtk.Application(application_id='local.screentake.KeyTest')
    app.register()
    w=s.Recorder(app)
    w.present()
    while not w.checked_gpu:
        s.GLib.MainContext.default().iteration(True)
    w.keys.enable=lambda: None
    w.edit_shortcut()
    dialog=next(x for x in Gtk.Window.list_toplevels() if x.get_title()=='Recording shortcut')
    ev=next(c for c in dialog.observe_controllers() if isinstance(c,Gtk.EventControllerKey) and c.get_propagation_phase()==Gtk.PropagationPhase.CAPTURE)
    row=dialog.get_child().get_last_child()
    apply=row.get_last_child()
    M=Gdk.ModifierType
    ev.emit('key-pressed',Gdk.KEY_F4,0,M.ALT_MASK)
    assert not apply.get_sensitive()
    ev.emit('key-pressed',Gdk.KEY_k,0,M.CONTROL_MASK|M.SHIFT_MASK)
    assert apply.get_sensitive()
    apply.emit('clicked')
    assert not w.choosing and s.load_settings()['shortcut']=='CTRL+SHIFT+k'
    assert s.Shortcut(w.db,lambda:None,print).preferred=='CTRL+SHIFT+k'
    print('Editor and persistence passed')
