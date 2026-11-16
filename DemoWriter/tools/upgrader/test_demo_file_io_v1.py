import hashlib
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from . import demo_file_io_v1 as target


class ZeroStream:
    def __init__(self,owner):self.owner=owner;self.at=0
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def fileno(self):return 123
    def read(self,size):
        self.owner.requests.append(size);count=min(size,self.owner.info.st_size-self.at);self.at+=count
        return b'\0'*count


class FakePath(SimpleNamespace):
    def __str__(self):return 'D:/demoparser/.scratch/demo-upgrader/test.dem'


class DemoFileTests(unittest.TestCase):
    def setUp(self):
        info=SimpleNamespace(st_mode=0o100600,st_size=3,st_dev=1,st_ino=2,st_mtime_ns=3,st_ctime_ns=4,st_birthtime_ns=5)
        self.path=FakePath(suffix='.dem',info=info,requests=[])
        self.path.open=lambda *_:ZeroStream(self.path);self.path.stat=lambda:info
        for p in [patch.object(target,'Path',side_effect=lambda _:self.path),
                  patch.object(target.io,'ordinary_path',side_effect=lambda p,_:p),
                  patch.object(target.os,'fstat',return_value=info)]:
            p.start();self.addCleanup(p.stop)

    def test_streams_more_than64mib_without_a_large_hash_allocation(self):
        self.path.info.st_size=65*1024**2
        r=target.pin_demo('ignored')
        self.assertEqual(r['bytes'],65*1024**2);self.assertLessEqual(max(self.path.requests),1024**2)
        self.assertEqual(len(self.path.requests),66)

    def test_explicit_bound_extension_and_changed_identity_refuse(self):
        with self.assertRaisesRegex(ValueError,'bounded DEMO'):target.pin_demo('ignored',maximum=2)
        self.path.suffix='.exe'
        with self.assertRaisesRegex(ValueError,'Bounded DEMO'):target.pin_demo('ignored')
        self.path.suffix='.dem'
        changed=SimpleNamespace(**vars(self.path.info));changed.st_ino=999;self.path.stat=lambda:changed
        with self.assertRaisesRegex(ValueError,'identity changed'):target.pin_demo('ignored')

    def test_allocated_bytes_are_checked_against_the_streamed_identity(self):
        self.assertEqual(target.read_demo('ignored'),b'\0'*3)
        r=target.pin_demo('ignored');self.assertEqual(r['sha256'],hashlib.sha256(b'\0'*3).hexdigest().upper())
        self.assertEqual(target.io.MAX_FILE,64*1024**2)


if __name__=='__main__':unittest.main()
