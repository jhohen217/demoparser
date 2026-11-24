"""Build an all-player timing diagnostic with explicit resets at every gap.

This preserves the public upgrader's body recipes. Unknown timing intervals
remain explicit base-data fallbacks and cannot qualify a complete conversion.
"""
import argparse
import bisect
import collections
import json
import mmap
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import scalar, path_map, serializer_paths
from .extract_legacy_timing_signals_v1 import SOURCE_TIMING_JSON_LIMIT
from .external_cs2_upgrader_v1 import event_rows, one_field, payload, wire, source_weapon_events
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .build_viewmodel_draw_timing_v1 import f32
from .timing_signal_deltas_v1 import expand_signals
from .stream_entity_audit_v1 import run as stream_audit
from .stream_entity_audit_v1 import read_json_lines, write_query_groups


def clock_source_matches(ref):
    current = io.pin(ref['path'])
    if current == ref:
        return True
    # Bind compatibility to the exact reviewed successors and predecessor
    # artifacts. These policy extensions preserve earlier trace payloads.
    successors = {
        'legacy_knife_idle_switch_v1.py': (
            (1957,'B789D9A4A05E0318F7264FC4D62724F246E033B274BECB5F7BDB2D1836ACEC22'),
            ((1598,'9D6402D21FD60969C567A3285AD8798EAEB61B4962C2E761DE5E37842133AF88'),)),
        'legacy_owned_switch_v1.py': (
            (6335,'DB07E1D48D5DD387D3536B104FD1BDB8A48B4C10234AB21A54FD08A7BB34A760'),
            ((3561,'136EA18D5C0C29F6060DE346E4480F305D09966203CBBD1980FBEE697BA8CC58'),)),
        'knife_attack_timing_v1.py': (
            (10078,'75E9B8BD77AC8B913EF146CAC2CE5E24FB06B4BC9C435E2D33B90B49A1782275'),
            ((9753,'8846758BFC643EBCC56934338CB72789F3F8095F06D89C441C8010E2E10B0F6C'),)),
        'timing_asset_binding_v1.py': (
            (4657,'FA0D736D90B72DDE6EE3271DADA15D2717C14B9997148F3B4B4A0E1556586088'),
            ((4076,'770F77837C400E9DE68C3B6C879566EA4F31D0A55B1F67AE3E3D003C9B6CF817'),)),
        'legacy_ssg08_timing_policy_v1.py': (
            (5085,'C30B9A1888FF057E4EBB0DCF4516A3DB9404661BAD1FD857556116090251A4F4'),
            ((4351,'F9A1A48762E98716DC15DEEBAFFC7E85FDD5FA77261B4F6C947FBB716CB22D5B'),
             (3537,'036D4F30059BDE1BB802CE5D853B830480EFCD8047C24232D52C3CC031AFBF60'),)),
        'economy_knife_opening_policy_v1.py': (
            (5007,'0558B9A7BD581EEF31B16F7199F605D516D42644EE6E613AA7E0865A7B221B6C'),
            ((4082,'0DF8A90E1C501F0BB7B206EA56BFA4809DA8C71FB5142DCA215191C49E5AFA20'),)),
        'armored_knife_contact_policy_v2.py': (
            (3906,'1C63C71E5D70E4AF6E29FD931BC41CB2BEFA3545FCC69ECC9B656FA6727A91E2'),
            ((3682,'C8FE0A1BE33420BD1E1D6B7DBDA26FC0D9C1660A7488CE6CD679875E0242CEEA'),)),
        'prove_armored_knife_contact_2000948_v1.py': (
            (7589,'5FF925CB94D24BD01DF1457179BB650F71810B7E6F37B1A9F0355A2DF71A73CF'),
            ((7531,'123F7BBFD5E120BCD182643371663E24B59C9F509FB747560ED91DA85747D058'),)),
        'primary_knife_attack_policy_v1.py': (
            (3744,'861C1D60061F7FAEECDBC57F6800FDC98799AE7FA0FBD635726C0FEE85033617'),
            ((3519,'CBCFC31B96A18417F54563E826065E39190F635C6AC6AA672645CA184111A4A3'),)),
        'prove_primary_knife_attack_2000948_v1.py': (
            (7671,'B1E3A6F69F57265265D35B4711B6DA78568E6605B91B403F14836AF91F389068'),
            ((7613,'917D5D5401FFC04E3A340DAC63FD1C46A41879A7C67B236BBFC8D7725D826C20'),)),
        'legacy_knife_contact_policy_v1.py': (
            (8290,'1572C78B75C5BD88E9D2164337275D751EE90EE2522A62ECCDD227B3B7A648BA'),
            ((7824,'829B6BC4F8870E71F337CCA521949593F86A6A93F6A893EBA320A1348825440A'),)),
        'legacy_action_return_switch_v1.py': (
            (5996,'A263E99D61DA26944369CDCB39487B78A1C4933FC6618D017D959F1C9C1FF4A2'),
            ((5878,'4F9928ED7F36507F3ABC27F941DDB51DE8389F966B0B68FD393C63838D3AC348'),)),
        'legacy_pin_cancel_switch_v1.py': (
            (4683,'951006034001DBB2A54DE784FC616CD04271CF8480A1DC87D2B89C9B63E60716'),
            ((4298,'88C6F8738517B6894B2EE0BA41197C4C857D8A735C1EADDDBF61DB630E915006'),)),
        'elite_draw_timing_v1.py': (
            (7495,'F2E984556F6AB418DEE47E5CF06567AF85AD0778D5592629A687194FB483180F'),
            ((7009,'731F7A79956802222A0774B2F3F24BF9315D4F6E5471E50889CB5A619EA459B9'),)),
        'source_weapon_timing_sequence_v1.py': (
            (17216,'546FBDF2C95BF294F2353D82875F44F8138A9CB1F24A1AB69E98C3C54B803BEF'),
            ((17155,'5FF86D03AB69C62A80612478ECC4DBA0F8ED071EBA736DFFF403EDC904247C03'),
             (17165,'BEB1180E214B1720F218BEEFEFA1005A4C0F1D18ED6F6A739A318E4F38040859'),
             (17014,'E3FE5D7FD9A93904A122B74E6E2222ABF7E242AF647DD7ABE8A31E14154CED64'),
             (16910,'4EB7C2B4C58DF693831EB39260AE919C0E845B1D267FDDC1B772413712D27DB4'))),
        'source_action_timing_v1.py': (
            (18748,'D87D44E72AF3D9BDE5E5671071805A817D5736E239CC6E1D33A1FE9CEB9164A1'),
            ((18825,'1CB259728A83C5896875A1BFFBFC585BEF79385690B948767A5D2F31A0BF05C9'),)),
        'source_knife_opening_v1.py': (
            (7665,'38A5B95FD0A811BE1B3E0C201B22FD43DD3954624B41F85F7321979057B8864E'),
            ((7531,'125D509368FA296F0FE4ABB4BF4973533E3C035B6E3A5CBEC7134CE86ACB346E'),
             (6061,'7A168BB51D678474C855368EC701C3E954DA40246BCA4154C184E184CFCA9709'),
             (3920,'BA5F90426A11D12E73F4046ECD032756DBB97C5C513A320BC800C87DD65D562E'),)),
        'scope_input_timing_v1.py': (
            (3205,'E19B97583983D298A2EE8670910FF34775223BE6ACCB13CDF4137BAA313DC3A3'),
            ((3087,'8482EF58216B49A48CCDD5BF74D07ECF21D25C5E6F41AFEE92785E09DF924F7D'),)),
        'weapon_idle_driver_v2.py': (
            (1217,'8F31544614CD50163949BFB6F2F9CB73242298636F5C6B729D98702A494C9815'),
            ((886,'52BAD49E1E8FD3BA151E9387D5271E41E7969AC355695B2B5782CE2FDDA8A948'),)),
        'economy_knife_attacks_2000948.json': (
            (3728,'9191A5570B15DF2FC39F1E24AC6A5D3F71968FDA8D5449F134E5D0FA85A941E9'),
            ((2236,'A6D192FCE3E2C630888D3A422A170B47609763670FBE28F76BBA83160C12A660'),)),
        'build_viewmodel_draw_timing_v1.py': (
            (12311,'7FC3B3A8DA9AC876CEF0ADEBEDA9FD6779F8BB7EFF7A0000E28DB9124E2B68BF'),
            ((11767,'4F577D4011A5B33A8A60FA15801FC4F917FB5DA5D74AB7016C049BB918A1AD57'),)),
        'viewmodel_timing_sequence_v1.py': (
            (10469,'97436BAE1477F48056F1AF118A0F5537302E25E7CEDC3814C510801C85649591'),
            ((9658,'310976D61128554AFC0CF1B309BB5DF60492264B117B670E365B7B5E552F4B1C'),)),
        'legacy_cross_slot_gun_drop_v1.py': (
            (2257,'9F4E6993B1809D66718E78A1F2D8A045DBCE9946A427268D3264C4A77575F5E0'),
            ((1989,'6E669C8412BF66CFBD9F5A40E1179CC967A996BF937D9B7B3A9339740770D542'),
             (1795,'132BF1B328FFF40A4E3CCD605192C4958F5603A2E2BB54A9086160FD7D402720'),)),
        'legacy_detached_equipment_v1.py': (
            (5517,'EBDBB95578800749C2A0F0E5013BE1F90E40F64A51F11ABE7CF2E16DA53FB938'),
            ((5258,'5D326EFA6CCCA68AB94DC3E863761CED3A46873F0C8F76775E46DD2C484B8059'),
             (4676,'0041F8553E66949B733AA7D6DE2E2D9B2E38773995426A544D1BE88DAD64828C'),)),
        'legacy_deleted_idle_switch_v1.py': (
            (3749,'206E0C50250434E5E1333A34C3A7BB1EABE8E725E9C4ED8F69638D9AFB2F6776'),
            ((3392,'FF19B86FE677261F5C76B10E8F00367859AB71DB5B0CF683E613D6C75343EEDF'),
             (2012,'BE0428B10F69FA1C44DE9355EE983971B3E98D59E9ADE71040608474B2D07840'))),
        'legacy_round_replacement_v1.py': (
            (8700,'DCCD08BBD844846D7B0E607998F19CB09C19F54EB134D3FB57839689C56F5EC4'),
            ((8142,'12D79BB6B24E085C0C2A695B1843BF407D79D50D02956309BEB9B3CD8F590EB8'),
             (7933,'77E7562078900921268BE10F7D975DD21D968B688F4CA1F2173FD490CEDBD563'),
             (7813,'C055A2D6383FAD4C243D2AB9E384C84AD5307B09D122427C78365B9A9A70D8A5'))),
        'legacy_primary_knife_clock_v1.py': (
            (3443,'69B45E2B484FCB53D90A3CFFA88F077DA1794805ED571CADB32E61CEB019C84D'),
            ((3799,'E2173034F7C98A94231CA976C4CC96C69535ACAC8F97370C9784898E9D0458F9'), (2407,'69B56037E687BDAFEAC2C85889E9387A2D8280B6DE98D9682F7F5BD519CB228B'),)),
        'legacy_reload_drop_switch_v1.py': (
            (3035,'23F67F1FA7DF62DB4B15AB42CAC74FF94350C27A98B22E083A01E6903E4E8F9A'),
            ((2872,'6F12798D5B9E4C11CFD43CB12D134EB8D2E5896A1C392A3BDB97954E6A5636DD'),
             (1601,'57EFED2A341276FB3A471A903B8EB9F0D93483D7A688A874CF338AA0471AE677'),)),
        'legacy_knife_c4_switch_v1.py': (
            (4841,'502A76D669F65336B8E1C9C181B46F17F72F52CCAEBA9064210029A8C125CAB8'),
            ((4835,'18E8CC4DC021F7267DBAF4BB9DBCD1EC94B5F617F33AD5A12175055960D27EB3'),
             (2638,'1B29C7C142EE89FF02FCF3F98557579FF5A3E96E94569EFB851EED53275A2C19'),
             (1463,'4CFDB990DB9BC77B665DE8234975BC297F7A64D8298F19754FCF12F6616D009F'))),
    }
    path = Path(current['path'])
    reviewed = successors.get(path.name)
    directory = Path(__file__).resolve().parent
    if path.name == 'economy_knife_attacks_2000948.json':
        directory = directory/'profiles'
    return (reviewed is not None and path == directory/path.name
            and (current['bytes'],current['sha256']) == reviewed[0]
            and any(ref == dict(current, bytes=size, sha256=sha) for size,sha in reviewed[1]))


