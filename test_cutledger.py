import io
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest

from cutledger import audit, boxes, rate, timing


class TimingTests(unittest.TestCase):
    def test_long_varying_table(self):
        buf = (pack('>II', 0, 1001) + pack('>II', 1, 40) * 1000
               + pack('>II', 1000, 60))
        self.assertEqual(rate(io.BytesIO(buf), 0, len(buf), 1000),
                         dict(frames=2000, fps=20, varying_delta=True))

    def test_timebase_versions(self):
        for v, fmt in [(0, '>II'), (1, '>IQ')]:
            data = bytes([v]) + bytes(19 if v else 11) + pack(fmt, 24000, 1001)
            self.assertEqual(timing(io.BytesIO(data), 0, len(data)), (24000,1001))

    def test_declared_count_checked(self):
        with self.assertRaises(ValueError):
            rate(io.BytesIO(pack('>II',0,50000)),0,8,1000)

    def test_bad_box_sizes(self):
        for n in (1, 3, 20):
            with self.assertRaises(ValueError):
                list(boxes(io.BytesIO(pack('>I4s', n, b'mdat')),0,8))

    def test_last_box_and_large_size(self):
        buf = pack('>I4sQI4s', 1, b'free', 16, 0, b'mdat')
        self.assertEqual(list(boxes(io.BytesIO(buf),0,24)), [(b'free',16,16),(b'mdat',24,24)])

    def test_manifest_scope(self):
        with TemporaryDirectory() as d, self.assertRaisesRegex(ValueError,'outside'):
            audit({'file':'../file.mp4'}, Path(d))
