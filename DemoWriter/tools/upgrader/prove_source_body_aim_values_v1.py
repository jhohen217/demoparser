"""Score source-phase Aim scalars conditional on recorded body clip samplers.

Source events, ownership and compiled timing regenerate the weapon phases.
Recorded body sampler identities/times remain explicit inputs to this scoped
proof; it must not be described as complete source-only body reconstruction.
"""
import argparse
import collections
import csv
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .prove_action_switch_sequence_v1 import context
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .aim_weapon_context_2000943_v1 import AimWeaponContexts
from .body_aim_event_inputs_v1 import AimEventInputs
from .source_body_aim_values_v1 import SourceBodyAimValues
from .animtask_context_codec_2000943_v1 import decode
from .task_resource_index_map_v1 import ResourceIndexMap


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('source-proof','overlay-qualification','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);a.out.mkdir()
    pr,prior=io.document(a.source_proof)
    io.require(prior['schema']=='source-action-switch-timeline-proof.v1','Qualified source action/switch proof required')
    env=prior['resource_bank']['environment']
    bank=ResourceBank(Path(prior['resource_bank']['manifest']['path']).parent.parent,
        exporter=env['exporter']['path'],vrf_library=Path(env['libraries'][0]['path']).parent)
    ctx=context([Path(r['path'])for r in prior['result']['references']],bank)
    qr,q=io.document(a.overlay_qualification);catref,cat=io.document(q['catalog']['path'])
    io.require(catref==q['catalog'],'Body clip catalog changed');clips={}
    for ref in cat['batches']:
        actual,b=io.document(ref['path']);io.require(actual==ref,'Body clip metadata changed')
        clips.update((r['name'],r['metadata'])for r in b['clips'])
    rr,rules=io.document(q['deploy_rules']['path']);io.require(rr==q['deploy_rules'],'Deployment templates changed')
    events=AimEventInputs(clips,rules);mapping=ResourceIndexMap.current();contexts=AimWeaponContexts.current();tools=Toolset()
    raw=a.out/'temporary-body.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',ctx['source']['path'],'--entity',str(ctx['pawn']['index']),
        '--from',str(ctx['ticks'][0]),'--to',str(ctx['ticks'][-1]),'--output',str(raw)],
        check=True,capture_output=True,timeout=120)
    with raw.open(newline='')as stream:native={int(r['tick']):r for r in csv.DictReader(stream)}
    identity=tuple(ctx['pawn'][k]for k in ('index','class_id','serial'))
    phase_seq=SourceWeaponTimingSequence(bank,pawn_index=identity[0],class_id=identity[1],serial=identity[2],
        interval=ctx['interval'],action_scale=1,empty_overlay_tracks=True)
    first=ctx['samples'][ctx['ticks'][0]];name=ctx['names'][first['weapon_states'][str(first['active_handle'])]['m_iItemDefinitionIndex']]
    initial=contexts.get(name,previous=contexts.cold_context())
    io.require(initial['category']==3 and ctx['opening']['kind']=='static_idle','Independently source-proved settled rifle opening required')
    model=SourceBodyAimValues(contexts,events,pawn_wire=ctx['pawn']['index']|(ctx['pawn']['serial']<<14),
        interval=ctx['interval'],settings=q['settings'],initial_context=initial,
        initial_hand_enabled=True,initial_action_active=False,initial_recovery_active=True)
    previous=None;last_header=None;counts=collections.Counter();mismatches=collections.Counter();examples=[]
    codec_context=dict(recipe_version=65539,resource_index_bits=11,mask_index_bits=4,resource_count=1041,mask_count=12)
    for tick in ctx['ticks']:
        source=ctx['samples'][tick];handle=source['active_handle'];weapon=source['weapon_states'][str(handle)]
        name=ctx['names'][weapon['m_iItemDefinitionIndex']]
        seed=ctx['opening']['kind']if previous is None else'draw'if previous!=handle else None
        phase=phase_seq.advance(tick=tick,identity=identity,weapon_handle=handle,weapon=name,ammo=weapon['m_iClip1'],
            seed=seed,action=ctx['actions'].get(tick),server_tick=source['recorded_server_tick'],throw_strength=weapon.get('m_flThrowStrength'))
        io.require(phase['payload'].hex()==source['native_hex'],'Source-generated weapon timeline no longer matches its independent proof')
        counts['phase:'+phase['phase']]+=1
        nr=native[tick];length=int(nr['payload_len'])
        decoded=decode(bytes.fromhex(nr['topology_hex']),bytes(int(nr['b'+str(i)])for i in range(length)),codec_context)
        fields={r['name']:r['raw']for r in decoded['payload']['fields']}
        expected={k.split('.aim.',1)[1]:v for k,v in fields.items()if '.aim.'in k}
        io.require(expected,'Native control row has no Aim task')
        samplers=[(mapping.resource_name(fields[f"task{t['index']}.sample.resource_index"],65539),
                   fields[f"task{t['index']}.sample.normalized_time_raw16"])for t in decoded['tasks']if t['type_id']==1]
        if fields['header']!=last_header:
            output=model.advance(tick,pawn_wire=model.context.pawn_wire,weapon=name,kind=phase_seq.kind,
                                 phase=phase['phase'],samples=samplers)
            last_header=fields['header'];counts['updates']+=1
        else:counts['held']+=1
        for field,value in output['fields'].items():
            counts['fields']+=1
            if value!=expected[field]:
                mismatches[field,phase['phase']]+=1
                if len(examples)<32:examples.append(dict(tick=tick,weapon=name,phase=phase['phase'],field=field,
                    expected=expected[field],generated=value,inputs=output['event_inputs']))
        counts['rows']+=1;previous=handle
    io.require(pin_demo(ctx['source']['path'])==ctx['source'],'Control demo changed');tools.check_unchanged();contexts.check_unchanged()
    raw_ref=io.pin(raw);io.ordinary_path(raw,(io.SCRATCH,))
    # The exporter has completed and the CSV stream is closed. Verify exclusive
    # access, then retire only this exact raw export; demos/metadata stay intact.
    subprocess.run(['powershell.exe','-NoProfile','-Command',
        "$ErrorActionPreference='Stop'; $p=$env:AIM_BODY_RAW_EXPORT; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop"],
        env={**os.environ,'AIM_BODY_RAW_EXPORT':str(raw)},check=True,capture_output=True)
    result=dict(schema='source-phase-conditional-body-aim-values-proof.v1',producer=io.pin(__file__),source_proof=pr,
        source=ctx['source'],references=[r for r,_ in ctx['docs']],opening=ctx['opening'],
        counts=dict(counts),mismatches=[dict(field=k[0],phase=k[1],count=v)for k,v in mismatches.items()],examples=examples,
        all_fields_exact=not mismatches,source_actions_and_current_context_predicted=True,
        native_scalar_outputs_used_as_seeds=False,native_body_sampler_inputs=True,
        initial_context=initial,overlay_qualification=qr,resource_map=mapping.reference,weapon_contexts=contexts.receipt(),
        toolset=tools.receipt(),raw_export=raw_ref,raw_export_retired=not raw.exists(),
        sources=[io.pin(Path(__file__).with_name(n))for n in ('source_body_aim_values_v1.py','source_aim_overlay_values_v1.py',
            'source_aim_values_v1.py','source_aim_context_transition_v1.py','body_aim_event_inputs_v1.py',
            'body_aim_context_sequence_v1.py','source_weapon_timing_sequence_v1.py','prove_action_switch_sequence_v1.py')],
        limitations='Nine Aim scalar outputs from source-predicted phases/contexts, conditional on the recorded body samplers. This does not reconstruct those clips/times or qualify native bones, dead/version0 policy, renderer or full conversion.',
        conversion_qualified=False,promoted=False)
    target=a.out/'proof.json';target.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(report=io.pin(target),counts=dict(counts),mismatches=sum(mismatches.values()),raw_export_retired=not raw.exists())))
    return 0 if not mismatches else 1


if __name__=='__main__':raise SystemExit(main())
