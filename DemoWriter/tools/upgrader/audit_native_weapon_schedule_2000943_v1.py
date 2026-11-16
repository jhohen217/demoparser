"""Audit source-selected weapon identities/resources, preserving presentation gaps."""
import argparse
import collections
import hashlib
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .installed_item_models_v1 import item_models
from .current_capture_2000939.weapon_probe_schedule_2000943_v1 import require_probe_actor


def audit(report):
    io.require(report['state']=='observations_collected' and not report['failures'] and report['owned_process_closed'] and
               report['process_exit_code']==0 and report['alias_removed'] and report['source_unchanged'] and
               report['runtime_unchanged'],'Closed successful scheduled native run required')
    plan=report['scheduled_weapon_probes'];modes=report['requested_observer_modes']
    io.require(sorted(modes)==[2,3] and report['exact_seek'] and report['paired_owner_inventory'] and report['hud_pose_links'],
               'Both camera modes and exact paired scheduled probes required')
    expected={(p['pawn'],p['tick'],p['handle'],m) for p in plan for m in modes};seen=set();rows=[]
    definitions=item_models(sorted({s['actors'][0]['native_weapon_identity']['values']['m_iItemDefinitionIndex'] for s in report['samples']}))
    catalog={r['item_def_index']:r for r in definitions['items']}
    for s in report['samples']:
        p=s['source_weapon_probe'];mode=s['requested_observer_mode'];key=(p['pawn'],p['tick'],p['handle'],mode)
        io.require(p in plan and key in expected and key not in seen,'Unexpected or duplicate scheduled observation');seen.add(key)
        io.require(s['requested_tick']==s['actual_paused_console_label']==p['tick'] and s['console_label_stable'] and
                   s['owner_inventory_two_pass_equal'] and s['observer_target_bracketed'] and
                   len(s['actors'])==1 and not s['errors'],'Exact held source and paired model witnesses required')
        a=s['actors'][0];require_probe_actor(p,a)
        for witness in (s['observer_target'],s['observer_target_after']):
            io.require(witness['mode']==mode and witness['target_full_handle']==a['pawn_full_handle'],
                       'Followed native camera target differs')
        v=s['hud_pose_links'];poses=v['poses'];identity=a['native_weapon_identity']['values'];definition=catalog[identity['m_iItemDefinitionIndex']]
        io.require(v['two_pass_equal'] and all(v['before_clock'][k]==v['after_clock'][k] for k in
                   ('pointer','frame_candidate','tick_candidate')),'HUD proxy paired frame differs')
        io.require(a['weapon']['model_name']==poses['hud_weapon']['model_name']==definition['model'],
                   'Native item definition and installed weapon resources differ')
        io.require(identity['item_initialized'] and identity['attributes_initialized'],'Native item is not initialized')
        rows.append(dict(player=p['player'],pawn=p['pawn'],label=p['tick'],mode=mode,weapon_class=p['weapon_class'],
            subclass=p['subclass'],weapon_wire_handle=p['handle'],item=definition,
            body_model=poses['pawn']['model_name'],arm_model=poses['hud_arms']['model_name'],
            weapon_parent_role=v['hud_weapon_parent_role'],selection=v['selection'],
            hud_handle_fields=v['hud_handle_links']['raw_handles'],hud_handle_errors=v['hud_handle_links']['errors'],
            all_proxy_models=v['hud_weapon_candidates'],health=a['health'],
            proxy_bone_count=poses['hud_weapon']['bone_count'],body_bone_count=poses['pawn']['bone_count']))
    io.require(seen==expected,'Scheduled native coverage is incomplete')
    gaps=[r for r in rows if r['mode']==2 and r['weapon_parent_role']!='hud_arms']
    return dict(schema='native-scheduled-weapon-item-resources.2000943.v1',producer=io.pin(__file__),
        installed_items=definitions,groups=len(plan),samples=len(rows),rows=rows,
        item_subclass_and_model_mismatches=0,in_eye_proxy_outside_arm_tree=gaps,
        parent_counts={str(m):dict(collections.Counter(r['weapon_parent_role'] for r in rows if r['mode']==m)) for m in modes},
        limitations=['Exact native item/subclass and resource bindings at one held window per source group; not all actions or independent matches.',
                     'C_CS2HudModelWeapon class alone is not proof of an active first-person model; parent layouts and unset handle fields are retained.',
                     'The in-eye proxy gaps need native controls/reproduction before attribution. No renderer submission, lighting or full conversion pass.'],
        frames_saved=0,conversion_qualified=False,promoted=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--observations',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.ordinary_path(a.out.parent,(io.SCRATCH,));io.require(not a.out.exists(),'Fresh native audit required')
    # A multi-player run contains many bounded pose arrays and exceeds the
    # ordinary 2 MiB small-document helper. Keep a separate explicit 32 MiB
    # limit and verify the bytes against the ordinary-file identity.
    ref,_=io.opened(a.observations,32*1024**2,keep=False)
    with Path(ref['path']).open('rb') as stream:raw=stream.read(32*1024**2+1)
    io.require(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest().upper()==ref['sha256'] and
               io.pin(a.observations)==ref,'Native observation file changed during bounded read')
    result=audit(json.loads(raw));result['observations']=ref
    a.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(groups=result['groups'],samples=result['samples'],model_mismatches=0,
                         in_eye_proxy_gaps=len(result['in_eye_proxy_outside_arm_tree']))))


if __name__=='__main__':main()
