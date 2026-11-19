"""Locate static read-only pose metadata candidates; no process access or admission."""
import collections
import json
from pathlib import Path
import capstone
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
from .locate_pose_entity_globals_2000942_v1 import combine, scan


def main():
    out = io.SCRATCH/'readonly-pose-candidates-2000947-v1.json'
    io.require(not out.exists(), 'Fresh current-build report required')
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    engine = io.pin(io.GAME/'bin/win64/engine2.dll')
    version = io.pin(io.GAME/'csgo/steam.inf')
    text_version = Path(version['path']).read_text()
    io.require('ClientVersion=2000947' in text_version and 'PatchVersion=1.41.9.9' in text_version,
               'Expected installed build required')
    pr, previous = io.document(io.SCRATCH/'r22-pose-static-candidate-2000942-v1/profile.json')
    er, entity = io.document(io.SCRATCH/'r22-pose-entity-global-candidates-2000942-v1.json')
    wr, witnesses = io.document(io.ROOT/'DemoWriter/reports/build-transition-2000938-20261029/DICER-2000939-clock-globals-candidates-v1.json')
    current = static.Image(client['path'], client['sha256'])
    reference = entity['matches'][0]
    start = int(reference['start'], 16)
    spans = [s for s in previous['spans'] if start <= s['current_rva'] < start+entity['pattern_bytes']]
    io.require(len(entity['matches']) == 1 and len(spans) == 5, 'Exact five-fragment prior entity witness required')
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); decoder.detail = True
    origin, pattern, mask = combine(spans, decoder)
    text = current.blob[current.text['raw']:current.text['raw']+current.text['rsize']]
    matches = scan(text, pattern, mask); globals_ = []
    for hit in matches:
        base = current.text['va']+hit
        operands = []
        for operand in reference['operands']:
            site = base+int(operand['site'],16)-origin
            ins = current.decode(site)
            operands.append(dict(site=hex(site), mnemonic=ins.mnemonic if ins else None,
                                 rip_targets=[] if ins is None else [hex(v) for v in static.rip_targets(current,ins)]))
        globals_.append(dict(start=hex(base), operands=operands))
    oldref = witnesses['old_client']
    io.require(io.pin(oldref['path']) == oldref, 'Original clock fragment binary changed')
    old = static.Image(oldref['path'], oldref['sha256'])
    porter = static.Porter(old,current); clocks = []
    accepted = [w for w in witnesses['witnesses'] if w['kind']=='clock' and w.get('normalized_fragment_equal')
                and w.get('same_relative_instruction') and w.get('target_rvas')==['0x2234108']]
    io.require(len(accepted)==18, 'Eighteen original clock witnesses required')
    for w in accepted:
        site = int(w['old_site'],16); fragment = old.fragment(site)
        row = dict(old_site=hex(site), candidates=[])
        if fragment:
            lo,hi = fragment[:2]
            io.require(hi-lo == w['fragment_bytes'], 'Original clock fragment differs')
            raw,masked = porter.signature(lo,hi,None)
            hits = porter.sig_hits(raw,masked,pdata_only=True)
            io.require(len(hits)<=64, 'Bounded clock candidates required')
            for hit in hits:
                address = hit+site-lo; ins=current.decode(address)
                row['candidates'].append(dict(site=hex(address),rip_targets=[] if ins is None else
                                             [hex(v) for v in static.rip_targets(current,ins)]))
        clocks.append(row)
    votes = collections.Counter(v for row in clocks if len(row['candidates'])==1
                                for v in row['candidates'][0]['rip_targets'])
    schemas = {}
    for name in ('C_BaseEntity','C_BasePlayerPawn','C_CSPlayerPawnBase','C_CSPlayerPawn',
                 'CCSPlayerController','CGameSceneNode','CSkeletonInstance','CModelState',
                 'CPlayer_WeaponServices','CBaseAnimGraphController'):
        schemas[name] = static.schema_named(current,name)
    refs=[client,engine,version,pr,er,wr,oldref]
    io.require(all(io.pin(r['path'])==r for r in refs),'Static inputs changed')
    report=dict(schema='readonly-pose-candidates.2000947.v1',producer=io.pin(__file__),inputs=refs,
                entity_global_candidates=globals_,clock_witnesses=clocks,clock_votes=dict(votes),schemas=schemas,
                native_execution=False,process_memory_reads=0,process_memory_writes=0,engine_calls=0,
                native_pose_qualified=False,capture_admitted=False,
                limitations='Unique static fragments and schema records are candidates. Loaded module identity, global semantics, live object lifetimes and bone array layout require independent read-only validation.')
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(report=io.pin(out),entity_candidates=globals_,clock_votes=dict(votes),schema_classes=len(schemas))))


if __name__=='__main__':main()
