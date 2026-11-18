"""Emit each independently known common Aim scalar before full admission.

This closes a delayed-field discontinuity without inventing unknown blend or
cache history. All other task fields, extension timing and opaque bits remain
unchanged. Native continuity and full animation accuracy remain separate gates.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .animtask_context_codec_2000943_v1 import encode_fields
from .audit_body_aim_candidate_v1 import audit
from .qualify_opening_body_history_v1 import metadata, row_inputs
from .source_body_history_admission_v1 import HistoryAdmission


def known_payload(topology, payload, context, selected):
    decoded = B.decode(topology, payload, context)
    aims = [t for t in decoded['tasks'] if t['type_id'] == 14]
    B.io.require(len(aims) == 1, 'Exactly one Aim task required')
    prefix = f"task{aims[0]['index']}.aim."
    B.io.require(selected and set(selected) <= {'member80.raw8','member84.raw8','member97.raw3','member98.raw5'},
                 'Only independently known common fields may be replaced')
    values = {prefix+name: value for name,value in selected.items()}
    stream = dict(decoded['payload'])
    stream['fields'] = [dict(f, raw=values.get(f['name'], f['raw'])) for f in stream['fields']]
    target = encode_fields(stream)
    checked = B.decode(topology, target, context)
    B.io.require(checked['payload']['opaque_tail_raw'] == decoded['payload']['opaque_tail_raw'] and
        all(f['raw'] == values.get(f['name'], f['raw']) for f in checked['payload']['fields'] if f['name'] in values),
        'Exact selected context required')
    B.io.require(all((a['name'],a['offset'],a['width'],a['raw']) == (b['name'],b['offset'],b['width'],b['raw'])
        for a,b in zip(decoded['payload']['fields'],checked['payload']['fields']) if a['name'] not in values),
        'Non-context field changed')
    return target



def complete_recorded_prefix(actual, packet_labels, first, end):
    expected=sorted(label for label in packet_labels if first<=label<end)
    B.io.require(expected and expected[0]==first and actual==expected,
                 'Every recorded packet in the known prefix is required')
    return [label for label in range(first,end) if label not in packet_labels]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('qualification','construction','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--pawns',type=int,nargs='+',required=True)
    args = parser.parse_args(argv)
    B.fresh_directory(args.out)
    qr, qualification = B.io.document(args.qualification)
    rr, construction = B.io.document(args.construction)
    B.io.require(qualification['schema'] == 'opening-body-history-qualification.v1' and
                 construction['qualification'] == qr, 'Exact qualified cohort construction required')
    old_plan_ref, old_plan = B.io.document(qualification['plan']['path'])
    B.io.require(old_plan_ref == qualification['plan'] and
        all(B.io.pin(r['path']) == r for r in qualification['dependencies']+[qualification['producer']]),
        'Qualified scalar history changed')
    base, q, clips, rules, refs = metadata(old_plan)
    mapping = B.ResourceIndexMap.current(); contexts = B.AimWeaponContexts.current(); tools = B.Toolset()
    B.io.require(mapping.reference == qualification['current_resources'] and
        contexts.profile == qualification['current_contexts']['profile'], 'Qualified current environment changed')
    source = Path(construction['candidate']['path']); history = Path(qualification['source']['path'])
    B.io.require(B.pin_demo(source) == construction['candidate'] and B.pin_demo(history) == qualification['source'],
                 'Current construction or canonical history changed')
    B.io.require(len(args.pawns) == len(set(args.pawns)) and set(args.pawns) <=
        {e['actor']['pawn'] for e in qualification['actors']}, 'Distinct admitted pawn selections required')
    packet_labels={f[2]for f in B.wire.frames(history.read_bytes())if f[1]&~64 in (7,13) and f[2]>=2}
    args.out.mkdir(); expected=[]; actors=[]; temporaries=[]
    for pawn in args.pawns:
        entry=next(e for e in qualification['actors'] if e['actor']['pawn']==pawn)
        actor=entry['actor']; ar,actions=B.io.document(entry['actions']['path'])
        B.io.require(ar==entry['actions'], 'Qualified source actions changed'); refs.append(ar)
        raw=args.out/f'temporary-{pawn}.csv'
        subprocess.run([str(tools.tool('demo-writer')),'pose',str(history),'--entity',str(pawn),
                        '--from',str(entry['first_modeled_update']),'--to',str(entry['admitted_emission_start']),
                        '--output',str(raw)],check=True,capture_output=True,timeout=120)
        temporaries.append(raw)
        model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=actor['pawn_wire'],
            interval=base['interval'],settings=q['settings'],initial_context=contexts.cold_context(),
            initial_hand_enabled=False,initial_action_active=False,initial_recovery_active=False)
        certificate=HistoryAdmission(contexts,interval=base['interval'],settings=q['settings'])
        previous_header=None; action_index=0; prefix=[]; first=None; witness=None
        with raw.open(newline='') as stream:
            for row in csv.DictReader(stream):
                if row['life_state']!='0':continue
                tick=int(row['tick'])
                while action_index+1<len(actions['changes']) and actions['changes'][action_index+1]['tick']<=tick:
                    action_index+=1
                action=actions['changes'][action_index]
                header,samples,has_aim=row_inputs(row,base['source_context'],mapping)
                B.io.require(has_aim and action['current_phase_available'] and
                    (previous_header is None or header>=previous_header), 'Qualified continuous source publication required')
                if header!=previous_header:
                    value=model.advance(tick,pawn_wire=actor['pawn_wire'],weapon=action['weapon'],kind=action['kind'],
                                        phase=action['phase'],samples=samples)
                    flags={k:value['event_inputs'][k] for k in ('hand_enabled','action_active','action_ending')}
                    certificate.advance(tick,weapon=action['weapon'],**flags); previous_header=header
                if tick==entry['admitted_emission_start']:
                    B.io.require(certificate.ready and certificate.receipt()==entry['warmup_witness']['certificate'] and
                                 model.snapshot()==entry['warmup_witness']['representative'], 'Full history witness changed')
                    witness=certificate.receipt();continue
                selected={}
                for name,field in (('hand','member80.raw8'),('action','member84.raw8')):
                    if name in certificate.known_at:
                        selected[field]=model.last['fields'][field]
                if len(certificate.contexts)==1:
                    category,kind=next(iter(certificate.contexts))
                    B.io.require(model.last['context']==dict(category=category,type=kind),
                                 'Representative disagrees with all-state context convergence')
                    selected.update({'member97.raw3':category,'member98.raw5':kind})
                if not selected:continue
                top=bytes.fromhex(row['topology_hex'])
                payload=bytes(int(row['b'+str(i)]) for i in range(int(row['payload_len'])))
                target=known_payload(top,payload,base['source_context'],selected)
                first=tick if first is None else first;prefix.append(tick)
                expected.append(dict(pawn=pawn,serial=actor['pawn_wire']>>14,tick=tick,slot=int(row['slot']),
                                     topology=top,payload=target))
        B.io.require(first is not None and witness is not None,'Known-field prefix and unchanged full-history witness required')
        absent=complete_recorded_prefix(prefix,packet_labels,first,entry['admitted_emission_start'])
        actors.append(dict(pawn=pawn,first=first,last=prefix[-1],rows=len(prefix),source_actions=ar,
                           unrecorded_integer_labels=absent,synthetic_rows_added=0,
                           full_history_admission_unchanged=entry['admitted_emission_start'],witness=witness))
    expected.sort(key=lambda r:(r['tick'],r['pawn']))
    cid=B.class_id(source.read_bytes(),'CCSPlayerPawn');writes=[]
    for r in expected:
        # Vector replacement is audited in full; only the two known context fields differ.
        values=[([9,35],'i32',base['source_context']['recipe_version']),([9,33],'u32',len(r['payload']))]
        values += [([9,33,i],'u32',v) for i,v in enumerate(r['payload'])]
        writes += [dict(tick=r['tick'],entity_index=r['pawn'],class_id=cid,serial=r['serial'],
                        field_path=path,value=dict(type=kind,value=value)) for path,kind,value in values]
    schedule=args.out/'schedule.json';schedule.write_text(json.dumps(dict(writes=writes)),encoding='utf8',newline='')
    plan_ref,build_plan=B.io.document(construction['plan']['path'])
    writer=B.io.pin(build_plan['writer']['path']);B.io.require(writer==build_plan['writer'],'Reviewed writer changed')
    candidate=args.out/'candidate.dem'
    done=subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',
                         str(source),str(schedule),str(candidate)],capture_output=True,text=True,timeout=180)
    (args.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');done.check_returncode()
    scopes=[(a['pawn'],a['first'],a['last']) for a in actors]
    checks=audit(tools,source,candidate,expected,class_id=cid,target_version=base['source_context']['recipe_version'],
                 scopes=scopes,last_tick=old_plan['last_tick'],out=args.out)
    temporaries.append(args.out/'temporary-target-query.json')
    tools.check_unchanged();contexts.check_unchanged()
    B.io.require(all(B.io.pin(r['path'])==r for r in refs+[qr,rr,plan_ref,mapping.reference]) and
                 B.pin_demo(source)==construction['candidate'], 'Build input changed')
    result=dict(schema='opening-known-scalar-prefix.v3',producer=B.io.pin(__file__),qualification=qr,
        construction=rr,source=construction['candidate'],candidate=B.pin_demo(candidate),actors=actors,
        writes=len(writes),checks=checks,schedule=B.io.pin(schedule),writer=writer,tools=tools.receipt(),
        retired_temporary=[B.io.pin(p) for p in temporaries],native_pending=True,
        conversion_qualified=False,promoted=False,
        scope='Independently converged hand/action/context fields are emitted at their own admission points. Unknown blend/cache state is not synthesized; full extended-payload admission remains unchanged. Native seams,renderer and full source pose accuracy require validation.')
    with (args.out/'result.json').open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    for path in temporaries:
        B.io.ordinary_path(path,(B.io.SCRATCH,))
        subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:CONTEXT_PREFIX_TEMP -ErrorAction Stop'],
                       env={**os.environ,'CONTEXT_PREFIX_TEMP':str(path)},check=True,capture_output=True)
    print(json.dumps(dict(candidate=result['candidate'],actors=actors)))
    return 0


if __name__=='__main__':raise SystemExit(main())
