"""Compile the vector mark for Finder, Dock, Windows shortcuts and taskbar.

Maintainers only: python -m pip install resvg-py==0.5.0
"""
from pathlib import Path
import struct

import resvg_py


ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / 'Meowfishing.svg').read_text(encoding='utf-8')


def render(size, mac=False):
    # Allow for the safe area around the visible macOS tile.
    viewbox = '-24 -24 304 304' if mac and size >= 64 else '0 0 256 256'
    return resvg_py.svg_to_bytes(svg_string=SOURCE.replace('0 0 256 256', viewbox),
                                 width=size, height=size, skip_system_fonts=True)


def build():
    windows = {size: render(size) for size in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)}
    directory = struct.pack('<HHH', 0, 1, len(windows))
    offset = 6 + 16 * len(windows)
    for size, data in windows.items():
        directory += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0,
                                 1, 32, len(data), offset)
        offset += len(data)
    (ROOT / 'Meowfishing.ico').write_bytes(directory + b''.join(windows.values()))

    # Each PNG is a distinct resolution or Retina variant in the ICNS family.
    mac = {size: render(size, True) for size in (16, 32, 64, 128, 256, 512, 1024)}
    family = {b'icp4':16, b'icp5':32, b'icp6':64, b'ic07':128, b'ic08':256,
              b'ic09':512, b'ic10':1024, b'ic11':32, b'ic12':64, b'ic13':256, b'ic14':512}
    icons = b''.join(struct.pack('>4sI', tag, len(mac[size])+8) + mac[size]
                     for tag, size in family.items())
    (ROOT / 'Meowfishing.icns').write_bytes(struct.pack('>4sI', b'icns', len(icons)+8) + icons)
    (ROOT / 'Meowfishing.png').write_bytes(mac[1024])


if __name__ == '__main__':
    build()
