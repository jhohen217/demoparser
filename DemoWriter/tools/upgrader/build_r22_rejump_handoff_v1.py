"""Publish the short landing-to-jump continuation in the r22 AWP sequence."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .apply_bounded_timing_timeline_v1 import check_envelope
from .build_phase_carry_window_v1 import changed_frames
from .build_r22_crouched_direction_demo_v1 import read_fields, resident
from .continue_landing_into_jump_v1 import AIR, LAND, START, continue_landing
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def stock_clocks(selection, dwell):
    """Extract contact-relative clocks from independently recorded short re-jumps."""
    cases = [c for c in selection['cases'] if c['dwell']==dwell]
    io.require(len(cases)>=2, 'Two complete native re-jumps with the same dwell are required')
    tables = []
    for c in cases:
        traces = {r['tick']:r for r in c['traces']}
        clocks = {}
        for tick,row in traces.items():
            if tick<c['contact']:
                continue
            phases = [item['sample'][1] for item in row['tasks'] if item['sample'] and item['sample'][0]==LAND]
            if phases:
                value, = phases
                clocks[tick-c['contact']] = value
        begin = traces[c['second']]['tasks']
        names = {item['sample'][0] for item in begin if item['sample']}
        io.require(any(START.fullmatch(name) for name in names) and
                   any(name.startswith('planted_start_') for name in names) and
                   not any(AIR.fullmatch(name) for name in names), 'Native re-jump must carry its grounded pose')
        io.require(clocks[0]==0 and list(clocks)==list(range(len(clocks))) and
                   len(clocks)>=dwell+12, 'Stock landing clock must remain readable through the blend')
        tables.append(clocks)
    io.require(all(t==tables[0] for t in tables), 'Stock contact clocks disagree')
    return tables[0], [c['takeoff'] for c in cases]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('parent','control','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    build_ref,build = io.document(args.parent)
    stock_ref,stock = io.document(args.control)
    record_ref,record = io.document(stock['stock']['path'])
    io.require(record_ref==stock['stock'] and record['recorded_demo']==stock['demo'] and
               record['owned_process_closed'] and record['frames_saved']==record['process_exit_code']==0 and
               pin_demo(stock['demo']['path'])==stock['demo'], 'Sealed complete stock cases required')
    io.require(build['schema']=='r22-airborne-draw-handoff.v1' and build['ledge'] is not None,
               'R22 landing-aware predecessor required')
    base,original = build['candidate'],build['original']
    io.require(all(pin_demo(d['path'])==d for d in (base,original)), 'Exact original and predecessor required')
    layout_ref, layout = io.document(build['schedule']['path'])
    parent_ref,parent = io.document(build['parent']['path'])
    io.require(layout_ref==build['schedule'] and parent_ref==build['parent'], 'Published timeline layout changed')
    writer = io.pin(parent['writer']['path'])
    io.require(writer==parent['writer'], 'Published recipe writer changed')
    mapping_ref,profile = io.document(DEFAULT_PROFILE)
    io.require(stock['profile']==mapping_ref, 'Stock and r22 must share the observed resource catalog')
    mapping = ResourceIndexMap(profile)
    context = dict(mapping.context(2),recipe_version=2)
    pawn,serial,cls = (layout[k] for k in ('pawn','serial','class_id'))
    contact, first = build['contact'],build['restore']
    clocks, cases = stock_clocks(stock,first-contact)
    end = contact+len(clocks)
    source_catalog_ref,catalog = io.document(build['source_motion'][0]['path'])
    actor_ref,actor = io.document(build['source_motion'][1]['path'])
    io.require([source_catalog_ref,actor_ref]==build['source_motion'] and actor['actor']['pawn']==pawn and
               actor['actor']['pawn_wire']>>14==serial, 'Exact original pawn generation required')
    source_clocks = [(row['label'],row['server_tick']) for row in catalog['clock']]
    verify(actor['records'],source_clocks,actor['source_digest'],actor['samples'])
    cells = {t:v for t,_,v in expand(actor['records'],source_clocks) if contact-1<=t<=end}
    io.require(len(cells)==end-contact+2 and all(bool(v['m_fFlags']&1)==(contact<=t<first)
               and v['m_hActiveWeapon']==cells[first]['m_hActiveWeapon'] and v['m_lifeState']==0 and v['m_iHealth']>0
               for t,v in cells.items()), 'Original contact, next takeoff and continuous held AWP required')
    io.require([c['landing']['additive_phase'] for c in build['changes'] if c['landing']]==
               [clocks[i] for i in range(first-contact)], 'Published landing and stock elapsed clocks disagree')
    tools = Toolset()
    reader = tools.tool('demo-writer')
    args.out.mkdir()
    query = args.out/'query.json'
    query.write_text(json.dumps(dict(queries=[dict(tick=t,entity_id=pawn,class_id=cls,serial=serial,field_paths=[])
                                             for t in range(first-1,end+2)])),encoding='utf8')

    def read(demo):
        data = json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(query)],timeout=120))
        result = defaultdict(dict)
        for row in data:
            io.require((row['entity_id'],row['class_id'],row['serial'])==(pawn,cls,serial),
                       'Unexpected record in resident body query')
            key = tuple(row['field_path'])
            items = result[row['tick']]
            io.require(key not in items or items[key]==row['value'], 'Inconsistent resident value')
            items[key] = row['value']
        return result

    before = read(base['path'])
    frames = []
    for t in range(first,end):
        old = resident(before,t)
        topology = bytes(old['slots'][old['slot']])
        first_jump = t==first
        top,payload = continue_landing(topology,bytes(old['payload']),context,mapping,phase=clocks[t-contact],
                                       first_jump_label=first_jump)
        slots = list(old['slots'])
        slots[old['slot']] = list(top)
        frames.append(dict(tick=t,slot=old['slot'],slots=slots,payload=list(payload)))
    restored = resident(before,end)
    final = decode(bytes(restored['slots'][restored['slot']]),bytes(restored['payload']),context)
    io.require(all(mapping.resource_name(f['raw'],2).rsplit('/',1)[-1] != LAND+'.vnmclip_c'
                   for f in final['payload']['fields'] if f['name'].endswith('.sample.resource_index')),
               'The landing additive must be gone at the exact restore')
    frames.append(restored)
    request = args.out/'schedule.json'
    request.write_text(json.dumps(dict(layout,base_sha256=base['sha256'],frames=frames),indent=2)+'\n',encoding='utf8')
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'],base['path'],str(request),str(candidate)],check=True,capture_output=True,timeout=180)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    after = read(candidate)
    io.require(all(resident(after,f['tick'])==f for f in frames) and
               all(after[t]==before[t] for t in (first-1,end,end+1)), 'Exact publication and restore required')
    check_envelope(base['path'],candidate,first)
    expected = [(7,t) for t in range(first,end)]
    io.require(changed_frames(base['path'],candidate) in (expected,[*expected,(7,end)]),
               'Unexpected changes outside the landing continuation')
    old,_ = read_fields(reader,base['path'],first,end,pawn)
    new,_ = read_fields(reader,candidate,first,end,pawn)
    events = event_rows(candidate)
    io.require(old and old==new and events==event_rows(Path(original['path'])),
               'Original non-recipe state and events are required')
    for command, options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        run = subprocess.run([str(reader),command,*options,str(candidate)],check=True,capture_output=True,timeout=360)
        (args.out/(command+'.log')).write_bytes(run.stdout+run.stderr)
    tools.check_unchanged()
    with (args.out/'result.json').open('x',encoding='utf8') as f:
        json.dump(dict(schema='r22-rejump-handoff.v1',producer=io.pin(__file__),parent=build_ref,base=base,
                       original=original,candidate=pin_demo(candidate),stock=stock_ref,stock_cases=cases,
                       contact=contact,first=first,restore=end,clock=clocks,schedule=io.pin(request),writer=writer,
                       other_writes_preserved=len(old),events_preserved=len(events),conversion_qualified=False),
                  f,indent=2,allow_nan=False)
        f.write('\n')
    print(io.pin(args.out/'result.json'))


if __name__=='__main__':
    main()
