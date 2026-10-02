"""File-only genuine current capture comparison. No runtime or replacement writes."""
import hashlib, importlib.util, json, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / '.scratch/current-inactive-attachment-fields-14188-cpu-v1'

def pin(p):
    return {'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest().upper()}

def main():
    writer = ROOT / '.scratch/current-slotpool-target/release/demo-writer.exe'
    parser = ROOT / 'tools/weapon_zoo/qualify_current14188_deagle_control_v3.py'
    demo = ROOT / '.scratch/ag2-v29-14188-wf2-lifecycle-run-root-named-v10b/run-628093588b/ag2replay_628093588b.dem'
    events = ROOT / 'target/release/inspect-entity-events.exe'
    assert pin(writer)['sha256'] == '9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA'
    assert pin(demo)['sha256'] == 'DECC5B02ADA2EC369045560DB0616C5989D4CE5870914F782C120C864810C0E9'
    assert pin(parser)['sha256'] == '653BA814C15ED6B61459D5392135C2B49A436CF7AC5011D26E0AA25A9A6B426F'
    spec = importlib.util.spec_from_file_location('field_parser', parser)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    OUT.mkdir(exist_ok=False); commands = []
    def run(label, argv):
        result = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
        stdout = OUT / (label + '.txt'); stderr = OUT / (label + '.stderr.txt')
        stdout.write_text(result.stdout); stderr.write_text(result.stderr)
        commands.append({'argv': argv, 'returncode': result.returncode, 'stdout': pin(stdout), 'stderr': pin(stderr)})
        assert result.returncode == 0 and len(result.stdout) < 32*1024*1024
        return result.stdout
    lifetime_rows = json.loads(run('events', [str(events), str(demo)]))
    result = {}
    for entity in [439, 483, 484, 498]:
        raw = run(str(entity), [str(writer), 'fields', str(demo), '--entity', str(entity), '--from', '0', '--to', '7321', '--raw'])
        writes = module.parse_field_writes(raw)
        relevant = {name: rows for name, rows in writes.items() if any(s in name for s in ['m_hOwnerEntity', 'm_hParent', 'm_hierarchyAttachName', 'm_iState', 'm_iWeaponGameplayAnimState', 'm_nAnimationAlgorithm', 'm_nSecondarySkeletonMasterCount', 'm_hActiveWeapon', 'm_hOuter', 'm_nSubclassID'])}
        states = {}
        for tick in [7270, 7321]:
            state = {}
            for name, rows in relevant.items():
                prior = [(t, v) for t, v in rows if t <= tick]
                if not prior: continue
                last = max(t for t, v in prior)
                values = sorted({v for t, v in prior if t == last})
                state[name] = {'last_write_tick': last, 'values': values, 'ambiguous': len(values) != 1}
            states[str(tick)] = state
        result[str(entity)] = {'written_fields': relevant, 'latest_serialized_writes': states, 'lifetime_events': [e for e in lifetime_rows if e.get('entity') == entity and e.get('tick', -1) <= 7321]}
    report = {'schema': 'current-inactive-attachment-field-audit.14188.v1', 'inputs': [pin(Path(__file__)), pin(writer), pin(parser), pin(demo), pin(events)], 'commands': commands, 'entities': result, 'native_actions': False, 'images': 0, 'acceptance': False, 'limits': ['Sparse packet writes do not establish omitted baseline values or native effective attachment.', 'These exact current C4/AK/knife actors cannot by themselves qualify the correct Molotov attachment field.', 'Recorded wire handles retain their own namespace; no native handle is substituted.']}
    path = OUT / 'report.json'; path.write_text(json.dumps(report, indent=2) + '\n')
    print(path, pin(path)['sha256'])

if __name__ == '__main__': main()
