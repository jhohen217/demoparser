"""Read-only current recorded attachment baseline/delta resident evidence."""
import hashlib, json, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / '.scratch/current-inactive-attachment-resident-14188-cpu-v2'
def pin(p): return {'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    ancestry = ROOT / '.scratch/current-inactive-attachment-fields-14188-cpu-v1/report.json'
    evidence = json.loads(ancestry.read_text()); demo = Path(evidence['inputs'][3]['path'])
    tool = ROOT / 'target/release/audit-entity-fields.exe'
    assert pin(ancestry)['sha256'] == 'F7458553C775719851BFDFAAC73C37EE583278D8A16EF75386413B5F0799C0F0'
    assert pin(tool)['sha256'] == 'ABEE96D30B8B5E4555ACD2F20F5F7E3FCB28E63DB20B66190BBF2B1C0DF300BB'
    assert pin(demo)['sha256'] == 'DECC5B02ADA2EC369045560DB0616C5989D4CE5870914F782C120C864810C0E9'
    queries = []
    for entity, entry in evidence['entities'].items():
        creates = [e for e in entry['lifetime_events'] if e['kind'] == 'create']
        for tick in [7270, 7321]:
            row = max((e for e in creates if e['tick'] <= tick), key=lambda e: e['tick'])
            assert not any(e['kind']=='delete' and row['tick'] < e['tick'] <= tick for e in entry['lifetime_events'])
            queries.append({'tick': tick, 'entity_id': int(entity), 'class_id': row['class_id'], 'serial': row['serial'], 'field_paths': []})
    OUT.mkdir(exist_ok=False); q = OUT / 'queries.json'; q.write_text(json.dumps({'queries': queries}, indent=2)+'\n')
    argv = [str(tool), str(demo), str(q)]
    result = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    raw = OUT / 'resident-raw.json'; err = OUT / 'resident.stderr.txt'; raw.write_text(result.stdout); err.write_text(result.stderr)
    assert result.returncode == 0
    rows = json.loads(result.stdout)
    keys = {(r['tick'], r['entity_id'], r['class_id'], r['serial']) for r in rows}
    expected = {(q['tick'], q['entity_id'], q['class_id'], q['serial']) for q in queries}
    assert keys == expected
    selected = [r for r in rows if any(s in r['field_name'] for s in ['m_hOwnerEntity', 'm_hParent', 'm_hierarchyAttachName', 'm_nParentAttachment', 'm_iState', 'm_hActiveWeapon', 'm_nAnimationAlgorithm', 'm_nSecondarySkeletonMasterCount', 'm_iWeaponGameplayAnimState'])]
    report = {'schema':'current-inactive-attachment-resident-audit.14188.v2','inputs':[pin(Path(__file__)),pin(ancestry),pin(tool),pin(demo),pin(q),pin(raw),pin(err)],'argv':argv,'returncode':result.returncode,'rows':selected,'native_actions':False,'acceptance':False,'limits':['Recorded resident fields establish baseline/delta values, not runtime-effective attachment or render visibility.','ABEE resident exporter is pinned for scalar field inspection; active-slot topology is not used.']}
    p=OUT/'report.json';p.write_text(json.dumps(report,indent=2)+'\n');print(p,pin(p)['sha256'])
if __name__=='__main__':main()
