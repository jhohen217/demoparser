"""Generate additive backwards-seek diagnostic from frozen reviewed Noimage14."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_corrected_combined_noimage_14188_v14.py'
PARENT_SHA='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841'
OUTPUT=HERE/'run_backward_world_hud_diagnostic_14188_v1.py'
def render():
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest().upper()==PARENT_SHA
    s=PARENT.read_text().replace('def prepare(out, candidate, candidate_sha):','def _parent_prepare(out, candidate, candidate_sha):',1)
    extra='''
def prepare(out,candidate,candidate_sha):
    require(sha(HERE/'run_corrected_combined_noimage_14188_v14.py')=='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841','Frozen Noimage14 parent changed')
    p=_parent_prepare(out,candidate,candidate_sha)
    p['schema']='owned-backward-world-hud-diagnostic-plan.14188.v1'
    p['pins'][str(HERE/'run_corrected_combined_noimage_14188_v14.py')]='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841'
    p['diagnostic_schedule']=[{'anchor':7750,'tick':tick,'target':target} for tick in [1549,1557,145,146] for target in [298,381]]
    p['source_expected']={str(t):{str(i):r for i,r in expected_at(t).items()} for t in [1549,1557,145,146]}
    p.update(stage_order=['startup_bounded_pause','eight_independent_backward_seek_world_HUD_snapshots'],groups=[],checkpoint_seeks=[],routine_timeout_seconds=1800,
        full_playback_required=False,ordinary_seam_measured=False,EOF_measured=False,acceptance=False,owned_collection_cap=16,global_HUD_collection_cap=64)
    return p

def collect_backward_schedule(nc,helper,sess,plan,receipt,select,observe,snapshot):
    for number,row in enumerate(plan['diagnostic_schedule']):
        anchor,tick,target=row['anchor'],row['tick'],row['target']
        require(anchor==7750 and tick in [1549,1557,145,146] and target in [298,381] and anchor>tick,'Backward diagnostic schedule differs')
        sess.assert_owned();a=helper.seek_paused_tick(nc,anchor)
        receipt.setdefault('backward_seek_receipts',[]).append({'stage':'anchor','number':number,'requested_tick':anchor,'raw_receipt':a})
        require(a['readbacks']==[anchor,anchor],'Fresh high anchor arrival differs')
        exact_tick(nc,anchor);sess.assert_owned()
        b=helper.seek_paused_tick(nc,tick)
        receipt['backward_seek_receipts'].append({'stage':'measurement','number':number,'requested_tick':tick,'raw_receipt':b})
        require(b['readbacks']==[tick,tick],'Fresh backward measurement arrival differs')
        exact_tick(nc,tick);sess.assert_owned()
        receipt.setdefault('selectors',[]).append(select(nc,tick,target,sess.assert_owned,lambda label:observe(number,target,label)))
        snapshot(tick,target,'backward-'+str(tick)+'-target-'+str(target))

def owned_collections(readback,cap,global_cap):
    summary=readback['target'];pawn=summary['pawn_full_handle'];active=summary['active']['identity']['handle']
    weapons=[r for r in readback['after']['world_weapons'] if (r['presentation']['owner'] or {}).get('handle')==pawn]
    handles={r['identity']['handle'] for r in weapons}
    global_proxies=readback['after']['hud_models']
    require(len(global_proxies)<=global_cap,'Global HUD diagnostic cap exceeded')
    proxies=[r for r in readback['after']['hud_models'] if (r['presentation']['owner'] or {}).get('handle') in handles|{pawn}]
    live_pawn_handles={r['pawn']['handle'] for r in readback['after']['player_pawns']}
    live_weapon_handles={r['identity']['handle'] for r in readback['after']['world_weapons']}
    unmatched=[r for r in global_proxies if not (r['presentation']['owner'] or {}).get('valid') or (r['presentation']['owner'] or {}).get('handle') not in live_pawn_handles|live_weapon_handles]
    require(len(weapons)<=cap and len(proxies)<=cap,'Selected-owner world/HUD cap exceeded')
    require(len(handles)==len(weapons) and active in handles,'Owned weapon identity list incomplete/duplicate')
    return {'pawn_full_handle':pawn,'active_full_handle':active,'all_owned_world_weapons':weapons,'all_owned_HUD_proxies':proxies,
        'global_CS2HUD_proxies_including_null_stale_owners':global_proxies,'unmatched_CS2HUD_owner_rows':unmatched,'global_cap':global_cap,
        'coverage_limit':'Frozen reader enumerates C_CS2HudModelWeapon/Arms globally, including invalid owners; legacy C_CSGOViewModel classes are not explicitly sampled.',
        'cap_per_collection':cap,'HUD_proxy_existence_is_not_visibility':True,'physical_attachment_classification':'unmeasured','GPU_visibility':'unproven'}
'''
    s=s.replace('def exact_tick(nc,tick):',extra+'\ndef exact_tick(nc,tick):',1)
    # Retain the original bounded startup hold and exact filename/cursor checks,
    # returning before any resume. No corrective seek or restart is introduced.
    a=s.index('def resume_first_load(');b=s.index('\ndef restart_paused(',a)
    pause=s[a:b];cut=pause.index("    token=data.get('owner_token');require(isinstance(token,str) and token,'Fresh owner token absent')",pause.index('    confirmed=exact_tick'))
    pause=pause[:cut]+"    row={'startup_bounded_step':hold,'actual_initial_tick':settled,'stable_initial_cursor':initial,'stable_cursor_after_fresh_ack':confirmed,'fresh_tick_ack':text,'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'resume_dispatches':0,'playdemo_dispatches':0}\n    write(out/'startup-pause-acknowledgement.json',row)\n    return row\n"
    s=s[:a]+pause.replace('def resume_first_load(','def pause_first_load(',1)+s[b:]
    s=s.replace("'schema':'corrected-combined-noimage-run.14188.v14'","'schema':'owned-backward-world-hud-diagnostic-run.14188.v1'",1)
    s=s.replace("        checks=numeric_checks(r,plan['source_expected'][str(tick)])", "        checks=numeric_checks(r,plan['source_expected'][str(tick)]) if r['comparison']['verified'] is True else {'pass':False,'raw_unqualified_comparison':r['comparison'],'scope':'Retained diagnostic observation; no stable-census or presentation qualification'}",1)
    s=s.replace("        require(r['target']['HUD_match_measured'],'Selected target has no HUD proxy for exact active weapon')\n",'',1)
    a=s.index("        if label=='selected-knife-381-1549':");b=s.index('        return r',a)
    s=s[:a]+"        row['owned_collections']=owned_collections(r,plan['owned_collection_cap'],plan['global_HUD_collection_cap'])\n        row['diagnostic_only']=True\n        receipt['snapshots'].append(row)\n"+s[b:]
    a=s.index('            # Continuous playback first;');b=s.index('        finally:nc.close()',a)
    body='''            receipt['startup_pause']=pause_first_load(nc,helper,demo,sess,out)
            def observe(number,target,label):
                path=out/('selector-'+str(number)+'-'+label+'.json')
                call([sys.executable,str(READER),'--pid',str(sess.data['cs2_pid']),
                    '--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                    '--owner-token',sess.data['owner_token'],'--target-index',str(target),
                    '--observer-only','--output',str(path)],path.stem+'-read')
                return json.loads(path.read_text())
            collect_backward_schedule(nc,helper,sess,plan,receipt,select_chase,observe,snapshot)
            require([(r['tick'],r['target']) for r in receipt['snapshots']]==[(r['tick'],r['target']) for r in plan['diagnostic_schedule']],'Eight diagnostic snapshots incomplete')
            receipt['diagnostic_collection_complete']=True
            receipt['all_source_identity_checks_pass']=all(r['checks']['pass'] for r in receipt['snapshots'])
            receipt['ordinary_seam_measured']=False;receipt['full_playback_measured']=False;receipt['GPU_visibility']='unproven'
'''
    s=s[:a]+body+s[b:]
    return s
if __name__=='__main__':
    with OUTPUT.open('x',encoding='utf-8',newline='\n') as f:f.write(render())
    print(OUTPUT,hashlib.sha256(OUTPUT.read_bytes()).hexdigest().upper())
