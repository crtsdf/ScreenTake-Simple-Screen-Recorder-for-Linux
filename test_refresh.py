# SPDX-License-Identifier: MIT
"""Inspect only ScreenTake's own 4×4 X11 surface, never the desktop."""
import ctypes as c
from screentake import MonitorRefresh, GLib
x = c.CDLL('libX11.so.6')
ext = c.CDLL('libXext.so.6')
P,U,I = c.c_void_p,c.c_ulong,c.c_int
x.XGetImage.argtypes = [P,U,I,I,I,I,U,I]
x.XGetImage.restype = P
x.XGetPixel.argtypes = [P,I,I]
x.XGetPixel.restype = U
x.XDestroyImage.argtypes = [P]
ext.XShapeGetRectangles.argtypes = [P,U,I,P,P]
ext.XShapeGetRectangles.restype = P
for _ in range(2):
    r = MonitorRefresh((0,0))
    try:
        while r.frame < 32:
            GLib.MainContext.default().iteration(True)
        image = x.XGetImage(r.d,r.win,0,0,4,4,U(-1),2)
        assert image
        pixels = {x.XGetPixel(image,i,j) for i in range(4) for j in range(4)}
        x.XDestroyImage(image)
        count, order = I(),I()
        ext.XShapeGetRectangles(r.d,r.win,2,c.byref(count),c.byref(order))
        print('ARGB values',pixels,'input rectangles',count.value)
        assert pixels == {0} and count.value == 0
    finally:
        r.close()
