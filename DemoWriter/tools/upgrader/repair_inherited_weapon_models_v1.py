"""Replace unavailable inherited weapon models at exact typed entity creates.

Counterparts are derived from registered names and current VPK payloads, rather
than a per-demo entity table. Body masks, animation inputs and gameplay stay intact.
The canonical typed reader is an explicit pinned dependency; native qualification
and original source-state/event checks remain separate gates.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo,read_demo
from .weapon_model_resources_v1 import discover_counterparts, verify_payloads, registered_before_playback
from tools.source2_resource_id import resource_id


TYPED_SHA = 'A25695B7B29660BC60ED04A65D23DBD418B4FB054E06BB7F2D0968CDA91D01B2'


def create_schedule(audit, mapping):
    writes = {}; used = {}
    for row in audit['matches']:
        io.require(row['record_kind'] == 'effective_create_snapshot', 'Legacy model packet writes need a separate reviewed rule')
        io.require(row['schema_type'] == 'CStrongHandle< InfoForResourceTypeCModel >' and
                   row['field_name'].split('.')[-1] == 'm_hModel' and row['class_name'] != 'CCSPlayerPawn',
                   'Only typed non-pawn model creates may be corrected')
        paths = row['warning_paths']
        io.require(len(paths) == 1 and paths[0] in mapping, 'No verified current counterpart for used model')
        old, new = paths[0], mapping[paths[0]]
        expected = old.removeprefix('phase2/').removesuffix('_ag2.vmdl_c')+'.vmdl_c'
        io.require(old.startswith('phase2/weapons/') and old.endswith('_ag2.vmdl_c') and new == expected,
                   'Weapon counterpart naming rule differs')
        previous = resource_id(old.removesuffix('_c'))
        io.require(int(row['resource_id'], 16) == previous and row['value'] == f'U64({previous})',
                   'Typed resource value/path differs')
        tick, entity, cls, serial, path = (row['tick'],row['entity_id'],row['class_id'],row['serial'],row['field_path'])
        io.require(all(type(v) is int for v in (tick,entity,cls,serial)) and -1 <= tick <= 10000000 and
                   0 <= entity < 32768 and 0 <= cls < 65536 and 0 <= serial < 1<<17 and
                   type(path) is list and 1 <= len(path) <= 7 and all(type(v) is int and v >= 0 for v in path),
                   'Bounded exact create identity required')
        key = (tick,entity,cls,serial,tuple(path))
        write = dict(tick=tick,entity_index=entity,class_id=cls,serial=serial,field_path=path,
                     value=dict(type='u64',value=resource_id(new.removesuffix('_c'))))
        io.require(key not in writes or writes[key] == write, 'Conflicting create identity')
        writes[key] = write; used[old] = new
    return dict(writes=list(writes.values())), used


def repair(source, work, output, *, toolset=None):
    source, work, output = Path(source), Path(work), Path(output)
    fresh_directory(work)
    io.require(output.is_absolute() and output.is_relative_to(io.SCRATCH) and not output.exists(), 'Fresh Dockcase candidate required')
    io.ordinary_path(output.parent, (io.SCRATCH,))
    source_ref = pin_demo(source)
    data = read_demo(source)
    candidates, mapping, _ = discover_counterparts(data)
    typed = toolset.tool('audit-typed-resource-handles') if toolset else io.ROOT/'DemoWriter/target/release/audit-typed-resource-handles.exe'
    scheduler = toolset.tool('schedule-entity-fields') if toolset else io.ROOT/'DemoWriter/target/release/schedule-entity-fields.exe'
    typed_ref, scheduler_ref = io.pin(typed), io.pin(scheduler)
    if toolset:
        toolset.check_unchanged()
    else:
        io.require(typed_ref['sha256'] == TYPED_SHA, 'Tested typed resource reader required')
    work.mkdir()
    ids = work/'candidate-ids.json'
    ids.write_text(json.dumps(dict(candidate_path_resource_ids={p:f'0x{resource_id(p.removesuffix("_c")):016X}'
                                                              for p in candidates}), indent=2)+'\n', encoding='utf8')
    receipt = dict(schema='inherited-weapon-model-repair.v1',producer=io.pin(__file__),source=source_ref,
                   typed_reader=typed_ref,scheduler=scheduler_ref,candidate_paths=len(candidates),
                   available_counterparts=len(mapping),conversion_qualified=False,native_playback_qualified=False)

    def save():
        (work/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')

    def audit(demo, destination):
        proc = subprocess.run([str(typed),str(demo),str(ids),str(destination)],capture_output=True,text=True,timeout=600)
        destination.with_suffix('.log').write_text(proc.stdout+proc.stderr,encoding='utf8')
        io.require(proc.returncode == 0, 'Typed effective-create audit failed')
        ref, report = io.document(destination)
        io.require(report['source_demo_sha256'] == pin_demo(demo)['sha256'] and report['exporter_sha256'] == typed_ref['sha256'],
                   'Typed audit inputs differ')
        return ref, report

    receipt['status'] = 'AUDITING'; save()
    before_ref, before = audit(source,work/'before.json')
    schedule, used = create_schedule(before,mapping)
    receipt.update(before=before_ref,writes=len(schedule['writes']),used_mapping=used)
    if used:
        receipt['resources'] = verify_payloads(used.values())
        receipt['registrations'] = registered_before_playback(data,used.values())
        schedule_path = work/'schedule.json'
        schedule_path.write_text(json.dumps(schedule,indent=2)+'\n',encoding='utf8')
        receipt['schedule'] = io.pin(schedule_path); save()
        proc = subprocess.run([str(scheduler),'--create-only',str(source),str(schedule_path),str(output)],
                              capture_output=True,text=True,timeout=300)
        (work/'scheduler.log').write_text(proc.stdout+proc.stderr,encoding='utf8')
        applied = re.findall(r'applied (\d+) scheduled entity-field writes;',proc.stdout)
        io.require(proc.returncode == 0 and applied == [str(len(schedule['writes']))], 'Exact model-create write count required')
        after_ref, after = audit(output,work/'after.json')
    else:
        shutil.copyfile(source,output)
        io.require(pin_demo(output)['sha256']==source_ref['sha256'],'No-op model copy differs from audited source')
        # The before audit already proves these exact bytes. Do not parse a
        # whole match twice when no create needs correction.
        after_ref,after=before_ref,before
        receipt['after_audit_reused_identical_bytes']=True
    io.require(not after['matches'], 'Unavailable weapon model references remain in effective creates/packet writes')
    io.require(pin_demo(source) == source_ref and io.pin(typed) == typed_ref and io.pin(scheduler) == scheduler_ref,
               'Model correction inputs/tools changed')
    receipt.update(after=after_ref,output=pin_demo(output),status='MODELS_CHECKED')
    save()
    return io.pin(work/'receipt.json'), receipt
