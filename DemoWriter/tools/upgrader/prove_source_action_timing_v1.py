"""Build a source-selected ordinary gun action window and score full vectors.

Native bytes are comparison targets only; the timing builder receives events,
source state, clocks and installed resource metadata. Nothing is grafted or
promoted by this reference harness.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .source_action_timing_v1 import build_fire_reload_window
from .viewmodel_sync_catalog_v1 import weapon_branches


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--root-graph',type=Path,required=True)
    parser.add_argument('--resources',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--through-tick',type=int,
                        help='Explicitly bound a source window before another unimplemented action')
    args=parser.parse_args(argv);fresh_directory(args.out)
    reference_ref,reference=io.document(args.reference)
    io.require(reference['schema']=='native-viewmodel-action-reference.v1'
               and pin_demo(reference['source']['path'])==reference['source'],
               'Unchanged owned action reference required')
    samples=[s for s in reference['samples'] if args.through_tick is None or s['tick']<=args.through_tick]
    events=[e for e in reference['source_events'] if samples and samples[0]['tick']<=e['tick']<=samples[-1]['tick']]
    io.require(samples and all(sample['source']['m_iClip1']>0
               and not sample['source']['m_bIsInStealthReload']
               and sample['source']['m_iWeaponGameplayAnimState'] in (50,100,800,801)
               for sample in samples),
               'Empty-ammo overlays, stealth reload and other actions remain unqualified')
    rates={s['source']['m_flWeaponActionPlaybackRate'] for s in samples}
    io.require(len(rates)==1,'Changing action playback rate requires per-tick source integration')
    fire=[e for e in events if e['name']=='weapon_fire'];reloads=[e for e in events if e['name']=='weapon_reload']
    weapons={e['keys']['weapon'] for e in fire}
    io.require(len(weapons)==1 and len(reloads)==1,'One actual source weapon and reload required')
    weapon=next(iter(weapons))
    io.require(all(e['keys']['userid_pawn']&16383==reference['pawn_identity']['index'] for e in events),
               'Reference action event belongs to a different source pawn')
    root_ref,root=io.document(args.root_graph)
    branch=weapon_branches(root)['weapons'].get(weapon)
    io.require(branch is not None,'Actual source event weapon lacks a direct installed graph branch')
    graph_ref,graph=io.document(args.resources/(branch['graph_resource'].rsplit('/',1)[-1]+'_c.json'))
    resource_pins=[root_ref,graph_ref]
    class Clips(dict):
        def __missing__(self,resource):
            io.require(resource in graph['m_resources'] and resource.endswith('.vnmclip'),
                       'Actual compiled graph clip resource required')
            ref,value=io.document(args.resources/(resource.rsplit('/',1)[-1]+'_c.json'))
            resource_pins.append(ref);self[resource]=value;return value
    source_events=[e['tick'] for e in fire]
    # Only source state and installed metadata are passed to generation.
    built,proof=build_fire_reload_window(root,graph,Clips(),weapon,
        first_tick=samples[0]['tick'],last_tick=samples[-1]['tick'],fire_ticks=source_events,
        reload_tick=reloads[0]['tick'],interval=reference['interval'],action_scale=next(iter(rates)),
        initial_source_state=samples[0]['source']['m_iWeaponGameplayAnimState'],empty_overlay_tracks=True)
    io.require(len(built)==len(samples),'Reference must cover every generated source tick')
    checks=[]
    for prediction,native in zip(built,samples):
        io.require(prediction['tick']==native['tick'],'Consecutive reference tick order changed')
        checks.append(dict(tick=prediction['tick'],phase=prediction['phase'],
            exact=prediction['payload'].hex()==native['native_hex'],
            predicted_hex=prediction['payload'].hex(),native_hex=native['native_hex']))
    args.out.mkdir()
    result=dict(schema='source-gun-action-timing-proof.v1',producer=io.pin(__file__),
        builder=io.pin(Path(__file__).with_name('source_action_timing_v1.py')),
        reference=reference_ref,source=reference['source'],resources=resource_pins,weapon=weapon,
        proof=proof,source_rate=next(iter(rates)),sample_count=len(checks),
        selected_window=[samples[0]['tick'],samples[-1]['tick']],
        full_vector_exact=sum(c['exact'] for c in checks),checks=checks,
        native_vectors_passed_to_builder=False,predictions_complete_before_native_comparison=True,
        source_unchanged=pin_demo(reference['source']['path'])==reference['source'],
        frames_saved=0,conversion_qualified=False,promoted=False)
    (args.out/'proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('weapon','sample_count','full_vector_exact','source_unchanged')}))


if __name__=='__main__':main()
