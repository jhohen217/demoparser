from pathlib import Path
import tempfile, unittest, struct
from tools.weapon_zoo import audit_cumulative_attachment_preservation_14188_v2 as p

def vi(n):
    out=bytearray()
    while n>127:out.append((n&127)|128);n>>=7
    out.append(n);return bytes(out)
def message_data(rows):
    bits=[]
    def put(n,width):bits.extend((n>>i)&1 for i in range(width))
    for typ,data in rows:
        if typ<16:put(typ,6)
        else:put((typ&15)|16,6);put(typ>>4,4)
        for x in vi(len(data))+data:put(x,8)
    while len(bits)%8:bits.append(0)
    return bytes(sum(bits[i+j]<<j for j in range(8)) for i in range(0,len(bits),8))
def demo(rows,extra=b'\x08\x01',tick=1549):
    data=message_data(rows);packet=extra+b'\x1a'+vi(len(data))+data
    frame=vi(7)+vi(tick)+vi(len(packet))+packet
    return b'PBDEMS2\0'+struct.pack('<II',16+len(frame),0)+frame+b'\x02\x00\x00'

class Preservation(unittest.TestCase):
    def test_only_current_recipe_paths_are_excluded(self):
        self.assertTrue(p.allowed_recipe(1549,326,'<vector length> U32(5)',[12,58]))
        self.assertTrue(p.allowed_recipe(2547,298,'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_topology Binary([])',[12,58,31,0]))
        for tick,actor,head,path in [(1548,326,'<vector length> U32(2)',[12,58]),(2548,326,'<vector length> U32(2)',[12,58]),(1549,574,'<vector length> U32(2)',[12,58]),(1549,326,'CWeaponAWP.m_hSequence U32(1)',[4,9]),(1549,326,'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_nSerializationVersion U32(1)',[12,61])]:
            self.assertFalse(p.allowed_recipe(tick,actor,head,path))
    def field(self,rows,declared=None):
        return str(len(rows) if declared is None else declared)+' field writes\n  tick 1549\n'+''.join('  entity '+x+'\n' for x in rows)
    def test_complete_count_header_and_recipe_changes(self):
        with tempfile.TemporaryDirectory() as d:
            a=Path(d)/'a';b=Path(d)/'b'
            non='574 CWeaponAWP.m_hSequence U32(5) path [4, 9] bits 32:05000000'
            a.write_text(self.field(['326 <vector length> U32(3) path [12, 58] bits 32:03000000',non]))
            b.write_text(self.field(['326 <vector length> U32(2) path [12, 58] bits 32:02000000',non]))
            self.assertEqual(p.fields_digest(a)['nonrecipe_sha256'],p.fields_digest(b)['nonrecipe_sha256'])
            b.write_text(self.field([non.replace('U32(5)','U32(1)').replace('05000000','01000000')]))
            self.assertNotEqual(p.fields_digest(a)['nonrecipe_sha256'],p.fields_digest(b)['nonrecipe_sha256'])
    def test_absent_or_unparsed_field_length_refused(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'bad';f.write_text(self.field(['326 malformed row'],2))
            with self.assertRaisesRegex(ValueError,'completeness'):p.fields_digest(f)
    def compare(self,a,b):
        with tempfile.TemporaryDirectory() as d:
            x=Path(d)/'a';y=Path(d)/'b';x.write_bytes(a);y.write_bytes(b);return p.raw_messages(x,y)
    def test_packet_entity_only_change_positive(self):
        r=self.compare(demo([(1,b'keep'),(55,b'old')]),demo([(1,b'keep'),(55,b'new-long')]))
        self.assertEqual(r['changed_outer_frame_ticks'],[1549]);self.assertTrue(r['changed_frames'][0]['nondata_packet_envelope_byte_identical'])
    def test_nonentity_envelope_order_and_outside_tick_refused(self):
        original=demo([(1,b'keep'),(55,b'old')])
        cases=[demo([(1,b'changed'),(55,b'new')]),demo([(1,b'keep'),(55,b'new')],extra=b'\x08\x02'),demo([(55,b'new'),(1,b'keep')]),demo([(1,b'keep'),(55,b'new')],tick=1548)]
        for altered in cases:
            with self.assertRaises(ValueError):self.compare(original,altered)
    def test_duplicate_entity_and_invalid_fileinfo_refused(self):
        with self.assertRaises(ValueError):self.compare(demo([(55,b'old')]),demo([(55,b'new'),(55,b'extra')]))
        original=demo([(55,b'old')]);altered=original[:8]+(17).to_bytes(4,'little')+original[12:]
        with self.assertRaisesRegex(ValueError,'Preamble'):self.compare(original,altered)
    def test_actual_original_container_self_comparison(self):
        r=p.raw_messages(p.BASE,p.BASE);self.assertEqual(r['changed_outer_frame_ticks'],[]);self.assertGreater(r['outer_frames'],10000)

if __name__=='__main__':unittest.main()
