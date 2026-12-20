"""The game's films for the Vita's video decoder
  port/venv/Scripts/python tools/demake/convert_film.py ds_title          one or more names from MOVIE
Writes port/demake/data/<name>.mp4 (engine/film.c; git-ignored: it holds the user's game data, never share it). Needs ffmpeg.
A .pam is 2048 bytes of header and an MPEG program stream: MPEG-2 pictures of 1280 x 720, and sound as plain 16-bit samples (48 kHz,
two channels, high byte first) in the private stream 0x40, four bytes into each packet. Both begin at the same time.
"""
import os, struct, subprocess, sys, tempfile
from mapstats import GAME, REPO

SIZE, RATE = '960:544', '16M'                                # the whole screen, as the menus are stretched; the most the film may take at once
VIDEO = ('-c:v libx264 -preset slow -profile:v main -level 3.1 -pix_fmt yuv420p -crf 18 -maxrate %s -bufsize %s -refs 3 -g 30 -colorspace bt709 '
         '-color_primaries bt709 -color_trc bt709 -color_range tv' % (RATE, RATE))
AUDIO = '-c:a aac -b:a 160k'


def sound(path, out):
    """the samples, copied packet by packet; their number"""
    n = 0
    with open(path, 'rb') as f:
        f.seek(2048)
        while True:
            h = f.read(6)
            if len(h) < 6 or h[3] == 0xB9:
                return n // 4
            assert h[:3] == b'\0\0\1', 'lost the packets at %d' % f.tell()
            if h[3] == 0xBA:
                f.seek(f.read(8)[7] & 7, 1)
                continue
            size = struct.unpack('>H', h[4:])[0]
            if h[3] != 0xBD:
                f.seek(size, 1)
                continue
            d = f.read(size)
            at = 3 + d[2]
            assert d[at] == 0x40 and d[at + 1] == 0x31, 'another kind of sound: %s' % d[at:at + 4].hex()
            out.write(d[at + 4:])
            n += size - at - 4


def main(name):
    path, out = os.path.join(GAME, 'MOVIE', name + '.pam'), os.path.join(REPO, 'port', 'demake', 'data', name + '.mp4')
    with tempfile.TemporaryDirectory() as t:
        pcm = os.path.join(t, 'sound.pcm')
        with open(pcm, 'wb') as f:
            n = sound(path, f)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-skip_initial_bytes', '2048', '-f', 'mpeg', '-i', path, '-f', 's16be', '-ar', '48000', '-ac', '2', '-i', pcm,
                        '-map', '0:v', '-map', '1:a', '-vf', 'scale=%s:flags=lanczos,setsar=1' % SIZE, *VIDEO.split(), *AUDIO.split(), '-movflags', '+faststart', out], check=True, stdin=subprocess.DEVNULL)
    print('%s: %.1f s of sound, %.1f MB from %.1f' % (out, n / 48000, os.path.getsize(out) / 1048576, os.path.getsize(path) / 1048576))


if __name__ == '__main__':
    for a in sys.argv[1:]:
        main(a)
