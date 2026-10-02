"""Actual cache-v2 and frozen pause-helper paths with only memory callbacks mocked."""
import copy,importlib.util,struct,sys,unittest
from pathlib import Path
from unittest.mock import Mock

D=Path(__file__).resolve().parent
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
m=load(D/'read_weapon_holster_cache_14188_v3.py','holster_cache_v2_tests')
fixture=load(Path(m.pause.raw.__file__).with_name('test_read_owned_pause_client_clock_14188_v1.py'),'holster_cache_v2_mem')
CLIENT,ENGINE,CLOCK=fixture.CLIENT,fixture.ENGINE,fixture.CLOCK

def make_raw(parent=0x12345678):
    raw=bytearray(65);struct.pack_into('<Q',raw,0,0x20000);raw[8]=1
    struct.pack_into('<I',raw,0xc,parent);struct.pack_into('<i',raw,0x10,0);struct.pack_into('<i',raw,0x14,16)
    struct.pack_into('<8f',raw,0x20,*range(8));raw[0x40]=1;return bytes(raw)

class Memory(fixture.FakeMemoryReader):
    def __init__(self,raw=None):
        super().__init__();self.put(CLOCK+0x44,'i',6000);self.raw=raw or make_raw();self.calls=0;self.frames=0;self.raw_samples=None
    def read(self,address,size):
        if address==CLOCK+4:
            self.frames+=1;self.put(CLOCK+4,'i',self.frames);self.put(CLOCK+0x30,'f',100+self.frames/64)
            return bytes(self.memory[address+i] for i in range(size))
        if address==0x21b80:
            self.calls+=1
            raw=(self.raw_samples[self.calls-1] if self.raw_samples and self.calls<=len(self.raw_samples) else self.raw)
            return raw[:size]
        return super().read(address,size)

