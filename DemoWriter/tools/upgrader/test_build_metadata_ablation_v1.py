import struct
import unittest

import cramjam
from .build_metadata_ablation_v1 import rewrite
from .external_cs2_upgrader_v1 import wire,payload


def field(tag,value):
    return wire.encvar(tag*8+(2 if isinstance(value,bytes)else 0))+(wire.encvar(len(value))+value if isinstance(value,bytes)else wire.encvar(value))


def stream(messages):
    bits=wire.bitarray(endian='little')
    for kind,body in messages:
        if kind<16:bits.extend(wire.int2ba(kind,length=6,endian='little'))
        else:
            bits.extend(wire.int2ba((kind&15)|16,length=6,endian='little'))
            bits.extend(wire.int2ba(kind>>4,length=4,endian='little'))
        raw=wire.bitarray(endian='little');raw.frombytes(wire.encvar(len(body))+body);bits.extend(raw)
    return bits.tobytes()


def fixture():
    def frame(kind,tick,data,compressed=False):
        if compressed:data=bytes(cramjam.snappy.compress_raw(data));kind|=64
        return wire.encvar(kind)+wire.encvar(tick)+wire.encvar(len(data))+data
    header=field(2,14155)+field(13,10772)+field(5,b'de_nuke')
    info=field(1,14155)+field(3,1)+field(4,1)+field(15,b'de_nuke')
    packet=field(3,stream([(4,field(1,100)),(55,b'opaque entity data'),(207,b'opaque event')]))
    rows=[frame(1,0,header),frame(8,0,field(3,stream([(40,info),(55,b'unchanged signon')])) ,True),
          frame(7,1,packet),frame(13,1,field(1,b'tables')+field(2,packet),True),
          frame(2,2,b'info'),frame(15,2,b'strings')]
    data=bytearray(b'PBDEMS2\0'+b'\0'*8+b''.join(rows))
    struct.pack_into('<II',data,8,16+sum(map(len,rows[:4])),16+sum(map(len,rows[:5])))
    return bytes(data)


class MetadataAblationTests(unittest.TestCase):
    def test_each_factor_preserves_entity_events_tables_and_other_metadata(self):
        source=fixture()
        for kwargs,changed in [({'dedicated':0},{1}),({'header_protocol':14198},{0}),
                               ({'server_protocol':14198},{1}),({'header_protocol':14198,'server_protocol':14198},{0,1})]:
            target,proof=rewrite(source,**kwargs)
            before=list(wire.frames(source));after=list(wire.frames(target))
            self.assertEqual({i for i,(a,b)in enumerate(zip(before,after))if a[4]!=b[4]},changed)
            self.assertEqual([payload(a)for a in before[2:]],[payload(a)for a in after[2:]])
            self.assertTrue(proof['entity_and_animation_bits_exact'])
            for offset in struct.unpack_from('<II',target,8):self.assertIn(offset,{r[0]for r in after})

    def test_noop_and_unrequested_or_invalid_changes_refuse(self):
        for kwargs in ({},{'header_protocol':14155},{'dedicated':2}):
            with self.assertRaises(ValueError):rewrite(fixture(),**kwargs)
