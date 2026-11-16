"""Repair surviving old Nuke windows by exact current geometry, not entity IDs."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo,read_demo
from .repair_inherited_weapon_models_v1 import TYPED_SHA
from .nuke_brush_reference_v1 import WINDOW, map_payloads, match_geometry, signature
from tools.source2_resource_id import resource_id
from replace_resource_manifest_paths import repair as repair_manifests, manifest_inventory


def plan(audit,geometry,reference):
    writes={};mapping={};entities={}
    create_keys={(r['tick'],r['entity_id'],r['class_id'],r['serial'],tuple(r['field_path']))
                 for r in audit['matches'] if r['record_kind']=='effective_create_snapshot'}
    for row in audit['matches']:
        io.require(row['record_kind'] in ('effective_create_snapshot','packet_write') and row['class_name']=='CFuncBrush' and
                   row['schema_type']=='CStrongHandle< InfoForResourceTypeCModel >' and
                   row['field_name'].split('.')[-1]=='m_hModel','Only typed brush model creates may be repaired')
        io.require((row['tick'],row['entity_id'],row['class_id'],row['serial'],tuple(row['field_path'])) in create_keys,
                   'Window packet updates outside effective creates require a separate rule')
        io.require(len(row['warning_paths'])==1,'One original window model path required')
        old=row['warning_paths'][0];io.require(WINDOW.fullmatch(old),'Only compiled Nuke additive windows may be repaired')
        old_id=resource_id(old.removesuffix('_c'))
        io.require(row['value']==f'U64({old_id})' and int(row['resource_id'],16)==old_id,'Original model ID/path differs')
        key=(row['tick'],row['entity_id'],row['class_id'],row['serial'])
        io.require(key in geometry,'Complete exact-lifetime geometry audit required')
        current=match_geometry(geometry[key],reference['models'])
        new=current['path'];io.require(WINDOW.fullmatch(new) and new!=old and
                                        current['resource_id']==resource_id(new.removesuffix('_c')),
                                        'Current counterpart identity differs')
        io.require(old not in mapping or mapping[old]==new,'One old path cannot select different current resources')
        mapping[old]=new
        path=row['field_path'];io.require(1<=len(path)<=7 and all(type(v)is int and v>=0 for v in path),'Bounded model path required')
        write=dict(tick=row['tick'],entity_index=row['entity_id'],class_id=row['class_id'],serial=row['serial'],
                   field_path=path,value=dict(type='u64',value=current['resource_id']))
        wkey=(*key,tuple(path));io.require(wkey not in writes or writes[wkey]==write,'Conflicting brush create')
        writes[wkey]=write
        ekey=(row['entity_id'],row['class_id'],row['serial'])
        entity=dict(index=row['entity_id'],class_id=row['class_id'],serial=row['serial'],
                    wire_handle=row['entity_id'] | row['serial']<<14,
                    expected_model_name=new.removesuffix('_c'),geometry=geometry[key])
        io.require(ekey not in entities or entities[ekey]==entity,'Brush geometry changed across creates')
        entities[ekey]=entity
    return dict(writes=list(writes.values())),mapping,list(entities.values())


def repair(source,work,output,reference_path,*,toolset=None):
    source,work,output=Path(source),Path(work),Path(output)
    fresh_directory(work);io.require(output.is_absolute() and output.is_relative_to(io.SCRATCH) and not output.exists(),
                                   'Fresh Dockcase candidate required')
    io.ordinary_path(output.parent,(io.SCRATCH,));source_ref=pin_demo(source);reference_ref,reference=io.document(reference_path)
    io.require(reference['schema']=='nuke-window-geometry-reference.v1','Current window reference required')
    map_ref,payloads=map_payloads([m['path'] for m in reference['models']])
    io.require(map_ref['sha256']==reference['map']['sha256'] and map_ref['bytes']==reference['map']['bytes'],
               'Qualified reference map differs from installed map')
    io.require({p['path']:p for p in payloads}=={m['path']:{k:v for k,v in m.items() if k not in ('geometry','reference_lifetime')}
                                             for m in reference['models']},'Reference map model payloads differ')
    data=read_demo(source);registered={}
    for record in manifest_inventory(data):
        for name in record['paths']:
            registered.setdefault(name,[]).append(record)
    current={m['path'].removesuffix('_c') for m in reference['models']}
    legacy={p+'_c':f'0x{resource_id(p):016X}' for p in registered if WINDOW.fullmatch(p+'_c') and p not in current}
    work.mkdir()
    def selected(name):
        return toolset.tool(name) if toolset else io.ROOT/'DemoWriter/target/release'/(name+'.exe')
    typed,reader,scheduler,inspector=map(selected,('audit-typed-resource-handles','audit-entity-fields',
                                                'schedule-entity-fields','inspect-entity-events'))
    tools=[io.pin(p) for p in (typed,reader,scheduler,inspector)]
    if toolset:
        toolset.check_unchanged()
    else:
        io.require(tools[0]['sha256']==TYPED_SHA,'Tested canonical typed reader required')
    ids=work/'legacy-window-ids.json';ids.write_text(json.dumps(dict(candidate_path_resource_ids=legacy),indent=2)+'\n')
    receipt=dict(schema='nuke-brush-model-repair.v1',producer=io.pin(__file__),source=source_ref,reference=reference_ref,
                 installed_map=map_ref,tools=tools,legacy_manifest_paths=len(legacy),writes=0,
                 conversion_qualified=False,native_playback_qualified=False)
    def save(): (work/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    def audit(demo,name):
        path=work/(name+'.json')
        proc=subprocess.run([str(typed),str(demo),str(ids),str(path)],capture_output=True,text=True,timeout=600)
        (work/(name+'.log')).write_text(proc.stdout+proc.stderr,encoding='utf8')
        io.require(proc.returncode==0,'Typed window audit failed')
        ref,result=io.document(path);io.require(result['source_demo_sha256']==pin_demo(demo)['sha256'] and
                                              result['exporter_sha256']==tools[0]['sha256'],'Window audit inputs differ')
        return ref,result
    before_ref,before=audit(source,'before');receipt['before']=before_ref
    if not before['matches']:
        shutil.copyfile(source,output)
        io.require(pin_demo(source)==source_ref and pin_demo(output)['sha256']==source_ref['sha256'] and
                   all(io.pin(t['path'])==t for t in tools),'No-op window repair inputs changed')
        receipt.update(status='NO_SURVIVING_LEGACY_WINDOWS',output=pin_demo(output));save()
        return io.pin(work/'receipt.json'),receipt
    obligations={(r['tick'],r['entity_id'],r['class_id'],r['serial']) for r in before['matches']}
    queries=[dict(tick=t,entity_id=e,class_id=c,serial=s,field_paths=[]) for t,e,c,s in sorted(obligations)]
    with tempfile.TemporaryDirectory(prefix='brush-geometry-',dir=io.SCRATCH) as tmp:
        query=Path(tmp)/'queries.json';query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
        raw=subprocess.check_output([str(reader),str(source),str(query)],timeout=180)
        io.require(len(raw)<16*1024**2,'Bounded geometry audit required')
        rows=json.loads(raw)
    geometry={key:signature([r for r in rows if (r['tick'],r['entity_id'],r['class_id'],r['serial'])==key]) for key in obligations}
    schedule,mapping,entities=plan(before,geometry,reference)
    events=json.loads(subprocess.check_output([str(inspector),str(source)],timeout=120))
    for entity in entities:
        entity['source_events']=[dict(tick=e['tick'],kind=e['kind'],checkpoint=e['checkpoint']) for e in events
                                 if (e['entity'],e['class_id'],e['serial'])==(entity['index'],entity['class_id'],entity['serial'])]
    schedule_path=work/'schedule.json';schedule_path.write_text(json.dumps(schedule,indent=2)+'\n')
    intermediate=work/'entities.dem'
    result=subprocess.run([str(scheduler),'--create-only',str(source),str(schedule_path),str(intermediate)],
                          capture_output=True,text=True,timeout=300)
    (work/'scheduler.log').write_text(result.stdout+result.stderr,encoding='utf8')
    io.require(result.returncode==0 and re.findall(r'applied (\d+) scheduled entity-field writes;',result.stdout)==
               [str(len(schedule['writes']))],'Exact window create write count required')
    replacements={old.removesuffix('_c'):new.removesuffix('_c') for old,new in mapping.items()}
    manifest_hashes={record['manifest_sha256'] for old in replacements for record in registered[old]}
    io.require(len(manifest_hashes)==1,'One pinned complete registration manifest required')
    encoded,manifest_report=repair_manifests(read_demo(intermediate),replacements,pin_demo(intermediate)['sha256'],next(iter(manifest_hashes)))
    with output.open('xb') as handle:io.require(handle.write(encoded)==len(encoded),'Complete candidate write required')
    (work/'manifest-repair.json').write_text(json.dumps(manifest_report,indent=2)+'\n')
    after_ref,after=audit(output,'after');io.require(not after['matches'],'Old used window model handles remain')
    io.require(all(io.pin(t['path'])==t for t in tools) and pin_demo(source)==source_ref,'Window repair inputs changed')
    receipt.update(status='GEOMETRY_AND_RESOURCES_CHECKED',writes=len(schedule['writes']),mapping=mapping,
                   entities=entities,schedule=io.pin(schedule_path),after=after_ref,output=pin_demo(output),
                   native_vtables=reference['vtables'],client_sha256=reference['client_sha256'])
    save();return io.pin(work/'receipt.json'),receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('--work',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--reference',type=Path,required=True)
    args=parser.parse_args();ref,result=repair(args.source,args.work,args.out,args.reference)
    print(json.dumps(dict(receipt=ref,status=result['status'],writes=result['writes'],output=result['output'])))


if __name__=='__main__':main()