ITEM={'valid':True,'index':0x20000&0x7fff,'handle':0x20000,'entity':'0x20000','identity':'0x21000','rtti':{'name':'.?AVC_WeaponAWP@@'}}
OWNER={'valid':True,'index':95,'handle':0x1005f,'entity':'0x30000','identity':'0x31000','rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
CTX={'owner':{'created_utc_ticks':123,'owner_token':'n14185_owner_fixture'},
 'modules':{'client.dll':(CLIENT,m.pause.raw.world.owned.GAME/'csgo/bin/win64/client.dll'),
            'engine2.dll':(ENGINE,m.pause.raw.world.owned.GAME/'bin/win64/engine2.dll')},
 'entity_system_join':{'join':True,'entity_system':'0x50000'},
 'weapon_context':{'identity':ITEM,'owner':OWNER,'owner_handle_raw':0x1005f,
                   'scene_owner':'0x20000','scene_parent':'0x50000',
                   'typed_scene_parent':{'scene_parent_handle':0x30000,'scene_parent_name_raw_u32':7,
                     'scene_parent_first_word_legacy_u32':0x30000,
                     'scene_parent_read_contract':'typed owner; raw legacy word retained'}}}

class CacheV2Tests(unittest.TestCase):
    def call(self,reader,context_fn=None,identity_fn=None):
        return m.snapshot(reader,ITEM,identity_fn or (lambda idx:ITEM),context_fn or (lambda:copy.deepcopy(CTX)),copy.deepcopy(CTX),
            client_base=CLIENT,engine2_base=ENGINE,admitted_client_sha256=m.CLIENT_SHA,
            ancestry_names=['.?AVC_CSWeaponBase@@',ITEM['rtti']['name']])

    def test_actual_two_pass_allows_client_time_only_drift_and_preserves_raw_parent_opaque(self):
        r=Memory();result=self.call(r)
        self.assertEqual(r.calls,2);self.assertTrue(result['sampled_state_equal'])
        self.assertFalse(result['strict_client_cursor_equal'])
        self.assertEqual(len(result['engine_pause_two_pass']['observations']),3)
        self.assertEqual(result['raw_length'],65)
        self.assertEqual(result['after']['cached_parent_full_handle_raw'],0x12345678)
        self.assertIn('opaque',result['after']['cached_parent_semantics'])
        self.assertEqual(result['after']['context_before']['weapon_context']['typed_scene_parent'],CTX['weapon_context']['typed_scene_parent'])

    def test_raw_cache_change_rejected_and_both_samples_retained(self):
        r=Memory();r.raw_samples=[make_raw(),make_raw(parent=0x87654321)]
        with self.assertRaisesRegex(ValueError,'Two-pass collected state changed') as ex:self.call(r)
        evidence=ex.exception.holster_cache_raw_evidence
        self.assertEqual(len(evidence['samples']),2)
        self.assertNotEqual(evidence['samples'][0]['raw_hex'],evidence['samples'][1]['raw_hex'])

    def test_fresh_identity_and_full_parent_context_mutation_rejected(self):
        r=Memory();calls=[0]
        def contexts():
            calls[0]+=1;value=copy.deepcopy(CTX)
            # First helper bracket and pre-read are stable; mutation occurs during first cache sample.
            if calls[0]>=3:value['weapon_context']['typed_scene_parent']['scene_parent_handle']+=1
            return value
        with self.assertRaises(ValueError) as ex:self.call(r,contexts)
        self.assertTrue(getattr(ex.exception,'engine_pause_two_pass_evidence',None) or getattr(ex.exception,'holster_cache_raw_evidence',None))
        self.assertEqual(r.calls,1)
        r=Memory();wrong=dict(ITEM,handle=ITEM['handle']+0x8000)
        with self.assertRaisesRegex(ValueError,'identity changed') as ex:self.call(r,identity_fn=lambda _:wrong)
        self.assertEqual(ex.exception.holster_cache_raw_evidence['samples'],[])

    def test_postread_context_or_identity_exception_keeps_raw_operand(self):
        for failing in ('context','identity'):
            with self.subTest(failing=failing):
                r=Memory();context_calls=[0];identity_calls=[0]
                def context_reader():
                    context_calls[0]+=1
                    if failing=='context' and context_calls[0]==3:raise OSError('context reread failed')
                    return copy.deepcopy(CTX)
                def identity(index):
                    identity_calls[0]+=1
                    if failing=='identity' and identity_calls[0]==2:raise OSError('identity reread failed')
                    return ITEM
                with self.assertRaises(OSError) as ex:self.call(r,context_reader,identity)
                self.assertEqual(r.calls,1)
                self.assertEqual(ex.exception.holster_cache_raw_evidence['samples'][0]['raw_hex'],make_raw().hex())

    def test_short_read_fails_closed_and_retains_partial_operand(self):
        r=Memory(raw=make_raw()[:29])
        with self.assertRaises(ValueError) as ex:self.call(r)
        evidence=ex.exception.holster_cache_raw_evidence
        self.assertEqual(evidence['samples'][0]['raw_length'],29)
        self.assertEqual(evidence['samples'][0]['raw_hex'],make_raw()[:29].hex())

    def test_engine_tick_pointer_and_fraction_drift_are_rejected_with_raw_samples(self):
        cases=['tick','fraction','pointer']
        # The collector-triggered mutation occurs after the first full cache sample.
        for label in cases:
            with self.subTest(label=label):
                r=Memory();orig=r.read;done=[False]
                def read(a,n):
                    if a==0x21b80 and not done[0]:
                        data=orig(a,n);done[0]=True
                        if label=='tick':
                            address=fixture.PLAYBACK+m.pause.raw.pause.PLAYBACK_FIELDS['tick_i32'][0]
                            r.put(address,'i',struct.unpack('<i',orig(address,4))[0]+1)
                        elif label=='fraction':r.put(fixture.PLAYBACK+0x2c355c,'f',0.25)
                        else:
                            new_clock=CLOCK+0x1000;r.put(CLIENT+0x222BE98,'Q',new_clock)
                            r.put(new_clock+4,'i',99);r.put(new_clock+0x30,'f',102);r.put(new_clock+0x44,'i',6000)
                        return data
                    return orig(a,n)
                r.read=read
                with self.assertRaises(ValueError) as ex:self.call(r)
                ev=getattr(ex.exception,'holster_cache_raw_evidence',None) or getattr(ex.exception,'engine_pause_two_pass_evidence',None)
                self.assertIsNotNone(ev)

    def test_compare_exports_legacy_fields_without_clock_as_raw_identity(self):
        r=Memory();result=self.call(r)
        self.assertTrue(m.compare(result['before'],result['after'])['raw_equal'])
        self.assertIn('strict_client_cursor_equal',m.compare(result,result))


class DiagnosticTickCases(unittest.TestCase):
    call=CacheV2Tests.call
    def test_external_integer_tick_drift_is_retained_without_cache_mutation(self):
        class DriftMemory(Memory):
            def read(self,address,size):
                if address==CLOCK+0x44:self.put(CLOCK+0x44,'i',6000+self.frames%2)
                return super().read(address,size)
        reader=DriftMemory();result=self.call(reader)
        self.assertEqual(reader.calls,2);self.assertTrue(result['diagnostic_only'])
        self.assertFalse(result['engine_pause_two_pass']['strict_client_cursor_equal'])
        self.assertTrue(result['engine_pause_two_pass']['original_strict_guard_would_reject'])
        self.assertEqual(result['before']['raw_hex'],result['after']['raw_hex'])
if __name__=='__main__':unittest.main(verbosity=2)
