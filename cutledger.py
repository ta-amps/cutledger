"""Inspect regular (non-fragmented) MP4 files and check archive manifests."""
from pathlib import Path
import argparse
import csv
import json
import os
import struct
import sys


def read_at(f, pos, fmt, end):
    n = struct.calcsize('>' + fmt)
    if pos + n > end:
        raise ValueError("field extends outside its box")
    f.seek(pos)
    data = f.read(n)
    if len(data) != n:
        raise ValueError("truncated field")
    return struct.unpack('>' + fmt, data)


def boxes(f, start, end):
    """Yield box name, start of payload, and exclusive end for one level."""
    while start < end:
        size, kind = read_at(f, start, 'I4s', end)
        header = 8
        if size == 1:
            size, = read_at(f, start + 8, 'Q', end)
            header = 16
        elif size == 0:
            size = end - start
        if size < header or size > end - start:
            raise ValueError(f'invalid box at byte {start}')
        yield kind, start + header, start + size
        start += size


def find(f, start, end, *path):
    for name, a, b in boxes(f, start, end):
        if name == path[0]:
            if len(path) == 1:
                yield a, b
            else:
                yield from find(f, a, b, *path[1:])


def timing(f, a, b):
    version, = read_at(f, a, 'B', b)
    if version not in (0, 1):
        raise ValueError('unknown time header version')
    scale, ticks = read_at(f, a + (20 if version else 12), 'IQ' if version else 'II', b)
    if not scale or ticks == 2 ** (64 if version else 32) - 1:
        raise ValueError('unavailable timebase or duration')
    return scale, ticks


def rate(f, a, b, scale):
    entries, = read_at(f, a + 4, 'I', b)
    if a + 8 + 8 * entries != b:
        raise ValueError('invalid sample table length')
    frames = ticks = 0
    first = None
    varies = False
    f.seek(a + 8)
    while entries:
        n = min(entries, 4096)
        data = f.read(8 * n)
        if len(data) != 8 * n:
            raise ValueError('truncated sample table')
        for count, delta in struct.iter_unpack('>II', data):
            if not count or not delta:
                raise ValueError('invalid sample run')
            if first is None:
                first = delta
            varies |= delta != first
            frames += count
            ticks += count * delta
        entries -= n
    if not ticks:
        raise ValueError('missing sample timing')
    return dict(frames=frames, fps=round(scale * frames / ticks, 6), varying_delta=varies)


def inspect(path):
    with open(path, 'rb') as f:
        end = os.fstat(f.fileno()).st_size
        top = list(boxes(f, 0, end))
        kinds = [kind for kind, _, _ in top]
        if kinds.count(b'moov') != 1 or b'mdat' not in kinds:
            raise ValueError('expected one movie header and media data')
        _, a, b = top[kinds.index(b'moov')]
        if b'moof' in kinds or any(find(f, a, b, b'mvex')):
            raise ValueError('fragmented movie, use a decoder')
        def one(x, y, *names):
            value = next(find(f, x, y, *names), None)
            if not value:
                raise ValueError(f'missing {names[-1].decode()}')
            return value
        scale, duration = timing(f, *one(a, b, b'mvhd'))
        result = dict(bytes=end, duration_s=round(duration / scale, 6), audio=False,
                      faststart=kinds.index(b'moov') < kinds.index(b'mdat'))
        for x, y in find(f, a, b, b'trak'):
            h, stop = one(x, y, b'mdia', b'hdlr')
            handler, = read_at(f, h + 8, '4s', stop)
            if handler == b'soun':
                result['audio'] = True
            if handler != b'vide' or 'fps' in result:
                continue
            lo, hi = one(x, y, b'tkhd')
            if hi - lo < 8:
                raise ValueError('missing dimensions')
            w, height = read_at(f, hi - 8, 'II', hi)
            result.update(width=w >> 16, height=height >> 16)
            ts, _ = timing(f, *one(x, y, b'mdia', b'mdhd'))
            table = one(x, y, b'mdia', b'minf', b'stbl', b'stts')
            result.update(rate(f, *table, ts))
        if 'fps' not in result:
            raise ValueError('no video track')
        return result


def audit(row, root):
    name = row.get('file') or row.get('filename')
    if not name:
        raise ValueError('expected a file or filename column')
    p = (root / name).resolve()
    if root.resolve() not in p.parents:
        raise ValueError('path outside manifest directory')
    observed = inspect(p)
    issues = []
    for field, key, tol in [('bytes','bytes',0), ('width','width',0), ('height','height',0),
                            ('length_s','duration_s',0.05), ('duration_s','duration_s',0.05),
                            ('fps','fps',0.01)]:
        if row.get(field):
            diff = abs(float(row[field]) - observed[key])
            if not diff <= tol:
                issues.append(field)
    return {'file':name, **observed, 'mismatch':issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--manifest', type=Path)
    group.add_argument('--files', nargs='+', type=Path)
    args = parser.parse_args()
    def rows():
        if args.files:
            for p in args.files:
                yield p.parent, {'file':p.name}
            return
        with args.manifest.open(encoding='utf-8-sig', newline='') as src:
            for row in csv.DictReader(src):
                yield args.manifest.parent, row
    failed = False
    count = 0
    for root, row in rows():
        count += 1
        try:
            result = audit(row, root)
            failed |= bool(result['mismatch'])
        except (ValueError, OSError) as exc:
            failed = True
            result = {'file':row.get('file') or row.get('filename'), 'error':str(exc)}
        print(json.dumps(result))
    return int(failed or not count)


if __name__ == '__main__':
    sys.exit(main())