def timeline(actor, ticks):
    """Expand only observed packets; never carry a constructed row into a gap."""
    spans = actor['spans']; records = actor['recipes']
    starts = [s['start'] for s in spans]; times = [r['tick'] for r in records]
    io.require(starts == sorted(set(starts)) and times == sorted(set(times)), 'Ordered trace required')
    io.require(all(a['end']+1 == b['start'] for a,b in zip(spans,spans[1:])), 'Contiguous trace spans required')
    io.require(ticks == sorted(set(ticks)), 'Ordered source packets required')
    for t in ticks:
        at = bisect.bisect_right(starts,t)-1
        io.require(at >= 0 and t <= spans[at]['end'], 'Packet outside source trace')
        span = spans[at]
        if span['status'] == 'built_pending_native':
            ri = bisect.bisect_right(times,t)-1
            io.require(ri >= 0 and records[ri]['tick'] >= span['start'], 'No recipe seed after gap')
            yield dict(records[ri], tick=t, status=span['status'], reason=None)
        else:
            io.require(span['status'] in ('gap','not_required_dead'), 'Unknown trace status')
            yield dict(tick=t, status=span['status'], reason=span['reason'])


class Lifetimes:
    def __init__(self, events):
        self.rows = collections.defaultdict(list)
        self.checkpoints = collections.defaultdict(set)
        for r in events:
            identity = (r['entity'],r['class_id'],r['serial'])
            if r['checkpoint']:
                if r['kind'] == 'create': self.checkpoints[r['tick']].add(identity)
            else: self.rows[r['entity']].append(r)
        self.ordered_ticks = {}
        for entity, rows in self.rows.items():
            ticks = [r['tick'] for r in rows]
            if all(a <= b for a, b in zip(ticks, ticks[1:])):
                self.ordered_ticks[entity] = ticks

    def present(self, tick, identity):
        if tick in self.checkpoints and identity not in self.checkpoints[tick]: return False
        entity = identity[0]
        rows = self.rows.get(entity, ())
        if entity in self.ordered_ticks:
            offset = bisect.bisect_right(self.ordered_ticks[entity], tick)
            last = rows[offset-1] if offset else None
        else:
            last = next((r for r in reversed(rows) if r['tick'] <= tick), None)
        if last is None: return False
        return last['kind'] == 'create' and (last['entity'],last['class_id'],last['serial']) == identity


