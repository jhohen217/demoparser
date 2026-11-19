"""Bind an unchanged, audited source revision before a new calibration seal.

Only the candidate identity and fresh evidence destinations change. The full
reference ancestry, both207-pair controls,19candidate pairs, numeric formulas
and the prior failed entry evidence remain explicit.
"""
import argparse
import copy
import json
import time
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .ground_context_seam_policy_v4 import design_at


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','construction','prior-comparison','out-prefix'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    dr,parent=design_at(args.design);br,build=io.document(args.construction)
    rr,prior=document(args.prior_comparison);vr,revision=io.document(prior['revision']['path'])
    io.require(br==prior['construction']==revision['construction'] and vr==prior['revision']
        and build['source']==parent['candidate'] and build['candidate']==revision['candidate']
        and io.pin(build['source']['path'])==build['source'] and io.pin(build['candidate']['path'])==build['candidate']
        and build['rows']==22 and build['interval']==[428,449]
        and build['checks']['all_target_bytes_slots_topologies_resident_verified']
        and build['checks']['events_preserved']==768 and build['existing_full19_focus_preserved']
        and prior['original19_gate']['expected_pairs']==19 and not prior['original19_gate']['passed']
        and prior['additional_entry_gate']['expected_pairs']==2 and not prior['additional_entry_gate']['passed'],
        'Exact conserved source revision and preserved full prior failures required')
    prefix=args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH),'Dockcase validation destination required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,));design=copy.deepcopy(parent)
    def write(path,value):
        io.require(not path.exists(),'Fresh pre-seal validation artifact required')
        with path.open('x',encoding='utf8',newline='')as stream:json.dump(value,stream,indent=2);stream.write('\n')
        return io.pin(path)
    plans={}
    for name,ref in parent['capture_plans'].items():
        original_ref,plan=io.document(ref['path']);io.require(original_ref==ref,'Original capture plan changed')
        if name=='candidate':
            plan=dict(plan,source=build['candidate'],previous=ref,source_revision=br,
                purpose='Unchanged source-derived C2 under new genuine yaw coverage; full original19pairs,entry remains separately unqualified.')
        plans[name]=write(Path(str(prefix)+'.'+name+'-plan.json'),plan)
    design.update(producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),candidate=build['candidate'],
        capture_plans=plans,previous_design=dr,source_revision_binding=dict(construction=br,
            prior_comparison=rr,prior_revision=vr,candidate_bytes_changed=False,
            prior_failed_results_replaced=False,additional_entry_gate=prior['additional_entry_gate'],
            entry_remains_unqualified=True),global_converter_qualified=False)
    for name,entry in design['controls'].items():
        observation=Path(str(prefix)+'-'+name)/'result.json'
        io.require(not observation.parent.exists(),'Control native output cannot predate calibration')
        entry['observation']=str(observation)
    observation=Path(str(prefix)+'-candidate')/'result.json'
    io.require(not observation.parent.exists(),'Candidate native output cannot predate calibration')
    design['candidate_capture']['candidate_observation']=str(observation)
    path=Path(str(prefix)+'.design.json');ref=write(path,design);design_at(path)
    io.require(io.pin(args.design)==dr and io.pin(args.construction)==br
               and io.pin(args.prior_comparison)==rr,'Revision inputs changed')
    print(json.dumps(dict(design=ref,candidate=build['candidate'],prior_failures_preserved=True,
                         candidate_pairs=19,entry_qualified=False)))


if __name__=='__main__':main()
