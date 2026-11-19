"""Export compact recorded motion histories for a genuine native control.

Private native velocity/intent/state never enter this source catalog. Packet
positions remain positions; estimates are computed by a separate policy.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .extract_original_body_inputs_v1 import chain,source_value
from .external_cs2_upgrader_v1 import wire
from .audit_running_pose_v1 import packet_server_clock
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile
from .source_state_deltas_v1 import States,verify


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('control','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--section',choices=('live_server_ground','live_server_selector'),required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,c=document(a.control);live=c[a.section]
    io.require(c['owned_process_closed']and c['process_exit_code']==0 and live['settings_restored'],'Closed restored genuine control required')
    source=c['recorded_demo'];io.require(pin_demo(source['path'])==source,'Untouched recorded source required')
    data=Path(source['path']).read_bytes();frames=list(wire.frames(data));labels={f[2]for f in frames if f[1]&~64 in(7,13)and f[2]>=2}
    clocks=packet_server_clock(data,labels);native_ticks=[r['global_tick_candidate']for w in live['windows']for r in w['rows']]
    first,last=min(native_ticks)-3,max(native_ticks)+3;clocks={t:label for t,label in clocks.items()if first<=t<=last}
    io.require(set(native_ticks)<=set(clocks),'Exact native/SourceTV tick coverage required')
    serializers,schema=schema_from_demo(data,cramjam.snappy.decompress_raw);descriptors={}
    for name in('m_angEyeAngles','m_fFlags','m_MoveType','m_flFriction'):descriptors[name]=chain(serializers,'CCSPlayerPawn',(name,))
    for name in('m_angRotation',*('m_'+part+axis for part in('cell','vec')for axis in'XYZ')):
        descriptors[name]=chain(serializers,'CCSPlayerPawn',('CBodyComponent',name))
    descriptors['m_flDuckAmount']=chain(serializers,'CCSPlayerPawn',('m_pMovementServices','m_flDuckAmount'))
    identity=dict(entity_id=c['local_player']['pawn_index'],serial=c['local_player']['pawn_wire_handle']>>14,class_id=class_id(data,'CCSPlayerPawn'))
    reverse={tuple(d['path']):name for name,d in descriptors.items()};by_label={label:t for t,label in clocks.items()}
    a.out.mkdir();query=a.out/'temporary-query.json';encoder=States();tools=Toolset();duplicates=[];unknown=collections.Counter();ticks=sorted(clocks)
    for start in range(0,len(ticks),128):
        selected=ticks[start:start+128];query.write_text(json.dumps(dict(queries=[dict(tick=clocks[t],field_paths=[d['path']for d in descriptors.values()],**identity)for t in selected])),encoding='utf8')
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(query)],timeout=180)
        io.require(len(raw)<8*1024**2,'Bounded recorded-motion reply required')
        rows,repeat=reconcile(json.loads(raw),{f[2]for f in frames if f[1]&~64==13});duplicates.extend(repeat);values=collections.defaultdict(dict)
        for row in rows:
            io.require(all(row[k]==v for k,v in identity.items())and row['tick']in by_label,'Exact control pawn generation required')
            tick=by_label[row['tick']];name=reverse[tuple(row['field_path'])]
            io.require(name not in values[tick]and row['schema_type']==descriptors[name]['schema_type'],'Unique typed source motion required')
            value=None if row['value']=='<absent/default>'else source_value(row['value']);values[tick][name]=value
            if value is None:unknown[name]+=1
        for t in selected:
            io.require(set(values[t])==set(descriptors),'Complete source motion field set required')
            encoder.observe(clocks[t],t,values[t])
    actual_clocks=[(clocks[t],t)for t in ticks];digest=encoder.digest.hexdigest().upper();verify(encoder.records,actual_clocks,digest,len(ticks))
    tools.check_unchanged();io.require(pin_demo(source['path'])==source and io.pin(a.control)==cr,'Control source changed')
    result=dict(schema='control-source-motion-inputs.v1',producer=io.pin(__file__),control=cr,section=a.section,source=source,source_schema=schema,
        pawn_identity=identity,descriptors=descriptors,clock=[dict(label=label,server_tick=t)for label,t in actual_clocks],records=encoder.records,
        source_digest=digest,samples=encoder.samples,absent_default_counts=dict(unknown),identical_checkpoint_fields=duplicates,toolset=tools.receipt(),
        native_values_used=False,positions_claimed_physical_velocity=False,conversion_qualified=False,temporary_query=str(query))
    out=a.out/'catalog.json'
    with out.open('x',encoding='utf8')as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(report=io.pin(out),samples=encoder.samples,unknown=dict(unknown))))


if __name__=='__main__':main()
