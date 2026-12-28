"""Exercise in-memory recovery with a synthetic, committed SQLite page."""
import struct
import unittest
from unittest.mock import patch

import maintenance


def sample(little, frames=1):
    page = bytearray(4096)
    page[:20] = b"SQLite format 3\0\x10\0\x02\x02"
    page[28:32] = (1).to_bytes(4, "big")
    page[100:] = b"\xff" * (4096 - 100)
    salt = b"12345678"
    a = b = 0

    def append_check(data):
        nonlocal a, b
        for x, y in struct.iter_unpack("<II" if little else ">II", data):
            a = (a + x + b) & 0xffffffff
            b = (b + y + a) & 0xffffffff
        return struct.pack(">II", a, b)

    wal = bytearray(struct.pack(">IIII", 0x377f0682 if little else 0x377f0683,
                                3007000, 4096, 0) + salt)
    wal += append_check(wal)
    for i in range(frames):
        header = struct.pack(">II", 1, int(i == frames - 1))
        wal += header + salt + append_check(header + page) + page
    return page, wal


class SnapshotTests(unittest.TestCase):
    def test_continuation_and_corruption(self):
        for little in (True, False):
            page, wal = sample(little, 3)
            expected = page.copy()
            expected[18:20] = b"\x01\x01"
            for impl in {None, maintenance.native_checksum}:
                with self.subTest(little=little, native=bool(impl)), patch.object(
                        maintenance, "native_checksum", impl):
                    self.assertEqual(maintenance.webui_snapshot(page.copy(), wal), expected)
                    for index in (24, 40, 48, -1):
                        broken = wal.copy()
                        broken[index] ^= 1
                        with self.assertRaises(ValueError):
                            maintenance.webui_snapshot(page.copy(), broken)
                    with self.assertRaises(ValueError):
                        maintenance.webui_snapshot(page.copy(), wal[:-1])