def reset_disposition(requesters,owners,*,source_override):
    """An old pawn's reset cannot change a weapon now owned by another pawn."""
    io.require(len(owners)<=1,'Conflicting current pawn ownership at reset')
    if owners and not owners.intersection(requesters):return 'skip_transferred_owner'
    if source_override:return 'keep_source_constructed_fields'
    return 'restore_base'


def verify_timing_packets(data, signals):
    """Verify the timing clock and checkpoints before using another conversion as the base."""
    first = 0 if 0 in signals['checkpoints'] else 1
    expected = ([0] if first == 0 else []) + signals['observed_ticks']
    observed = []
    for frame in wire.frames(data):
        kind, tick = frame[1] & ~64, frame[2]
        if kind not in (7, 13) or tick < first:
            continue
        packet = one_field(payload(frame), 2) if kind == 13 else payload(frame)
        clocks = [value for msg, body, _, _ in wire.messages(one_field(packet, 3)) if msg == 4
                  for tag, encoding, value, _ in wire.fields(body) if tag == 1 and encoding == 0]
        io.require(clocks == [signals['origin'] + tick], 'Target network clock differs at tick '+str(tick))
        observed.append((kind, tick))
    io.require([tick for kind, tick in observed if kind == 13] == signals['checkpoints'],
               'Target checkpoint labels differ from the original timing signals')
    io.require(len(set(observed)) == len(observed)
               and list(dict.fromkeys(tick for _, tick in observed)) == expected,
               'Target packet labels differ from the original timing signals')
    return observed


