"""Cold-expand every source state and check fresh physical-frame witnesses."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .extract_legacy_action_intents_v1 import actual_clocks
from .extract_original_body_inputs_v1 import source_value
from .source_state_deltas_v1 import expand,verify,canonical

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--catalog',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    ref,d=document(a.catalog);io.require(d['sparse_roundtrips_exact']and pin_demo(d['source']['path'])==d['source'],'Exact unchanged original catalog required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required');io.ordinary_path(a.out.parent,(io.SCRATCH,))
    origin,actual,checkpoints=actual_clocks(d['source']['path']);clocks=[(r['label'],r['server_tick'])for r in d['clock']]
    io.require(origin==d['origin']and checkpoints==d['checkpoints']and clocks==[(t,actual[t]['server_tick'])for t in sorted(actual)],'Every real source packet clock required')
    witnesses={1,428,433,459,833,835,1281,1285,3841,3842,6570};io.require(witnesses<={t for t,_ in clocks},'All explicit opening/gap/seam/checkpoint/end witnesses required')
    actors={};lookup={};alive=0;sample_count=0;unknown=collections.Counter();summaries=[]
    for entry in d['actors']:
        ar,actor=document(Path(entry['catalog']['path']));io.require(ar==entry['catalog']and actor['actor']==entry['actor']and set(actor['columns'])==set(d['fields']),'Exact complete actor input required')
        sample_count+=verify(actor['records'],clocks,actor['source_digest'],len(clocks));wire=actor['actor']['pawn_wire'];actors[wire]=actor
        held_angle_changes=0;previous=None;local_alive=0;nonzero_velocity=0;move=collections.Counter()
        for label,tick,v in expand(actor['records'],clocks):
            io.require(set(v)==set(d['fields']),'Fixed complete source columns required')
            if label in witnesses:lookup[label,wire]=v
            if v['m_iHealth']is not None and v['m_iHealth']>0 and v['m_lifeState']==0:
                alive+=1;local_alive+=1;unknown.update(k for k,value in v.items()if value is None);move[v['m_MoveType']]+=1
                nonzero_velocity+=any(v['m_aimPunchAngleVel'])
                if previous is not None and v['m_aimPunchTickBase']==previous['m_aimPunchTickBase']and canonical(v['m_aimPunchAngle'])!=canonical(previous['m_aimPunchAngle']):held_angle_changes+=1
                previous=v
        io.require(local_alive==entry['alive_samples'],'Source alive coverage differs')
        summaries.append(dict(pawn=actor['actor']['pawn'],alive=local_alive,legacy_nonzero_velocity=nonzero_velocity,legacy_angle_changes_at_held_base_tick=held_angle_changes,move_types=dict(move)))
    verify(d['rules_records'],clocks,d['rules_source_digest'],len(clocks));rules={label:v for label,_,v in expand(d['rules_records'],clocks)if label in witnesses}
    frames={r['ordinal']:r for r in d['source_packet_frames']};chosen={r['label']:r['selected_frame_ordinal']for r in d['clock']};alternates={r['frame']['ordinal']:r for r in d['alternate_snapshots']}
    pc=d['toolset']['tools']['audit-entity-fields'];reader=d['packet_reader'];io.require(io.pin(reader['path'])==reader,'Exact frame-indexed reader required')
    rule_id=d['rules_identity'];pawn_cid=None
    # Actor class is recovered from the source schema by the same exact tool
    # used during export; no current-build class id is substituted.
    from .audit_external_player_state_v1 import class_id
    pawn_cid=class_id(Path(d['source']['path']).read_bytes(),'CCSPlayerPawn')
    queries=[dict(tick=t,entity_id=e['actor']['pawn'],serial=e['actor']['pawn_wire']>>14,class_id=pawn_cid,field_paths=[f['path']for f in d['fields'].values()])for t in sorted(witnesses)for e in d['actors']]
    queries.extend(dict(tick=t,field_paths=[f['path']for f in d['rules_fields'].values()],**rule_id)for t in sorted(witnesses))
    temporary=a.out.with_suffix('.temporary-query.json');io.require(not temporary.exists(),'Fresh witness instructions required')
    with temporary.open('x',encoding='utf8')as f:json.dump(dict(queries=queries),f)
    rows=json.loads(subprocess.check_output([reader['path'],d['source']['path'],str(temporary)],timeout=180))
    reverse={tuple(v['path']):k for k,v in d['fields'].items()};rr={tuple(v['path']):k for k,v in d['rules_fields'].items()};seen=set()
    for row in rows:
        ordinal=row['source_frame_ordinal'];label=row['tick'];meta=frames[ordinal]
        io.require(meta['label']==label and meta['command']==row['source_frame_command'],'Actual source frame context differs')
        identity=label,ordinal,row['entity_id'],row['serial'],tuple(row['field_path']);io.require(identity not in seen,'Unique physical field witness required');seen.add(identity)
        if row['class_id']==pawn_cid:
            wire=row['entity_id']|(row['serial']<<14);expected=dict(lookup[label,wire]);name=reverse[tuple(row['field_path'])]
            if ordinal!=chosen[label]:
                alternate=alternates[ordinal];delta=[r['values']for r in alternate['actor_changes']if r['pawn_wire']==wire];io.require(len(delta)==1,'Exact alternate source actor required');expected.update(delta[0])
        else:
            io.require(all(row[k]==v for k,v in rule_id.items()),'Exact source rules witness required');expected=dict(rules[label]);name=rr[tuple(row['field_path'])]
            if ordinal!=chosen[label]:expected.update(alternates[ordinal]['rules_changes'])
        value=None if row['value']=='<absent/default>'else source_value(row['value'])
        io.require(canonical(value)==canonical(expected[name]),'Fresh raw source value differs: '+str(identity))
    expected_witnesses=sum(1 for m in frames.values()if m['label']in witnesses)*(len(d['actors'])*len(d['fields'])+len(d['rules_fields']))
    io.require(len(rows)==expected_witnesses and sample_count==d['actor_packet_cells']==65660 and alive==d['alive_actor_packet_cells']==41646,'Every complete source cell/witness required')
    io.require(io.pin(a.catalog)==ref and pin_demo(d['source']['path'])==d['source'],'Source/catalog changed during cold audit')
    result=dict(schema='original-body-input-catalog-audit.v1',producer=io.pin(__file__),catalog=ref,source=d['source'],reader=reader,actor_packet_cells=sample_count,alive_actor_packet_cells=alive,
        every_sparse_digest_reproduced=True,actual_source_clocks_exact=True,fresh_field_witnesses=len(rows),witness_labels=sorted(witnesses),all_fresh_field_witnesses_exact=True,
        checkpoint_alternates_retained=len(alternates),alive_absent_default_counts=dict(unknown),actor_summary=summaries,
        temporary_query=dict(path=str(temporary),queries=queries),physical_velocity_or_old_recoil_semantics_qualified=False,candidate_changed=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),cells=sample_count,alive=alive,exact_field_witnesses=len(rows),alternate_frames=len(alternates))))

if __name__=='__main__':main()
