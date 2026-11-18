"""Reproducible static-family adaptation, with independent metadata witnesses."""
import ast
import hashlib
import json
from pathlib import Path
import struct
import subprocess
from tools.upgrader.current_capture_2000938 import destination_dockcase_v1 as io
from tools.upgrader.port import port_client_static as static

ROOT=io.ROOT/'DemoWriter/tools/upgrader/current_capture_2000939'
BASE='3dbc9c91'

def create(path,text):
    if path.exists():
        io.require(path.read_bytes()==text.encode('utf8'),'Existing generated source differs: '+str(path))
        return
    with path.open('x',encoding='utf8',newline='')as f:f.write(text)

def main():
    pr,p=io.document(io.SCRATCH/'readonly-pose-candidates-2000946-v1.json')
    rr,r=io.document(io.SCRATCH/'readonly-runtime-candidates-2000946-v1.json')
    _,old=io.document(io.SCRATCH/'readonly-pose-candidates-2000943-v1.json')
    _,old_runtime=io.document(io.SCRATCH/'readonly-runtime-candidates-2000943-v1.json')
    io.require(all(io.pin(f['path'])==f for f in p['inputs'][:3]),'Actual current files required')
    # All schema field accesses in the existing reader retain their offsets.
    field_proofs=[]
    for older,newer in ((old['schemas'],p['schemas']),(old_runtime['schemas'],r['schemas'])):
        for cls,before in older.items():
            fields={f['name']:f for f in newer[cls]['fields']}
            for f in before['fields']:
                io.require(f['name'] in fields and fields[f['name']]['offset']==f['offset'],
                           'Changed field needs implementation: '+cls+'.'+f['name'])
                field_proofs.append(dict(cls=cls,name=f['name'],offset=f['offset'],
                                         record_rva=fields[f['name']]['field_record_rva']))
    io.require(len(p['entity_global_candidates'])==1 and len(p['clock_votes'])==1,
               'Unique independently scanned globals required')
    entity=p['entity_global_candidates'][0]
    system,chunks=[int(x['rip_targets'][0],16) for x in entity['operands']]
    clock,votes=next(iter(p['clock_votes'].items()))
    io.require(votes==16,'All sixteen unique clock witnesses required')
    original=subprocess.check_output(['git','-c','safe.directory='+str(io.ROOT),'show',
        BASE+':DemoWriter/tools/upgrader/current_capture_2000939/readonly_pose_2000943_v1.py'],cwd=io.ROOT)
    text=original.decode('utf8')
    replacements={
        "CLIENT_SHA = '99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8'":
            'CLIENT_SHA = '+repr(p['inputs'][0]['sha256']),
        "ENGINE_SHA = 'DCB5FE13F60F0DB9FAA365C7B48C3CA107CE56783748BF9ED9CA41FD892AF63C'":
            'ENGINE_SHA = '+repr(p['inputs'][1]['sha256']),
        "REPORT_SHA = 'CA533E75CC544E9E8BD8DBBB6514E21FAA12132115314BD5E6369C5A1BAD06A9'":
            'REPORT_SHA = '+repr(pr['sha256']),
        "RUNTIME_REPORT_SHA = '9F9AE2791795BE3D95AB8563541F54E026BC4BD08D1E3E41BEE4EE2D93ACD592'":
            'RUNTIME_REPORT_SHA = '+repr(rr['sha256']),
        'SYSTEM = 0x23a99b0':'SYSTEM = '+hex(system),
        'CHUNKS = 0x235db70':'CHUNKS = '+hex(chunks),
        'CLOCK = 0x2221ab8':'CLOCK = '+clock,
        'rva = 0x15b1d5f':'rva = '+entity['start'],
        "{'0x2221ab8': 16}":repr({clock:votes}),
        'readonly-pose-candidates-2000943-v1.json':'readonly-pose-candidates-2000946-v1.json',
        'readonly-runtime-candidates-2000943-v1.json':'readonly-runtime-candidates-2000946-v1.json',
        'while actual console labels change on2000943':'was invalid on2000943; current semantics require calibration',
        'from .readonly_scene_owner_2000943_v1':'from .readonly_scene_owner_2000946_v1',
    }
    for before,after in replacements.items():
        io.require(text.count(before)==(2 if before.startswith('from .readonly_scene_owner_') else 1),'Exact original reader seam: '+before)
        text=text.replace(before,after)
    ast.parse(text)
    create(ROOT/'readonly_pose_2000946_v1.py',text)
    owner=(ROOT/'readonly_scene_owner_2000943_v1.py').read_text(encoding='utf8')
    owner=owner.replace('99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8',p['inputs'][0]['sha256'])
    owner=owner.replace('CHUNKS=0x235db70','CHUNKS='+hex(chunks))
    create(ROOT/'readonly_scene_owner_2000946_v1.py',owner)
    client=p['inputs'][0];image=static.Image(client['path'],client['sha256']);porter=static.Porter(image,image)
    entries=[]
    for name,value in [('OBS_MODE_NONE',0),('OBS_MODE_FIXED',1),('OBS_MODE_IN_EYE',2),
                       ('OBS_MODE_CHASE',3),('OBS_MODE_ROAMING',4),('NUM_OBSERVER_MODES',5)]:
        needle=name.encode()+b'\0';positions=[];offset=0
        while (offset:=image.blob.find(needle,offset))!=-1:
            positions.append(image.rva_of_off(offset));offset+=len(needle)
        matches=[]
        for name_rva in positions:
            if name_rva is None:continue
            for record in porter.old_abs_refs(name_rva):
                if image.section_name(record) in ('.data','.rdata') and struct.unpack('<q',image.read(record+8,8))[0]==value:
                    matches.append(dict(name=name,value=value,name_rva=hex(name_rva),record_rva=hex(record)))
        io.require(len(matches)==1,'Unique independently located enum: '+name)
        entries.extend(matches)
    profile=dict(schema='native-observer-modes.2000946.v1',client=client,entries=entries,
        observer_fields=[f for f in r['schemas']['CPlayer_ObserverServices']['fields']
                         if f['name'] in ('m_iObserverMode','m_hObserverTarget')])
    create(ROOT.parent/'profiles/observer_modes_2000946.json',json.dumps(profile,indent=2)+'\n')
    helper=(ROOT/'readonly_observer_modes_2000943_v1.py').read_text(encoding='utf8')
    create(ROOT/'readonly_observer_modes_2000946_v1.py',helper.replace('2000943','2000946'))
    proof=dict(schema='readonly-family-static-adaptation.2000946.v1',producer=io.pin(__file__),
        committed_parent=BASE,parent_reader_sha256=hashlib.sha256(original).hexdigest().upper(),
        static_pose=pr,static_runtime=rr,entity_globals=dict(system=hex(system),chunks=hex(chunks),clock=clock),
        schema_field_offset_proofs=field_proofs,
        outputs=[io.pin(ROOT/'readonly_pose_2000946_v1.py'),io.pin(ROOT/'readonly_observer_modes_2000946_v1.py'),
                 io.pin(ROOT.parent/'profiles/observer_modes_2000946.json'),io.pin(ROOT/'readonly_scene_owner_2000946_v1.py')],
        native_execution=False,native_pose_qualified=False,
        limitations='Static addresses, schema offsets, RTTI and enum values are independently relocated. Hidden bone cache and live lifetime semantics require the owned native gate. Optional old ABI readers remain refused by the current capture entry point.')
    create(io.SCRATCH/'readonly-family-static-adaptation-2000946-v1.json',json.dumps(proof,indent=2)+'\n')
    print(json.dumps(dict(fields_checked=len(field_proofs),outputs=proof['outputs'])))

if __name__=='__main__':main()
