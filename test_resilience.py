# SPDX-License-Identifier: MIT
"""Use isolated child processes and per-file limits, never fill the disk."""
import os
import resource
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
import screentake as s
G = s.Gst

def record(target, fault, encoder, width=1281, height=721):
    if fault == 'limit':
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (1000000,1000000))
    src = (f'videotestsrc pattern=smpte horizontal-speed=3 num-buffers=240 ! '
           f'video/x-raw,format=BGRx,width={width},height={height},framerate=30/1')
    p = s.pipeline(target, src, 'audiotestsrc num-buffers=344', encoder, 0)
    iterator = p.iterate_elements()
    while True:
        status, el = iterator.next()
        if status != G.IteratorResult.OK:
            break
        if el.get_factory().get_name() == 'queue':
            el.set_property('leaky',0)
        if fault=='crash' and el.get_factory().get_name().endswith('testsrc'):
            el.set_property('is-live',True)
    p.set_state(G.State.PLAYING)
    if fault == 'crash':
        import time
        # End the writer abruptly once fragments exist. No stop event or finalisation.
        time.sleep(6.1)
        os._exit(77)
    m = p.get_bus().timed_pop_filtered(20*G.SECOND, G.MessageType.EOS|G.MessageType.ERROR)
    p.set_state(G.State.NULL)
    assert m
    if fault=='limit':
        assert m.type==G.MessageType.ERROR
        print('Write limit:',m.parse_error()[0],flush=True)
    else:
        assert m.type==G.MessageType.EOS, m.parse_error()

def check(path, width, height, complete):
    # Decode audio and video independently, including incomplete files.
    for chain in ['h264parse ! avdec_h264','aacparse ! avdec_aac']:
        p=G.parse_launch('filesrc name=f ! qtdemux ! '+chain+' ! identity name=count silent=true ! fakesink sync=false')
        p.get_by_name('f').props.location=str(path)
        p.set_state(G.State.PLAYING)
        m=p.get_bus().timed_pop_filtered(15*G.SECOND,G.MessageType.ERROR|G.MessageType.EOS)
        el=p.get_by_name('count')
        count=el.get_property('stats').get_value('num-buffers')
        caps=el.get_static_pad('src').get_current_caps()
        print(path.name,chain,count,flush=True)
        p.set_state(G.State.NULL)
        assert m and count>0
        if complete:
            assert m.type==G.MessageType.EOS and count>=230
        if 'h264' in chain:
            st=caps.get_structure(0)
            assert (st.get_value('width'),st.get_value('height'))==(width,height)

if __name__=='__main__':
    if len(sys.argv)>1:
        record(Path(sys.argv[1]),sys.argv[2],s.CPU)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            for fault in ['crash','limit']:
                path=Path(tmp)/(fault+'.mp4.part')
                proc=subprocess.run([sys.executable,__file__,str(path),fault],timeout=30)
                assert proc.returncode==(77 if fault=='crash' else 0)
                check(path,1280,720,False)
            for encoder in filter(None,[s.CPU,s.detect_gpu(1280,720)[0]]):
                for w,h in [(1281,721),(1280,721),(1281,720),(1280,720)]:
                    path=Path(tmp)/f'{encoder}-{w}x{h}.mp4'
                    record(path,'normal',encoder,w,h)
                    check(path,1280,720,True)
