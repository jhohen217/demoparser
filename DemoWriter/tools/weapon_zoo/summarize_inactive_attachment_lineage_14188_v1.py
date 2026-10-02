"""Create a small qualified summary from pinned offline exports; never edits demos."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/build-transition-14188-20261001/inactive-attachment-lineage-current-v1'
def pin(p): return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    paths=[ROOT/'.scratch/final-inactive-weapon-fields-14188-cpu-v1/report.json',ROOT/'.scratch/current-inactive-attachment-resident-14188-cpu-v2/report.json',ROOT/'.scratch/final-inactive-attachment-resident-14188-cpu-v1/report.json']
    hashes=['071293D0FB3FD25869402DFBFD1165B67145BB97BF8794FEBE0F5AF1FC5D8EFC','E4F89EFD9CA9B24041808C2F6CCDF87A58BCECC3A93681EEEE7CA6BBCBEA7B4A','71035860AC4C0BA9F50E34A0EB0635A29D8EE0E8968188B36D1A197F8B224E77']
    assert [pin(p)['sha256'] for p in paths]==hashes
    lineage,golden,final=[json.loads(p.read_text()) for p in paths]
    def values(report,tick,entity):
        return {r['field_name'].split('.')[-1]:r['value'] for r in report['rows'] if r['tick']==tick and r['entity_id']==entity}
    final_rows={str(t):values(final,t,816) for t in [146,300]}
    golden_rows={f'{t}/{e}':values(golden,t,e) for t,e in [(7270,483),(7270,484),(7321,498)]}
    conjunction={'m_hierarchyAttachName':'U32(973653956)','m_nAnimationAlgorithm':'U32(2)','m_nSecondarySkeletonMasterCount':'I32(0)','m_iWeaponGameplayAnimState':'U32(10)'}
    assert all(all(row.get(k)==v for k,v in conjunction.items()) for row in [*final_rows.values(),*golden_rows.values()])
    for e in ['816','821']:
        assert lineage['stages']['final'][e]['lifetime_events']==lineage['stages']['v28'][e]['lifetime_events']
        assert any(r['kind']=='delete' and r['tick']==1267 for r in lineage['stages']['final'][e]['lifetime_events'])
    OUT.mkdir(exist_ok=False)
    report={'schema':'inactive-attachment-lineage-current-review.14188.v1','inputs':[pin(Path(__file__)),*[pin(p) for p in paths],pin(ROOT/'tools/compile_weapon_presentation_writes.py')],
      'final_candidate_sha256':'8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893',
      'final_molotov_rows':final_rows,'current_inactive_golden_rows':golden_rows,'matching_conjunction':conjunction,
      'findings':['The conversion adds HAND/weapon_center to Molotov816 at tick2 and this survives final candidate, but current genuine inactive C4, knife, and AK explicitly carry the same token. This is not evidence for removing it.',
        'Final owner298 activeDeagle821 at146/300, while Molotov816 has the exact generic inactive algorithm/count/gameplay-state conjunction.',
        'The source/V28/final Molotov816 and Deagle821 generations detach at1028 and delete1267. Stale latest-write values at1549 cannot be interpreted as extant weapons.',
        'The compiler parent and initial-parent attachment rules do not test active full identity, but golden current data supports HAND persisting during holster. The separate state/algorithm/count branch matters.',
        'No definite wrong parent/attachment/visibility scalar field surviving final candidate is established by this bounded comparison.'],
      'unknowns':['Exact current Molotov same-body holster pose and cached parent-attachment value.', 'Native retirement/visibility/master-skeleton of current client-created HUD proxies after C4 to AK switch.', 'Legacy m_iState native meaning; this field is absent from the current golden network serializer.', 'Final GPU drawing and user screenshot tick/loaded-file identity.'],
      'next_measurement':['For current-genuine and candidate exact Phoenix owner298: read ALL owned world weapons and ALL HUD proxies, including full owners/backlinks, parent, hierarchy token, native attachment/bone, algorithm/count, render readiness and model. Preserve child/master links available in qualified current schema.',
        'Join exact active identity to post-original body wpn and every owned weapon posedroot at146/300 and selected1549; use genuine repeated-bracket calibration, not HAND-token presence or distance to scene origin.',
        'Require live entity generation at the measurement tick; do not reintroduce deleted816/821 into1549 tests.'],
      'native_actions':False,'images':0,'proposed_demo_patch':None,'acceptance_passed':False}
    p=OUT/'review.json';p.write_text(json.dumps(report,indent=2)+'\n');print(p,pin(p)['sha256'])
if __name__=='__main__':main()
