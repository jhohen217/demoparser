import importlib.util,struct,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('names',Path(__file__).with_name('read_owned_controller_names_14188_v1.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
    def fixture(self):
        mem={};ph=973<<15|381;ch=10<<15|21
        def put(a,b):
            for j,v in enumerate(b):mem[a+j]=v
        for a,h in [(0x20000+0x14bc,ch),(0x30000+0x6bc,ph),(0x30000+0x92c,ph)]:put(a,struct.pack('<I',h))
        put(0x30000+0x6fc,b'Tone Bone\0')
        class R:
            def read(self,a,n):return bytes(mem.get(a+j,0) for j in range(n))
        identities={381:{'valid':True,'handle':ph,'entity':'0x20000','rtti':{'name':'.?AVC_CSPlayerPawn@@'}},21:{'valid':True,'handle':ch,'entity':'0x30000','rtti':{'name':'.?AVCCSPlayerController@@'}}}
        return R(),lambda r,s,i,b,z:identities[i],put,identities,ph
    def test_actual_schema(self):m.verify_schema()
    def test_exact_spaced_name_and_handles(self):
        r,i,_,_,_=self.fixture();x=m.sample(r,0,0,0,i,[381]);self.assertEqual(x[0]['spec_player_argument'],'"Tone Bone"');self.assertFalse(x[0]['command_dispatched'])
    def test_wrong_serial_and_backlink(self):
        for kind in ('serial','backlink','type'):
            r,i,put,ids,ph=self.fixture()
            if kind=='serial':ids[21]['handle']+=32768
            elif kind=='backlink':put(0x30000+0x92c,struct.pack('<I',ph+32768))
            else:ids[21]['rtti']['name']='.?AVC_BaseEntity@@'
            with self.subTest(kind=kind),self.assertRaises(ValueError):m.sample(r,0,0,0,i,[381])
    def test_unsafe_and_unterminated(self):
        for text in (b'X;quit\0',b'A'*128):
            r,i,put,_,_=self.fixture();put(0x30000+0x6fc,text)
            with self.assertRaises(ValueError):m.sample(r,0,0,0,i,[381])
    def test_duplicate_indices(self):
        r,i,_,_,_=self.fixture()
        with self.assertRaises(ValueError):m.sample(r,0,0,0,i,[381,381])
if __name__=='__main__':unittest.main(verbosity=2)
