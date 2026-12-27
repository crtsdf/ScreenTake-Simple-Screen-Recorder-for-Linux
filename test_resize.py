# SPDX-License-Identifier: MIT
"""Change a live source, then decode both tracks through EOS and inspect the borders."""
import tempfile
from pathlib import Path
from screentake import Gst as G, pipeline, detect_gpu, CPU

def caps(w,h):
    return G.Caps.from_string(f'video/x-raw,format=BGRx,width={w},height={h},framerate=30/1')

def record(path, encoder, sizes):
    p = pipeline(path,'videotestsrc pattern=white is-live=true name=source ! capsfilter name=size',
                 'audiotestsrc is-live=true',encoder,0)
    size=p.get_by_name('size')
    size.props.caps=caps(*sizes[0])
    p.set_state(G.State.PLAYING)
    try:
        for i, dims in enumerate(sizes):
            size.props.caps=caps(*dims)
            p.get_by_name('source').set_property('pattern', 'white' if i<2 else 'red')
            msg=p.get_bus().timed_pop_filtered(1650*G.MSECOND,G.MessageType.ERROR|G.MessageType.EOS)
            assert not msg, msg.parse_error() if msg.type==G.MessageType.ERROR else 'early EOS'
        assert p.send_event(G.Event.new_eos())
        msg=p.get_bus().timed_pop_filtered(6*G.SECOND,G.MessageType.ERROR|G.MessageType.EOS)
        assert msg and msg.type==G.MessageType.EOS, msg and msg.parse_error()
    finally:
        p.set_state(G.State.NULL)

def decode(path, dims, video):
    chain='h264parse ! avdec_h264 ! videoconvert ! video/x-raw,format=GRAY8' if video else 'aacparse ! avdec_aac'
    p=G.parse_launch('filesrc name=file ! qtdemux ! '+chain+' ! appsink name=sink sync=false max-buffers=4')
    p.get_by_name('file').props.location=str(path)
    sink=p.get_by_name('sink')
    p.set_state(G.State.PLAYING)
    counts=[0,0,0]
    samples={}
    try:
        while (sample:=sink.emit('try-pull-sample',4*G.SECOND)):
            buf=sample.get_buffer()
            t=buf.pts/G.SECOND
            counts[min(int(t/1.65),2)]+=1
            if video:
                st=sample.get_caps().get_structure(0)
                assert (st.get_value('width'),st.get_value('height'))==dims
                for i,when in enumerate((.8,2.45,4.1)):
                    if t>=when and i not in samples:
                        w,h=dims
                        stride=(w+3)&~3
                        samples[i]=[buf.extract_dup(h//2*stride+x,1)[0] for x in (4,w//2)]
        msg=p.get_bus().timed_pop_filtered(G.SECOND,G.MessageType.ERROR|G.MessageType.EOS)
        print(chain.split()[0],counts,samples,flush=True)
        assert msg and msg.type==G.MessageType.EOS, msg and msg.parse_error()
        assert min(counts)>= (38 if video else 60) and t>4.6
        if video:
            assert min(samples[0])>200
            assert samples[1][0]<40 and samples[1][1]>200
            assert all(45<x<140 for x in samples[2])
    finally:
        p.set_state(G.State.NULL)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for encoder in filter(None,[CPU,detect_gpu(1280,720)[0]]):
            for sizes in ([(1280,720),(800,600),(1600,900)],[(961,541),(641,481),(1281,721)]):
                print(encoder,sizes,flush=True)
                path=Path(tmp)/'resize.mp4'
                record(path,encoder,sizes)
                for video in (True,False):
                    decode(path,tuple(v&~1 for v in sizes[0]),video)
