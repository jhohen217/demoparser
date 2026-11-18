"""Bind the recorded simulation-tick bytes to a loaded int32 builtin type.

Type-object equality to the independent health positive control establishes
representation only. It does not establish replication or a bone timestamp.
"""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v1 import load_audit
from .current_capture_2000939.qualify_simulation_primitive_types_2000946_v1 import validate_types


def simulation_tick(field,type_object):
    decl=field['declaration'];raw=bytes.fromhex(field['raw_hex'])
    io.require(decl['schema_class']=='C_BaseEntity' and decl['field']=='m_nSimulationTick' and
        decl['offset']==0x390 and decl['read_width_bytes']==len(raw)==4 and
        int(decl['loaded_type_word_hex'],16)==type_object,
        'Exact schema-bound field and independently loaded int32 type required')
    value=struct.unpack('<i',raw)[0]
    io.require(value==field['i32_candidate'],'Recorded int32 interpretation differs')
    return value


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--audit',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase type report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    ar,audit,native=load_audit(args.audit)
    references={json.dumps(r['graph_fields']['_simulation_time_primitive']['proof'],sort_keys=True)for r in audit['rows']}
    io.require(len(references)==1,'One exact owned-process loaded type proof required')
    expected=json.loads(next(iter(references)));pr,proof=io.document(expected['path'])
    io.require(pr==expected and proof['qualified'] and proof['owned_process_birth_filetime']==native['process_birth_filetime'],
               'Qualified same-process primitive proof required');validate_types(proof['fields'])
    positive=next(r for r in proof['fields']if r['field']=='m_iHealth')
    counts=collections.Counter();examples=[]
    for row in audit['rows']:
        field=row['graph_fields']['_component_epoch_candidates']['fields']['pawn']['m_nSimulationTick']
        value=simulation_tick(field,positive['type_object']);counts[value]+=1
        if len(examples)<3:examples.append(dict(demo_label=row['demo_label'],client_tick=row['client_tick'],
                                              value=value,raw_hex=field['raw_hex']))
    result=dict(schema='recorded-simulation-tick-int32-proof.v1',producer=io.pin(__file__),audit=ar,
        loaded_primitive_proof=pr,int32_positive_control='C_BaseEntity.m_iHealth',
        type_object=positive['type_object'],samples=sum(counts.values()),counts={str(k):v for k,v in sorted(counts.items())},
        examples=examples,representation_qualified=True,replication_qualified=False,
        bone_evaluation_timestamp_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),samples=result['samples'],minimum=min(counts),maximum=max(counts))))
    return 0


if __name__=='__main__':raise SystemExit(main())
