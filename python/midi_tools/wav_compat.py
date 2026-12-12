"""Open WAV files for reading on any Python, including 3.9.

Logic and afconvert write WAVs with a WAVE_FORMAT_EXTENSIBLE header (format tag 65534).
Python's wave module only reads those from 3.12 on, so on older Pythons (the 3.9 that
ships with Apple's command line tools) every tool failed with "unknown format: 65534".
For plain PCM audio the extensible header carries nothing wave needs, so the tag is
rewritten to plain PCM in memory and the file is opened from there. The file on disk
is never changed.
"""
import io, struct, wave

PCM = 1
EXTENSIBLE = 0xFFFE


def _fmt_offset(head):
    """Byte offset of the fmt chunk's format tag in a RIFF/WAVE header, or None."""
    if head[:4] != b'RIFF' or head[8:12] != b'WAVE':
        return None
    i = 12
    while i + 8 <= len(head):
        cid, size = head[i:i + 4], struct.unpack('<I', head[i + 4:i + 8])[0]
        if cid == b'fmt ':
            return i + 8
        i += 8 + size + (size & 1)
    return None


def open_read(path):
    """Like wave.open(path, 'rb'), but also reads extensible PCM WAVs on old Pythons."""
    with open(path, 'rb') as f:
        head = f.read(65536)
    at = _fmt_offset(head)
    if at is None or struct.unpack('<H', head[at:at + 2])[0] != EXTENSIBLE:
        return wave.open(path, 'rb')
    sub = struct.unpack('<H', head[at + 24:at + 26])[0] if len(head) >= at + 26 else PCM
    if sub != PCM:
        raise wave.Error(f'{path}: not plain PCM audio (it may be 32-bit float); '
                         'export it as 16 or 24 bit')
    with open(path, 'rb') as f:
        data = bytearray(f.read())
    data[at:at + 2] = struct.pack('<H', PCM)
    return wave.open(io.BytesIO(bytes(data)), 'rb')
