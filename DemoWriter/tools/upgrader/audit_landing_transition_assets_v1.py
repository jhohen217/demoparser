"""Bind the observed base-blend progression to installed transition assets.

This verifies declarations and numeric agreement, not graph-state execution.
The event-conditioned branch and its elapsed state time still need original
source justification; a smaller diagnostic seam never overrides that rule.
"""
import argparse
import hashlib
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from .build_landing_causal_probes_v1 import base_weight
from .source_aim_values_v1 import f32,quantized_unit

RESOURCE='animation/graphs/worldmodel/worldmodel_locomotion.vnmgraph+knife.vnmgraph_c'


def linear_weights(duration,elapsed):
    io.require(type(duration)in(int,float)and duration>0 and elapsed and all(t>=0 for t in elapsed),
               'Positive asset duration and explicit elapsed-time hypothesis required')
    return [quantized_unit(min(1.,f32(f32(t)/f32(duration))),8)for t in elapsed]


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('task-inputs','motion','asset-proof','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);tr,tasks=io.document(args.task_inputs);mr,motion=io.document(args.motion);ar,assets=io.document(args.asset_proof)
    br,bank=io.document(assets['old_graph_bank']['path']);io.require(br==assets['old_graph_bank'],'Original resource bank changed')
    saved=bank['assets'][RESOURCE];cr=io.pin(saved['compiled']['path']);gr,graph=io.document(saved['metadata']['path'])
    io.require(cr==saved['compiled']and gr==saved['metadata'],'Pinned graph payload/metadata changed')
    vpk=io.GAME/'csgo/pak01_dir.vpk';vr=io.pin(vpk);entries,start=vpk_entries(vpk.read_bytes());raw,installed=read_vpk_entry(vpk,start,entries[RESOURCE])
    io.require(raw==Path(cr['path']).read_bytes() and hashlib.sha256(raw).hexdigest().upper()==cr['sha256'],
               'Installed compiled locomotion graph must equal retained metadata source byte-for-byte')
    nodes=graph['m_nodes'];paths=graph['m_nodePaths']
    def node(path,kind):
        matches=[i for i,p in enumerate(paths)if p==path];io.require(len(matches)==1,'Exact graph node path required: '+path)
        i,=matches;n=nodes[i];io.require(n['_class']==kind and n['m_nNodeIdx']==i,'Exact node class/ordinal required');return n
    short=node('SM/Transition Conduit/Transition0','CNmTransitionNode::CDefinition')
    long=node('SM/Transition Conduit/Transition1','CNmTransitionNode::CDefinition')
    state=node('SM/InAir/SM/landing_blend','CNmStateNode::CDefinition')
    event=node('SM/Transition Conduit/ID Event Condition','CNmIDEventConditionNode::CDefinition')
    negate=node('SM/Transition Conduit/Not','CNmNotNode::CDefinition')
    ground=node('SM/Ground','CNmStateNode::CDefinition');machine=node('SM','CNmStateMachineNode::CDefinition')
    inair=node('SM/InAir','CNmStateNode::CDefinition');definition,=[s for s in machine['m_stateDefinitions']if s['m_nStateNodeIdx']==inair['m_nNodeIdx']]
    edge,=[e for e in definition['m_transitionDefinitions']if e['m_nTransitionNodeIdx']==short['m_nNodeIdx']]
    long_edge,=[e for e in definition['m_transitionDefinitions']if e['m_nTransitionNodeIdx']==long['m_nNodeIdx']]
    condition=nodes[edge['m_nConditionNodeIdx']];long_condition=nodes[long_edge['m_nConditionNodeIdx']]
    io.require(condition['_class']==long_condition['_class']=='CNmAndNode::CDefinition'
        and negate['m_nNodeIdx']in long_condition['m_conditionNodeIndices'],'Compiled transition condition edges required')
    io.require(short['m_nTargetStateNodeIdx']==long['m_nTargetStateNodeIdx']==ground['m_nNodeIdx']
        and short['m_nDurationOverrideNodeIdx']==long['m_nDurationOverrideNodeIdx']==-1
        and short['m_blendWeightEasing']==long['m_blendWeightEasing']=='Linear'
        and event['m_eventIDs']==['MS_AIR_FINISHING']and event['m_nSourceStateNodeIdx']==inair['m_nNodeIdx']
        and event['m_nNodeIdx']in condition['m_conditionNodeIndices']and negate['m_nInputValueNodeIdx']==event['m_nNodeIdx'],
        'Exact event-conditioned short/long ground transitions required')
    timed,=[e for e in state['m_timedElapsedEvents']if e['m_ID']=='MS_AIR_FINISHING']
    io.require(state['m_bUseActualElapsedTimeInStateForTimedEvents']and timed['m_comparisionOperator']=='GreaterThanEqual',
               'Actual-elapsed-state event declaration required')
    annotations={}
    for row in motion['rows']:
        a=row['source_annotations'];annotations.setdefault(a['source_body_snapshot_label'],a)
    io.require(annotations[432]['source_motion']['m_fFlags']&1==0 and annotations[433]['source_motion']['m_fFlags']&1
        and tasks['candidate']==motion['candidate'],'Same candidate and actual source landing required')
    selected=[r for r in tasks['rows']if r['label']in(433,434,435)];io.require([r['label']for r in selected]==[433,434,435],'Complete first three landing publications required')
    observed=[base_weight(r)['raw']for r in selected]
    io.require(all(any('/inair_'in s['clip']for s in r['samples'])and any('/walk_'in s['clip']or'/run_'in s['clip']for s in r['samples'])for r in selected),
               'Every selected prefix must actually mix aerial and grounded clip tasks')
    elapsed=[(r['header']-selected[0]['header']+1)/64 for r in selected]
    short_values=linear_weights(short['m_flDuration'],elapsed);long_values=linear_weights(long['m_flDuration'],elapsed)
    io.require(observed==short_values and observed!=long_values,'Exact declared short-branch agreement required')
    proof=dict(schema='installed-landing-transition-input-diagnostic.v1',producer=io.pin(__file__),task_inputs=tr,source_motion=mr,
        asset_proof=ar,historical_bank=br,compiled_graph=cr,metadata=gr,current_vpk=vr,installed_payload=installed,
        resource=RESOURCE,current_payload_equals_retained_metadata_source=True,
        graph_nodes=dict(short=short,long=long,state=state,event=event,condition=condition,long_condition=long_condition,negate=negate,ground=ground,inair=inair,machine_inair=definition),
        publications=[r['label']for r in selected],observed_raw8=observed,
        elapsed_hypothesis_seconds=elapsed,elapsed_hypothesis='First observed landing publication includes one complete1/64second update; subsequent original header deltas add elapsed intervals. No graph-generation-time equivalence claim.',
        short_branch_prediction=short_values,long_branch_prediction=long_values,
        graph_event_state_elapsed_qualified=False,short_branch_choice_from_original_source_qualified=False,
        fixed_hold_is_not_a_graph_justified_repair=True,task_generator_qualified=False,thresholds_changed=False,
        calibration_admission=False,conversion_qualified=False,promoted=False)
    io.require(all(io.pin(r['path'])==r for r in(tr,mr,ar,br,cr,gr,vr)),'Transition proof inputs changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase transition diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(proof,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),observed=observed,short=short_values,long=long_values,branch_choice_qualified=False)))


if __name__=='__main__':main()
