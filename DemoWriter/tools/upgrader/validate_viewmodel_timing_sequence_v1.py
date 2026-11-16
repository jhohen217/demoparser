"""Compare source-built consecutive draw/idle updates with a genuine demo.

The source timeline and compiled resources drive generation. Native timing
vectors are read only afterwards as the independent comparison target. This
reports unresolved switch behavior rather than treating an active-child match
as a complete-vector pass. It does not modify a demo or qualify conversion.
"""
import argparse
import csv
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import source_weapon_events
from .network_anim_timing_v1 import decode
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import interval_from_source, timing_field
from .viewmodel_sync_catalog_v1 import weapon_branches
from .viewmodel_timing_sequence_v1 import DrawIdleClock, PawnTimingSequence


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('source', 'timeline', 'resources', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    for name in ('pawn', 'serial', 'from-tick', 'to-tick'):
        parser.add_argument('--'+name, type=int, required=True)
    parser.add_argument('--knife-weapon', required=True,
        help='Explicit known reference knife identity; this harness does not infer paid variants')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    io.require(0 <= args.from_tick <= args.to_tick < args.from_tick+4096,
               'Bounded consecutive validation window required')
    source, timeline = pin_demo(args.source), io.pin(args.timeline)
    _, packets = class_and_packet_index(args.source)
    io.require(set(range(args.from_tick,args.to_tick+1)) <= set(packets),
               'Every requested reference tick must have an actual source packet')
    with args.timeline.open() as stream:
        changes = [row for row in csv.DictReader(stream)
                   if int(row['pawn_entity']) == args.pawn and int(row['tick']) <= args.to_tick]
    io.require(changes and all(int(a['tick']) < int(b['tick']) for a,b in zip(changes, changes[1:])),
               'Strictly ordered original source weapon changes required')
    start = max(i for i,row in enumerate(changes) if int(row['tick']) <= args.from_tick)
    changes = changes[start:]
    first = int(changes[0]['tick'])
    io.require(args.from_tick-first <= 4096, 'Bounded reference warm-up required')
    io.require(all(row['resolution'] == 'exact_handle' and row['handle_proof'] == 'entity_serial'
                   for row in changes), 'Source timeline requires exact-generation weapon proof')
    actions = [row for row in source_weapon_events.read_events(args.source)
               if first <= row['tick'] <= args.to_tick and row['name'] in ('weapon_fire', 'weapon_reload')]
    io.require(not actions, 'This draw/idle reference contains unimplemented source actions')
    resource_pins = []
    def load(name):
        ref, document = io.document(args.resources/name)
        resource_pins.append(ref)
        return document
    root = load('viewmodel.vnmgraph_c.json')
    branches = weapon_branches(root)['weapons']
    interval = interval_from_source(args.source)
    top = root['m_nodes'][root['m_nRootNodeIdx']]
    io.require(top['_class'] == 'CNmSpeedScaleNode::CDefinition' and top['m_flDefaultInputValue'] == 1
               and root['m_controlParameterIDs'][top['m_nInputValueNodeIdx']] == 'weapon_action_speedscale',
               'Reference requires the actual installed default root action scale')
    clock_args = {}
    for change in changes:
        cls = change['weapon_class']
        weapon = args.knife_weapon if cls == 'CKnife' else 'weapon_'+cls.removeprefix('CWeapon').lower()
        io.require(cls == 'CKnife' or cls.startswith('CWeapon'), 'Unqualified source weapon class')
        io.require(weapon in branches, 'Unresolved source branch: '+weapon)
        if weapon in clock_args: continue
        graph = load(branches[weapon]['graph_resource'].rsplit('/',1)[-1]+'_c.json')
        paths, nodes = graph['m_nodePaths'], graph['m_nodes']
        def state(suffix, parent=None):
            node_class = ('CNmTransitionNode::CDefinition' if '/Global Transitions/' in suffix
                          else 'CNmStateNode::CDefinition')
            found = [node for path,node in zip(paths,nodes)
                     if path.endswith(suffix) and node['_class'] == node_class
                     and (parent is None or path == parent+suffix)]
            io.require(len(found) == 1, 'Unique reference action node required: '+suffix)
            return found[0]
        def clip(state_node):
            # Resolve a resource's default nested entry, not every clip under
            # its path (which also includes idle-breaker variants).
            pending, found, visited = [state_node['m_nChildNodeIdx']], [], set()
            while pending:
                index = pending.pop()
                io.require(0 <= index < len(nodes) and index not in visited,
                           'Bounded acyclic compiled clip selection required')
                visited.add(index)
                node = nodes[index]
                kind = node['_class']
                if kind == 'CNmClipNode::CDefinition': found.append(node)
                elif kind == 'CNmStateNode::CDefinition': pending.append(node['m_nChildNodeIdx'])
                elif kind == 'CNmStateMachineNode::CDefinition':
                    states = node['m_stateDefinitions']
                    io.require(all(s['m_nEntryConditionNodeIdx'] == -1 for s in states),
                               'Conditional nested entry requires source parameter selection')
                    pending.append(states[node['m_nDefaultStateIndex']]['m_nStateNodeIdx'])
                elif kind == 'CNmParameterizedClipSelectorNode::CDefinition':
                    pending.extend(node['m_optionNodeIndices'])
                elif kind == 'CNmBlend1DNode::CDefinition':
                    pending.extend(node['m_sourceNodeIndices'])
                elif kind == 'CNmAnimationPoseNode::CDefinition' and node['m_nDataSlotIdx'] == -1:
                    # An absent variation pose supplies no alternate clip.
                    pass
                else: raise ValueError('Unqualified compiled clip selection: '+kind)
            choices = {graph['m_resources'][node['m_nDataSlotIdx']] for node in found
                       if node['m_nDataSlotIdx'] >= 0}
            io.require(len(choices) == 1, 'Reference requires one compiled clip, not a guessed variant')
            return load(next(iter(choices)).rsplit('/',1)[-1]+'_c.json')
        draw_state = state('/Deploying')
        action_path = paths[draw_state['m_nNodeIdx']].rsplit('/',1)[0]
        idle_state = state('/Idle', action_path)
        clock_args[weapon] = (root,graph,clip(draw_state),clip(idle_state),
                              draw_state,state('/Global Transitions/Idle', action_path),weapon)
    class_id, path = timing_field(args.source)
    identity = (args.pawn,class_id,args.serial)
    sequence = PawnTimingSequence(pawn_index=args.pawn,class_id=class_id,serial=args.serial)
    changes_by_tick = {int(row['tick']):row for row in changes}
    cursor = None
    generated = {}
    for tick in range(first,args.to_tick+1):
        outgoing = None
        if tick in changes_by_tick:
            if cursor is not None:
                outgoing = (handle,tick,cursor.advance(tick))
            change = changes_by_tick[tick]
            cls = change['weapon_class']
            weapon = args.knife_weapon if cls == 'CKnife' else 'weapon_'+cls[7:].lower()
            handle = int(change['handle'])
            cursor = DrawIdleClock(*clock_args[weapon],first_held_tick=tick,
                                  interval=interval,action_scale=top['m_flDefaultInputValue'])
        result = sequence.emit(tick=tick,identity=identity,weapon_handle=handle,
                               incoming=cursor.advance(tick),outgoing=outgoing)
        io.require(sequence.snapshot(tick=tick,identity=identity) == result,
                   'Checkpoint snapshot advanced or changed the state')
        if tick >= args.from_tick:
            generated[tick] = dict(payload=result,handle=handle,weapon=weapon,phase=cursor.phase,
                                   switch=outgoing is not None)

    # Only now read native timing, after every prediction has been generated.
    args.out.mkdir()
    query = args.out/'queries.json'
    fields = [path+[i] for i in range(64)]
    query.write_text(json.dumps(dict(queries=[dict(tick=t,entity_id=args.pawn,
        serial=args.serial,class_id=class_id,field_paths=fields) for t in generated])))
    tools = Toolset()
    raw = subprocess.check_output([str(tools.tool('audit-entity-fields')),str(args.source),str(query)],timeout=120)
    io.require(len(raw) <= 32*1024**2, 'Bounded reference field export required')
    rows = json.loads(raw)
    by_tick = {tick:{} for tick in generated}
    for row in rows:
        if row['value'] == '<absent/default>': continue
        io.require(row['value'].startswith('U32('), 'Typed native timing byte required')
        by_tick[row['tick']][row['field_path'][-1]] = int(row['value'][4:-1])
    checks = []
    for tick,prediction in generated.items():
        values = by_tick[tick]
        length = len(values)
        io.require(8 <= length <= 64, 'Reference exceeds the explicit field query bound')
        io.require(set(values) == set(range(length)), 'Native vector has missing resident bytes')
        native = bytes(values[i] for i in range(length))
        built = prediction['payload']
        native_document = decode(native)
        io.require(native_document['padding_bits'] < 8, 'Unexpected trailing bytes in native vector')
        actual_root, predicted_root = native_document['root'],decode(built)['root']
        checks.append(dict(tick=tick,weapon=prediction['weapon'],handle=prediction['handle'],
            phase=prediction['phase'],switch=prediction['switch'],exact=native==built,
            active_graph_exact=actual_root['children'][-1]==predicted_root['children'][-1],
            predicted_hex=built.hex(),native_hex=native.hex()))
    result = dict(schema='source-viewmodel-consecutive-validation.v1',source=source,timeline=timeline,
        producer=io.pin(__file__),builder=io.pin(Path(__file__).with_name('viewmodel_timing_sequence_v1.py')),
        toolset=tools.receipt(),resources=resource_pins,identity=identity,interval=interval,
        explicit_reference_knife=args.knife_weapon,window=[args.from_tick,args.to_tick],warmup_start=first,
        predictions_generated_before_native_read=True,donor_timing_bytes_copied=False,
        sample_count=len(checks),exact=sum(c['exact'] for c in checks),
        active_graph_exact=sum(c['active_graph_exact'] for c in checks),checks=checks,
        source_unchanged=pin_demo(args.source)==source,frames_saved=0,
        conversion_qualified=False,promoted=False)
    (args.out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('sample_count','exact','active_graph_exact','source_unchanged')}))


if __name__ == '__main__': main()