def external_timing_base(receipt, signals):
    io.require(receipt['source'] == signals['source']
               and receipt['status'] == 'OFFLINE_CHECKED_CANDIDATE',
               'Checked public upgrade output for the same original required')
    base = receipt['output']
    if receipt['schema'] == 'external-cs2-upgrade.v1':
        io.require(receipt['events']['identical_order_and_values']
                   and receipt['structural']['exit_code'] == receipt['packet_roundtrip']['exit_code'] == 0,
                   'Public upgrade verification did not pass')
    elif receipt['schema'] in ('source-timing-base.14055-14200.v1',
                               'independent-nuke-baseline-complete-candidate.2000948.v1',
                               'continuous-body-checked-timing-base.v1'):
        for check in ('structural', 'packet_roundtrip'):
            proof = receipt['checks'][check]
            io.require(proof['exit_code'] == 0 and proof['command'][-1] == base['path']
                       and io.pin(proof['log']['path']) == proof['log'], 'Prepared base proof changed: '+check)
        events = event_rows(Path(signals['source']['path']))
        io.require(len(events) == receipt['preserved_game_events']
                   and event_rows(Path(base['path'])) == events,
                   'Prepared base events differ from the original')
    else:
        raise ValueError('Unrecognized public base receipt')
    io.require(pin_demo(base['path']) == base, 'Public upgrade output changed')
    with Path(signals['source']['path']).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        original_order = verify_timing_packets(data, signals)
    with Path(base['path']).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        io.require(verify_timing_packets(data, signals) == original_order,
                   'Target ordinary and checkpoint frame order differs')
    return base


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for key in ('trace','writer','out'): p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--writer-sha256',required=True)
    p.add_argument('--resident-auditor',type=Path)
    p.add_argument('--resident-auditor-sha256')
    p.add_argument('--bounded-schedule',action='store_true',help='Plan and verify writes in packet order')
    bases = p.add_mutually_exclusive_group()
    bases.add_argument('--rebuilt-base-receipt', type=Path,
                       help='Use a checked continuous-body rebuild as the timing target')
    bases.add_argument('--external-base-receipt', type=Path,
                       help='Use a checked public conversion or prepared body rebuild of the same original demo')
    p.add_argument('--reference-timing-receipt', type=Path,
                   help='Bind a retained timing trace to the audited run that consumed it')
    a=p.parse_args(argv); fresh_directory(a.out)
    io.require(bool(a.resident_auditor)==bool(a.resident_auditor_sha256),
               'Resident auditor path and digest must be supplied together')
    resident_auditor=io.pin(a.resident_auditor) if a.resident_auditor else None
    if resident_auditor:
        io.require(resident_auditor['sha256']==a.resident_auditor_sha256.upper(),'Resident auditor changed')
    tr, trace = io.document(a.trace)
    prior_ref = None
    if a.reference_timing_receipt is not None:
        io.require(a.rebuilt_base_receipt is not None, 'Historical timing receipt requires a rebuilt base')
        prior_ref, prior = io.document(a.reference_timing_receipt)
        io.require(prior['schema'] == 'source-built-timing-timeline-pilot.v1'
                   and prior['trace'] == tr and prior['source'] == trace['source']
                   and prior['original_events_unchanged'] and prior['resident_written_fields_verified'] > 0
                   and pin_demo(prior['output']['path']) == prior['output'],
                   'Exact audited historical timing replay required')
    else:
        from .build_legacy_timing_trace_v1 import trace_producer_matches
        io.require(trace_producer_matches(trace['producer']), 'Recognized trace producer required')
    for ref in trace['clock_sources']: io.require(clock_source_matches(ref), 'Changed trace source')
    sr, signals = io.document(trace['signals']['path'], maximum=SOURCE_TIMING_JSON_LIMIT)
    io.require(sr == trace['signals'] and signals['source'] == trace['source'] and
        pin_demo(trace['source']['path']) == trace['source'], 'Original source binding changed')
    ir, intents = io.document(signals['intents']['path'], maximum=SOURCE_TIMING_JSON_LIMIT)
    io.require(ir == signals['intents'], 'Intents changed')
    schema_reader=intents.get('extra_tools',{}).get('schema_reader')
    if schema_reader:
        io.require(io.pin(schema_reader['path'])==schema_reader,'Source serializer reader changed')
    base = intents['candidate']
    rebuilt_receipt = None
    external_receipt = None
    if a.rebuilt_base_receipt is not None:
        rebuilt_receipt, rebuilt = io.document(a.rebuilt_base_receipt)
        io.require(rebuilt['schema'] == 'continuous-body-model-base.v1'
                   and rebuilt['original'] == trace['source']
                   and rebuilt['reference_timing_base'] == base
                   and rebuilt['packet_envelope_matches_original_timing_base'],
                   'Rebuilt base must bind the same original timeline')
        base = rebuilt['output']
    elif a.external_base_receipt is not None:
        external_receipt, external = io.document(a.external_base_receipt)
        base = external_timing_base(external, signals)
    io.require(pin_demo(base['path']) == base, 'Base changed')
    if trace.get('legacy_ssg08_bindings'):
        binding_ref, binding = io.document(trace['legacy_ssg08_bindings']['path'])
        io.require(binding_ref == trace['legacy_ssg08_bindings'] and binding['signals'] == sr and
                   binding['source'] == trace['source'] and
                   (binding['target']['sha256'], binding['target']['bytes']) == (base['sha256'], base['bytes']),
                   'Legacy SSG 08 graph evidence must match the exact timing target bytes')
    writer = io.pin(a.writer); io.require(writer['sha256'] == a.writer_sha256.upper(), 'Exact reviewed writer required')
    tools = Toolset(); classes, _ = class_and_packet_index(base['path'])
    pc, timing = timing_field(base['path']); checkpoints = set(signals['checkpoints'])
    life = Lifetimes(json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),base['path']],timeout=60)))
    if a.bounded_schedule:
        from .apply_bounded_timing_timeline_v1 import apply_timeline
        io.require(resident_auditor and schema_reader and external_receipt,
                   'Bounded scheduling requires an exact resident auditor, source schema reader, and checked public base')
        return apply_timeline(a.out, trace_pin=tr, trace=trace, signals=signals, base=base,
                              writer=writer, resident_auditor=resident_auditor, schema_reader=schema_reader,
                              external_receipt=external_receipt, tools=tools, classes=classes,
                              pawn_class=pc, timing_path=timing, lifetimes=life,
                              empty_scalar_pair=external['schema'] == 'source-timing-base.14055-14200.v1')
    ticks = signals['observed_ticks']; io.require(ticks[0] == 1 and len(ticks) <= 10000, 'Bounded original timeline required')
    a.out.mkdir(); qp = a.out/'audit-query.json'; stream_qp=a.out/'audit-query.jsonl'
    audit_count = 0; duplicate_rows = 0

    def query(t, identity, paths):
        return dict(tick=t,entity_id=identity[0],class_id=identity[1],serial=identity[2],field_paths=paths)

    def audit(demo, queries, batch=2048):
        nonlocal audit_count,duplicate_rows
        if resident_auditor and queries:
            with stream_qp.open('w',encoding='utf-8') as query_file:
                write_query_groups(query_file,sorted(queries,key=lambda q:q['tick']))
            audit_count+=1
            seen={};previous_tick=None
            for row in stream_audit([str(a.resident_auditor),str(demo),str(stream_qp)],
                                   a.out/'audit-stderr.log',timeout=900,decode=read_json_lines):
                if row['tick']!=previous_tick:
                    seen.clear();previous_tick=row['tick']
                key=(row['entity_id'],row['class_id'],row['serial'],tuple(row['field_path']))
                if key in seen:
                    io.require(row==seen[key],'Sequential/checkpoint resident values disagree: '+str(key))
                    duplicate_rows+=1
                else:
                    seen[key]=row;yield row
            return
        for start in range(0,len(queries),batch):
            qp.write_text(json.dumps(dict(queries=queries[start:start+batch])))
            audit_count += 1
            if audit_count % 8 == 0: print('Streaming audit batch:',audit_count,flush=True)
            seen={}
            for row in stream_audit([str(tools.tool('audit-entity-fields')),str(demo),str(qp)],a.out/'audit-stderr.log'):
                key=(row['tick'],row['entity_id'],row['class_id'],row['serial'],tuple(row['field_path']))
                if key in seen:
                    # The inspector reports both sequential and checkpoint
                    # copies at shared labels. Both must have the same value.
                    io.require(row==seen[key], 'Sequential/checkpoint resident values disagree: '+str(key))
                    duplicate_rows+=1
                else:
                    seen[key]=row;yield row

    actors=[]; handles={}; guard_queries=[]
    schema_active=(serializer_paths(schema_reader['path'],base['path'],'CCSPlayerPawn',('m_hActiveWeapon',))['m_hActiveWeapon']
                   if schema_reader else None)
    for entry in trace['actors']:
        ar, actor = io.document(entry['trace']['path'], maximum=SOURCE_TIMING_JSON_LIMIT)
        io.require(ar == entry['trace'], 'Actor changed')
        rr, source = io.document(actor['source_signals']['path'], maximum=SOURCE_TIMING_JSON_LIMIT)
        io.require(rr == actor['source_signals'], 'Signals changed')
        pawn = actor['actor']; identity=(pawn['pawn'],pc,pawn['pawn_wire']>>14)
        rows=list(timeline(actor,ticks)); observations={r['tick']:r for r in expand_signals(source['changes'],ticks)}
        io.require(all(life.present(t,identity) for t in [0]+ticks), 'Target pawn lifetime/checkpoint missing')
        active=schema_active
        if active is None:
            discovered=list(audit(base['path'],[query(ticks[0],identity,[])]))
            active=path_map(discovered,('m_hActiveWeapon',))['m_hActiveWeapon']
        for row in rows:
            t=row['tick']; guard_queries.append(query(t,identity,[timing,active]))
            if row['status'] != 'built_pending_native': continue
            obs=observations[t]
            io.require(obs['handle'] == row['handle'] and obs['pawn']['m_iHealth'] > 0 and
                obs['pawn']['m_lifeState'] == 0, 'Source active/alive binding changed')
            for h in (row['handle'],row['outgoing_handle']):
                if h is None: continue
                g=signals['weapon_generations'][str(h)]; wi=(g['entity'],classes[g['class_name']],g['serial'])
                io.require(h == g['entity'] | g['serial']<<14 and life.present(t,wi), 'Target weapon lifetime/checkpoint missing')
                handles.setdefault(h,dict(identity=wi,first=t))
        actors.append(dict(actor=actor,identity=identity,rows=rows,observations=observations,active_path=active))
    lookup={d['identity'][0]:d for d in actors}; roots_checked=0; active_checked=0
    # This diagnostic uses a base with no viewmodel timing writes. Verify that
    # precondition for every observed pawn snapshot before emitting sparse bytes.
    for r in audit(base['path'],guard_queries):
        d=lookup[r['entity_id']]
        if r['field_path'] == timing:
            io.require(r['value'] == '<absent/default>', 'Base contains timing data; sparse diagnostic is not applicable')
            roots_checked+=1
        else:
            io.require(scalar(r['value']) == d['observations'][r['tick']]['handle'], 'Target/source active handle differs')
            active_checked+=1
    io.require(roots_checked == active_checked == len(actors)*len(ticks), 'Missing source guards')
    wanted=('m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTimestamp','m_hOwnerEntity','m_hParent')
    class_names={cls:name for name,cls in classes.items()};schema_paths={}
    for h,g in handles.items():
        cls=g['identity'][1]
        if schema_reader:
            if cls not in schema_paths:
                schema_paths[cls]=serializer_paths(schema_reader['path'],base['path'],class_names[cls],wanted)
            paths=schema_paths[cls]
        else:
            fields=list(audit(base['path'],[query(g['first'],g['identity'],[])]))
            paths=path_map(fields,wanted)
        io.require(set(wanted[:2]) <= set(paths), 'Target gameplay schema incomplete')
        g['paths']=paths
    owner_checks=[]; owners={}
    for d in actors:
        for row in d['rows']:
            if row['status']!='built_pending_native':continue
            g=handles[row['handle']];paths=[g['paths'][k] for k in wanted[2:] if k in g['paths']]
            io.require(paths, 'Target ownership schema incomplete')
            owner_checks.append(query(row['tick'],g['identity'],paths))
            owners[row['tick'],g['identity'][0]]=d['actor']['actor']['pawn_wire']
    owner_values=collections.defaultdict(list)
    for r in audit(base['path'],owner_checks):owner_values[r['tick'],r['entity_id']].append(scalar(r['value']))
    io.require(set(owners)==set(owner_values) and all(owners[k] in owner_values[k] for k in owners), 'Target weapon ownership differs from source pawn')

    writes=[]; expected={}; changed_paths=collections.defaultdict(set); reset_requests={}; resets=[]
    def write(t,identity,path,kind,value):
        key=(t,*identity,tuple(path)); io.require(key not in expected, 'Conflicting planned field')
        io.require(life.present(t,identity), 'Write outside exact live/checkpoint generation')
        expected[key]=value
        writes.append(dict(tick=t,entity_index=identity[0],class_id=identity[1],serial=identity[2],
            field_path=path,value=dict(type=kind,value=value)))
        changed_paths[identity].add(tuple(path))

    reductions=[]; built=0
    for d in actors:
        identity=d['identity']; previous=b''; touched=set(); overridden=False
        first=d['rows'][0]
        initial=bytes.fromhex(first['hex']) if first['status']=='built_pending_native' else b''
        for t,payload,force in [(0,initial,True)]+[(r['tick'],bytes.fromhex(r['hex']) if r['status']=='built_pending_native' else b'',r['tick'] in checkpoints) for r in d['rows']]:
            if force or len(payload)!=len(previous): write(t,identity,timing,'u32',len(payload))
            for i,byte in enumerate(payload):
                if force or i>=len(previous) or byte!=previous[i]: write(t,identity,timing+[i],'u32',byte)
            if len(payload)<len(previous): reductions.append(query(t,identity,[timing+[i] for i in range(len(payload),len(previous))]))
            previous=payload
        for row in [dict(first,tick=0)]+d['rows']:
            t=row['tick']
            if row['status']=='built_pending_native':
                built+=t!=0; overridden=True
                for h,state in [(row['handle'],row['state'])]+([(row['outgoing_handle'],row['outgoing_state'])] if row['outgoing_handle'] is not None else []):
                    g=handles[h]; paths=g['paths']; touched.add(h)
                    write(t,g['identity'],paths[wanted[0]],'u32',state)
                    write(t,g['identity'],paths[wanted[1]],'f32',f32(row['timestamp']))
            elif overridden:
                reset_handles=[]
                for h in sorted(touched):
                    g=handles[h]
                    if life.present(t,g['identity']):
                        reset_requests.setdefault((t,*g['identity']),set()).add(d['actor']['actor']['pawn_wire'])
                        reset_handles.append(h)
                resets.append(dict(pawn=identity[0],tick=t,status=row['status'],reason=row['reason'],requested_live_handles=reset_handles))
                touched=set(); overridden=False
    by_identity={g['identity']:g for g in handles.values()}; reset_queries=[]
    for t,e,c,n in reset_requests:
        g=by_identity[e,c,n]
        reset_queries.append(query(t,(e,c,n),[g['paths'][k] for k in wanted if k in g['paths']]))
    reset_rows=collections.defaultdict(list)
    for r in audit(base['path'],reset_queries):reset_rows[r['tick'],r['entity_id'],r['class_id'],r['serial']].append(r)
    reset_outcomes=[]; pawn_wires={d['actor']['actor']['pawn_wire'] for d in actors}
    for key,requesters in reset_requests.items():
        t,e,c,n=key;g=by_identity[e,c,n];rows=reset_rows[key]
        reset_owner_values={scalar(r['value'])for r in rows if r['field_path'] in [g['paths'][k]for k in wanted[2:]if k in g['paths']]}
        live_owners=reset_owner_values.intersection(pawn_wires)
        io.require(live_owners or reset_owner_values=={0xffffff},'Unknown ownership role at scalar reset')
        keys=[(t,e,c,n,tuple(g['paths'][k]))for k in wanted[:2]]
        present=[k in expected for k in keys];io.require(all(present)or not any(present),'Partial source scalar override')
        disposition=reset_disposition(requesters,live_owners,source_override=all(present))
        reset_outcomes.append(dict(tick=t,entity=e,serial=n,requesters=sorted(requesters),current_owners=sorted(live_owners),disposition=disposition))
        if disposition!='restore_base':continue
        for r in rows:
            if r['field_path'] not in [g['paths'][k]for k in wanted[:2]]:continue
            value=scalar(r['value']);kind='f32' if r['schema_type']=='GameTime_t'else'u32'
            write(t,(e,c,n),r['field_path'],kind,f32(value)if kind=='f32'else value)
    # Every touched field and every constructed observed vector are checked.
    schedule=a.out/'schedule.json'; schedule.write_text(json.dumps(dict(writes=writes),separators=(',',':'))+'\n')
    io.require(schedule.stat().st_size <= 64*1024**2, 'Bounded temporary schedule required')
    output=a.out/'pilot.dem'
    done=subprocess.run([str(a.writer),'--replace-existing-delta-writes','--allow-create-writes',base['path'],str(schedule),str(output)],capture_output=True,text=True,timeout=600)
    io.require(done.returncode == 0, 'Timeline application failed: '+done.stderr[-2000:])
    checks=collections.defaultdict(list)
    for t,e,c,n,path in expected: checks[t,e,c,n].append(list(path))
    verified=0
    for r in audit(output,[query(t,(e,c,n),paths) for (t,e,c,n),paths in sorted(checks.items())]):
        key=(r['tick'],r['entity_id'],r['class_id'],r['serial'],tuple(r['field_path']))
        target=expected[key]; actual=scalar(r['value']); actual=f32(actual) if type(target) is float else actual
        io.require(actual == target, 'Written resident field differs: '+str(key)); verified+=1
    io.require(verified == len(expected), 'Missing write readback')
    vector_queries=[]; vector_targets={}
    for d in actors:
        for row in d['rows']:
            payload=bytes.fromhex(row['hex']) if row['status']=='built_pending_native' else b''
            vector_queries.append(query(row['tick'],d['identity'],[timing]+[timing+[i] for i in range(len(payload))]))
            vector_targets[row['tick'],d['identity'][0]]=payload
    vector_fields=0
    for r in audit(output,vector_queries):
        payload=vector_targets[r['tick'],r['entity_id']]
        target=len(payload) if r['field_path']==timing else payload[r['field_path'][-1]]
        io.require(scalar(r['value'])==target, 'Complete resident vector differs from source trace')
        vector_fields+=1
    pruned=0
    for r in audit(output,reductions):
        io.require(r['value']=='<absent/default>', 'Stale vector descendant after shrink'); pruned+=1
    events=source_weapon_events.read_events(Path(base['path']))
    io.require(source_weapon_events.read_events(output)==events, 'Original events changed')
    changed=[]
    with Path(base['path']).open('rb') as b,output.open('rb') as o,mmap.mmap(b.fileno(),0,access=mmap.ACCESS_READ) as bm,mmap.mmap(o.fileno(),0,access=mmap.ACCESS_READ) as om:
        before=list(wire.frames(bm)); after=list(wire.frames(om))
        io.require(len(before)==len(after), 'Packet count changed')
        for x,y in zip(before,after):
            io.require((x[1]&~64,x[2])==(y[1]&~64,y[2]), 'Packet order/clock changed')
            if x[4]!=y[4]:
                io.require(x[1]&~64 in (7,13), 'Non-entity packet changed')
                changed.append(x[2])
    tools.check_unchanged()
    io.require(pin_demo(base['path'])==base and io.pin(a.writer)==writer
               and pin_demo(trace['source']['path'])==trace['source'], 'Input changed')
    if rebuilt_receipt is not None:
        io.require(io.pin(a.rebuilt_base_receipt) == rebuilt_receipt, 'Rebuilt base receipt changed')
    report=dict(schema='source-built-timing-timeline-pilot.v1',producer=io.pin(__file__),trace=tr,source=trace['source'],base=base,
        output=pin_demo(output),writer=writer,toolset=tools.receipt(),schedule=io.pin(schedule),
        actors=len(actors),observed_built_actor_ticks=built,logical_counts=trace['counts'],gap_reasons=trace['gap_reasons'],
        explicit_resets=resets,base_absent_vector_checks=roots_checked,source_active_checks=active_checked,
        resident_written_fields_verified=verified,pruned_descendants_verified=pruned,audit_batches=audit_count,
        complete_observed_vectors_verified=len(vector_queries),resident_vector_fields_verified=vector_fields,
        base_active_ownership_checks=len(owners),identical_sequential_checkpoint_rows_verified=duplicate_rows,
        scalar_reset_ownership_outcomes=reset_outcomes,
        changed_packet_count=len(changed),original_events_unchanged=True,original_event_count=len(events),
        source_packet_gaps=trace['source_packet_gaps'],frames_saved=0,body_recipes_changed=False,models_changed=False,
        reset_policy='Empty base timing vector; restore base scalars only for exact present generations still owned by the resetting pawn or detached. Preserve current source writes and never reset another pawn\'s weapon.',
        fallback_ticks_qualified=False,native_qualified=False,usable_whole_match=False,conversion_qualified=False,promoted=False)
    if rebuilt_receipt is not None:
        report['rebuilt_base_receipt'] = rebuilt_receipt
    if external_receipt is not None:
        io.require(io.pin(a.external_base_receipt) == external_receipt, 'Public upgrade receipt changed')
        report['external_base_receipt'] = external_receipt
    if resident_auditor:
        io.require(io.pin(a.resident_auditor)==resident_auditor,'Resident auditor changed')
        report['resident_auditor']=resident_auditor
    if schema_reader:
        io.require(io.pin(schema_reader['path'])==schema_reader,'Source serializer reader changed')
        report['schema_reader']=schema_reader
    if prior_ref is not None:
        io.require(io.pin(a.reference_timing_receipt) == prior_ref, 'Reference timing receipt changed')
        report['reference_timing_receipt'] = prior_ref
    (a.out/'pilot.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ('output','actors','observed_built_actor_ticks','resident_written_fields_verified','original_event_count')}))


if __name__=='__main__': main()
