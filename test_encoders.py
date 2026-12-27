# SPDX-License-Identifier: MIT
"""Run with /usr/bin/python3. Uses generated sound and video only."""
import tempfile, time, os
from subprocess import check_output
from screentake import Gst, detect_gpu, pipeline, PRESETS, CPU, Path

gpu, message = detect_gpu(2560, 1440)
print(message)
with tempfile.TemporaryDirectory() as temp:
    for encoder in ([gpu] if gpu else []) + [CPU]:
        for quality, (name, fps, *_) in enumerate(PRESETS):
            path = Path(temp) / 'sample.mp4'
            p = pipeline(path, 'videotestsrc is-live=true horizontal-speed=7 num-buffers=240 ! video/x-raw,format=BGRx,width=2560,height=1440,framerate=60/1',
                         'audiotestsrc is-live=true num-buffers=172', encoder, quality)
            start = time.monotonic()
            p.set_state(Gst.State.PLAYING)
            msg = p.get_bus().timed_pop_filtered(12*Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            elapsed = time.monotonic() - start
            duplicates = p.get_by_name('pace').get_property('duplicate')
            p.set_state(Gst.State.NULL)
            assert msg and msg.type == Gst.MessageType.EOS, msg and msg.parse_error()
            out = check_output(['gst-discoverer-1.0', str(path)], text=True, env=dict(os.environ, LC_ALL='C'))
            assert all(item in out for item in ['H.264','AAC','2560','1440']), out
            dec = Gst.parse_launch('filesrc name=f ! qtdemux ! h264parse ! avdec_h264 ! videoscale ! videoconvert ! video/x-raw,format=GRAY8,width=160,height=90 ! appsink name=s sync=false max-buffers=2')
            dec.get_by_name('f').props.location = str(path)
            sink = dec.get_by_name('s')
            dec.set_state(Gst.State.PLAYING)
            count = changed = 0
            prev = None
            while (sample := sink.emit('try-pull-sample', 4*Gst.SECOND)):
                buf = sample.get_buffer()
                pixels = buf.extract_dup(0,buf.get_size())
                count += 1
                if prev is None or sum(abs(x-y) for x,y in zip(prev[::8],pixels[::8])) > 900:
                    changed += 1
                prev = pixels
            dec.set_state(Gst.State.NULL)
            print(encoder, name, 'seconds', round(elapsed,2), 'decoded', count, 'moving', changed, 'duplicates', duplicates, flush=True)
            assert elapsed < 5.5 and changed >= 4*fps*0.85 and count <= 4*fps+3
            if encoder != CPU:
                assert duplicates == 0
