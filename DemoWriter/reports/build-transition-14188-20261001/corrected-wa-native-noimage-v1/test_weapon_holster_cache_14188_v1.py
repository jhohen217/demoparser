import struct,unittest
import read_weapon_holster_cache_14188_v1 as m
class Tests(unittest.TestCase):
    def fixture(self):
        item={'valid':True,'handle':15827518,'entity':'0x20000','rtti':{'name':'.?AVC_WeaponAWP@@'}}
        raw=bytearray(65);struct.pack_into('<Q',raw,0,0x20000);raw[8]=1;struct.pack_into('<I',raw,0xc,22577478);struct.pack_into('<i',raw,0x10,0);struct.pack_into('<i',raw,0x14,16);struct.pack_into('<8f',raw,0x20,*range(8));raw[0x40]=1
        class Reader:
            def read(self,a,n):assert a==0x21b80 and n==65;return bytes(raw)
        return Reader(),item,raw
    def call(self,r,i,identity=None):return m.snapshot(r,i,identity or (lambda _:i),lambda:{'pointer':1,'client_tick':3,'client_time':1,'client_frame':10},admitted_client_sha256=m.CLIENT_SHA,ancestry_names=['.?AVC_CSWeaponBase@@',i['rtti']['name']])
    def test_actual_proof_and_exact65bytes(self):
        m.verify();r,i,_=self.fixture();o=self.call(r,i);self.assertEqual(o['cached_parent_full_handle_raw'],22577478);self.assertEqual(o['attachment_index_raw'],16);self.assertEqual(len(o['transform_32bytes_hex']),64);self.assertTrue(o['excluded_from_stable_admission'])
    def test_stale_generation_fatal(self):
        r,i,_=self.fixture();j=dict(i,handle=i['handle']+32768)
        with self.assertRaises(ValueError):self.call(r,i,lambda _:j)
    def test_read_unavailable_observation_retained(self):
        r,i,_=self.fixture();r.read=lambda a,n:b'';self.assertEqual(self.call(r,i)['status'],'read_unavailable')
    def test_nonfinite_raw_retained_not_matrix(self):
        r,i,raw=self.fixture();struct.pack_into('<f',raw,0x20,float('nan'));o=self.call(r,i);self.assertFalse(o['transform_float_words_finite']);self.assertIsNone(o['transform_float_words']);self.assertEqual(o['raw_hex'],raw.hex())
    def test_same_bytes_different_callback_frame_are_raw_equal(self):
        r,i,_=self.fixture();a=self.call(r,i);b=dict(a,raw_clock_bracket=[dict(a['raw_clock_bracket'][0],client_frame=20)]);c=m.compare(a,b);self.assertTrue(c['raw_equal']);self.assertFalse(c['raw_clock_brackets_equal'])
if __name__=='__main__':unittest.main(verbosity=2)
