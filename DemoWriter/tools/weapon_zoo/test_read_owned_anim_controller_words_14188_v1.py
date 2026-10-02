"""Real RTTI/identity/StageA acquisition, with memory I/O replaced only."""
import copy,struct,unittest
from tools.weapon_zoo import read_owned_anim_controller_words_14188_v1 as m

class Memory:
    def __init__(self):self.data={};self.names={};self.word_reads=0;self.mutate=None
    def put(self,a,b):self.data.update({a+i:x for i,x in enumerate(b)})
    def u(self,a,v,fmt='Q'):self.put(a,struct.pack('<'+fmt,v))
    def read(self,a,n):
        raw=bytes(self.data[a+i] for i in range(n))
        if a==self.controller+0xb0:
            self.word_reads+=1
            if self.mutate:self.mutate()
        return raw
    def string(self,a):return self.names[a]

def fixture():
    r=Memory();client=0x180000000;anim=0x190000000;size=0x3000000;system=0x25000000;chunk=0x26000000
    e=0x22000000;o=0x23000000;b=0x28000000;scene=0x29000000;cell=0x2a000000;model=0x2b000000;r.controller=b+0x510
    h=(483<<15)|574;oh=(689<<15)|326
    def typed(ptr,vt,col,typ,name):
        r.u(ptr,client+vt);r.u(client+vt-8,client+col);r.put(client+col,struct.pack('<6I',1,0,0,typ,0x888,col));r.names[client+typ+16]=name
    typed(e,0x10000,0x12000,0x14000,'.?AVC_WeaponAWP@@');typed(o,0x10100,0x12100,0x14100,'.?AVC_CSPlayerPawn@@')
    typed(b,0x10200,0x12200,0x14200,'.?AVCBodyComponentBaseAnimGraph@@');typed(scene,0x1c3eec8,0x1f0afd8,0x14300,'.?AVCSkeletonInstance@@')
    for i,p,handle in [(574,e,h),(326,o,oh)]:
        r.u(system+0x10+8*(i//512),chunk);record=chunk+112*(i%512);r.u(record,p);r.u(record+0x10,handle,'I');r.u(p+0x10,record)
    r.u(e+0x30,b);r.u(e+0x330,scene);r.u(e+0x520,oh,'I');r.u(scene+0x30,e);r.u(scene+0x1e0,cell);r.u(cell,model)
    r.u(e+0x380,2473296462,'I');r.u(e+4752+80+442,9,'H')
    nameptr=0x2c000000;r.u(scene+0x1e8,nameptr);r.names[nameptr]=m.AWP_MODEL
    r.put(r.controller+0xb0,struct.pack('<IffIf',1,1783.921875,0.0,0,1.0));r.put(e+0x3b4,struct.pack('<ff',0.0,1799.625))
    ident=m.owned.identity(r,system,574,client,size);owner=m.owned.identity(r,system,326,client,size)
    rec={'identity':ident,'presentation':{'owner_handle':oh,'owner':owner,'scene':hex(scene),'scene_model_name':m.AWP_MODEL}}
    schema=m.verify()[0];args=(r,system,client,size,anim,size,rec,1234,{'created_utc_ticks':639265000000000000},'A'*64,schema)
    return r,args,chunk,574

class ActualSample(unittest.TestCase):
    def test_exact_native_word_bytes_and_pointer_acquisition(self):
        r,a,_,_=fixture();v=m.sample(*a)
        self.assertEqual(v['m_hSequence_raw_u32'],1);self.assertEqual(v['float_words']['m_flSeqStartTime']['f32'],1783.921875)
        self.assertEqual(v['float_words']['m_flAnimTime']['f32'],0.0);self.assertEqual(v['float_words']['m_flSimulationTime']['f32'],1799.625)
        self.assertTrue(v['pointer_acquisition']['stable_two_pass']);self.assertEqual(r.word_reads,1)
    def test_full_serial_changed_after_raw_read_is_refused(self):
        r,a,chunk,i=fixture();r.mutate=lambda:r.u(chunk+112*(i%512)+0x10,a[6]['identity']['handle']+(1<<15),'I')
        with self.assertRaisesRegex(ValueError,'generation'):m.sample(*a)
        self.assertEqual(r.word_reads,1)
    def test_owner_changed_after_read_is_refused(self):
        r,a,_,_=fixture();r.mutate=lambda:r.u(int(a[6]['identity']['entity'],0)+0x520,0xffffffff,'I')
        with self.assertRaisesRegex(ValueError,'owner'):m.sample(*a)
    def test_foreign_body_type_refused_before_words(self):
        r,a,_,_=fixture();r.names[a[2]+0x14200+16]='.?AVCBodyComponentSkeletonInstance@@'
        with self.assertRaisesRegex(ValueError,'body RTTI'):m.sample(*a)
        self.assertEqual(r.word_reads,0)
    def test_nonfinite_native_start_word_refused(self):
        r,a,_,_=fixture();r.u(r.controller+0xb4,0x7fc00000,'I')
        with self.assertRaisesRegex(ValueError,'Nonfinite'):m.sample(*a)
    def test_unsafe_output_refused_by_actual_existing_writer(self):
        with self.assertRaises(ValueError):m.failure.safe_output(m.ROOT/'outside-scratch.json')

if __name__=='__main__':unittest.main()
