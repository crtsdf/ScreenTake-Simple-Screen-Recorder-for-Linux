# SPDX-License-Identifier: MIT
import tempfile
from pathlib import Path
import screentake as s

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    s.CONFIG = folder/'settings.json'
    s.store(dict(number=9999, monitor_token='demo', window_token='demo2'))
    def take(n):
        path, part = s.reserve(folder)
        assert path.name.endswith(f'_{n:04d}.mp4'), path
        return part
    (folder/'ScreenCapture_2025-01-01_0001.mp4').touch()
    (folder/'ScreenCapture_2026-10-29_11-22-33_0003.mp4').touch()
    (folder/'other_0002.mp4').touch()
    (folder/'ScreenCapture_2025-02-03_0004.mp4.part').touch()
    p = take(2)
    take(5)
    p.unlink()
    take(2)
    assert s.load_settings()['number'] == 9999
    assert s.CONFIG.stat().st_mode & 0o077 == 0
    print('Mixed dates, legacy names, partial files and gap reuse passed')
    # Use a single shared inode for the boundary fixture.
    for n in range(6,9999):
        (folder/f'ScreenCapture_2026-01-01_{n:04d}.mp4').hardlink_to(s.CONFIG)
    for n in (9999,10000,10001):
        print(take(n).name)
