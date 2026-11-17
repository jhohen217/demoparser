"""Score complete source-only clocks across nine fire-return reloads."""
import argparse
import collections
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .prove_action_switch_sequence_v1 import context,score
from .dockcase_output_path_v1 import fresh_directory


def prove(references,bank):
    ctx=context(references,bank,control_flag='return_reload_control_requested')
    observed=[]
    class ObservedSequence(SourceWeaponTimingSequence):
        def advance(self,**kwargs):
            if kwargs.get('action')=='reload':
                io.require(self.kind=='gun','Gun reload source required')
                if self.clock.phase=='return' and self.clock.return_from=='fire':
                    clock=self.clock.clock;age=kwargs['tick']-clock.first
                    observed.append(dict(tick=kwargs['tick'],return_age_ticks=age,progress=clock.progress))
            return super().advance(**kwargs)
    result=score(ctx,bank,sequence_type=ObservedSequence)
    io.require(not result['mismatches'] and not result['timestamp_mismatches'],'Nested reload timeline differs')
    bins=collections.Counter('early'if r['return_age_ticks']<=4 else'middle'if r['return_age_ticks']<=8 else'late'for r in observed)
    io.require(observed,'At least one source-proven reload during fire return required')
    result.update(source=ctx['source'],capture=ctx['capture_ref'],references=[r for r,d in ctx['docs']],
        window=[ctx['ticks'][0],ctx['ticks'][-1]],opening=ctx['opening'],reloads=observed,phase_bins=dict(bins),
        source_actions=ctx['actions'],native_recipe_used_as_input=False,
        native_gameplay_animation_state_or_time_used_as_input=False)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference-group',type=Path,action='append',required=True,
        help='Closed recording references.json; each recording is scored as a separate uninterrupted timeline')
    for k in('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library)
    results=[]
    for path in a.reference_group:
        _,group=io.document(path)
        results.append(prove([Path(r)for r in group['references']],bank))
    io.require(len({r['source']['sha256'] for r in results})==len(results),'Independent recording groups required')
    bins=collections.Counter()
    for r in results:bins.update(r['phase_bins'])
    io.require(all(bins[k]>=3 for k in('early','middle','late')),
        'Three accepted source reloads in each early/middle/late return phase required across the independent recordings')
    names=('gun_timing_clock_v1.py','source_weapon_timing_sequence_v1.py','source_action_timing_v1.py',
        'source_gameplay_timestamp_v1.py','prove_action_switch_sequence_v1.py','viewmodel_timing_sequence_v1.py',
        'build_viewmodel_draw_timing_v1.py','network_anim_timing_v1.py','source_fire_clip_selection_v1.py',
        'source_reload_clip_selection_v1.py','control_ready_gun_seed_v1.py','installed_weapon_action_data_v1.py')
    report=dict(schema='source-return-reload-clock-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n))for n in names],resource_bank=bank.receipt(),results=results,
        phase_bins=dict(bins),total_exact_ticks=sum(r['ticks']for r in results),
        conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(ticks=report['total_exact_ticks'],phase_bins=report['phase_bins'],recordings=len(results))))


if __name__=='__main__':main()
