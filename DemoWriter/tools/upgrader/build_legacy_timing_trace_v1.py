"""Run the shared clock builder over complete original per-pawn timelines.

This retains constructible recipes and explicit gaps, never a partial upgraded
demo. Native qualification and full coverage are required before production
grafting. Observed draws can recover an incoming context after an unknown
outgoing tick; that first incomplete tick is always marked as a gap.
"""
import argparse
import bisect
import collections
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from .build_legacy_opening_idle_pilot_v1 import transient_bounds,return_bound
from .build_viewmodel_draw_timing_v1 import f32
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_timing_signals_v1 import role,SOURCE_TIMING_JSON_LIMIT
from .installed_item_models_v1 import item_models
from .legacy_ready_gun_seed_v1 import ready_gun_seed
from . import legacy_ak_draw_drop_v1 as ak_draw_drop
from . import legacy_awp_scope_return_v1 as awp_scope_return
from . import legacy_clipped_ak_deploy_v1 as clipped_ak_deploy
from . import legacy_clipped_knife_attack_v1 as clipped_knife_attack
from . import legacy_clipped_knife_deploy_v1 as clipped_knife_deploy
from . import legacy_stock_ssg08_reload_v1 as stock_ssg08_reload
from . import legacy_stock_ssg08_round_carry_v1 as stock_ssg08_round
from . import legacy_idle_he_c4_v1 as idle_he_c4
from . import legacy_clipped_awp_scope_v1 as clipped_awp_scope
from . import legacy_action_return_switch_v1 as action_return_switch
from . import legacy_deleted_grenade_switch_v1 as deleted_grenade_switch
from . import legacy_deleted_idle_switch_v1 as deleted_idle_switch
from . import legacy_reload_drop_switch_v1 as reload_drop_switch
from . import legacy_knife_c4_switch_v1 as knife_c4_switch
from . import legacy_cross_slot_gun_drop_v1 as cross_slot_gun_drop
from . import legacy_deagle_reload_v1 as deagle_reload
from . import legacy_detached_equipment_v1 as detached_equipment
from . import elite_draw_timing_v1 as elite_draw
from . import legacy_draw_reload_v1 as draw_reload
from . import legacy_aug_timing_v1 as aug_timing
from . import legacy_primary_knife_clock_v1 as legacy_knife_clock
from . import legacy_knife_contact_policy_v1 as knife_contacts
from . import legacy_knife_idle_switch_v1 as knife_idle_switch
from . import legacy_owned_switch_v1 as owned_switch
from . import legacy_rapid_smoke_v1 as rapid_smoke
from . import legacy_pin_cancel_switch_v1 as grenade_cancel_switch
from . import legacy_round_replacement_v1 as round_replacement
from . import legacy_glock_timing_v1 as legacy_glock
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_action_timing_v1 import select_action_clip
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .source_knife_intents_v1 import knife_cooldown_without_fire
from .source_knife_intents_v1 import knife_intent
from .source_knife_opening_v1 import deploy_deadline, hand_switch_redraw, legacy_spawn_seed, observed_opening_equips, opening_profile, source_spawns
from .knife_attack_timing_v1 import ECONOMY_PROOF,INTENT_STATES
from .external_cs2_upgrader_v1 import read_header, recorded_map, source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection, pre_ag2_protocol
from .weapon_idle_driver_v2 import driver_profile
from .source_grenade_intents_v1 import grenade_intent
from .source_c4_intents_v1 import c4_intent,c4_placement_edge
from .source_gameplay_timestamp_v1 import legacy_reload_start, state_timestamp
from .installed_weapon_action_data_v1 import WeaponActionData
from .scope_input_timing_v1 import compatible_scope_clock,scope_change,calibrated_scope_profile
from .timing_signal_deltas_v1 import expand_signals
from .weapon_deletion_generation_v1 import exact_deletion
from .current_toolset_v1 import Toolset


def trace_producer_matches(ref):
    current=io.pin(__file__)
    # Keep reviewed historical traces usable with unchanged clock-source pins.
    before_ssg08=dict(current,bytes=28867,
        sha256='B0FC811F8BC1F556CD145499934FA6C262C8F3346836E64D656321E682B1F609')
    before_economy_opening=dict(current,bytes=30617,
        sha256='466250FF2D2472216F69C72D088817AF3555F1D7F77A2D4A336D40B058B57099')
    before_armored_contacts=dict(current,bytes=31842,
        sha256='4FDFEA98DD5734E808C67E46D505926B86D278774B70C25D414F0EE371D789ED')
    before_proof_driven_contacts=dict(current,bytes=34262,
        sha256='0B3429C08C6FBAC195A6CC13FC2BDF0B6B925F2315BCA847FB929DF75108001A')
    before_primary_attacks=dict(current,bytes=34636,
        sha256='3BBD58F5D68D8DFFBB7C634B8206A8739C51C9C0477750E2E097C41C251A8C2B')
    before_legacy_knife_clocks=dict(current,bytes=36960,
        sha256='06F1EE83746B8D780231C0DA7CFF0DCD40105B4C919B63E0AA9D5DD2079A6EE6')
    before_glock_timing=dict(current,bytes=38157,
        sha256='EE6B442E4FA081C621E23155398B653E47F0BF054291EE4331A3BD7BBB075720')
    before_draw_reload=dict(current,bytes=40327,
        sha256='42BDEF972E792E4CC4E8798762718B0EF4C4180C6D9643108BD29A3305FFFC39')
    before_shared_draw_reload=dict(current,bytes=41749,
        sha256='B453034957B27B424C3E0DFCA591E45787312B7A000D6FEFF5EB672FCA4E1539')
    before_aug_scope=dict(current,bytes=41963,
        sha256='DF4EB2B3C158BF8BE6B006D8B4B362EFE615B4F4D4C71F47D48BA1FAA76B5868')
    before_burst_redraw=dict(current,bytes=43297,
        sha256='169569EF1496ED1FE6B0E333D61CF71E99103253C9FB970F05AED2E8FC3AAAB9')
    before_ak_drop_he_reload=dict(current,bytes=44710,
        sha256='54A1823D3A1A87BED4947B47587C355768A334BEABE35C44ECF544C1A38AF2FC')
    before_knife_contacts=dict(current,bytes=46202,
        sha256='264E908AF47ADD208C1BFD1BFD5A2EC578F6E0D2D081B7279E414E2AF8B0C673')
    before_knife_idle_switches=dict(current,bytes=47509,
        sha256='D637949C98950DC9C413D12D5AD743E2CE78D1BAF6FC7D6E18C6C5B7862348C5')
    before_deagle_reload=dict(current,bytes=48180,
        sha256='DCD3F911058891032DF26FB51D984C4C950DE5336006D75FCFF537FB6BAA1D33')
    before_awp_scope_return=dict(current,bytes=49006,
        sha256='D09A862D0631065189F19C8152A4E2991CA1B95FA3627DAB148B1692F0674121')
    before_rapid_smoke=dict(current,bytes=50273,
        sha256='E7B433F30BCAEF2CF388187FACCA0E3A428A05AB74CA0A450004709CD08241AF')
    before_round_replacement=dict(current,bytes=51634,
        sha256='844C982FDB2F851F8BC3357BC3BB3E0084FA44E82D01A6A00EFCD6CF045B2835')
    before_clipped_ak_deploy=dict(current,bytes=54845,
        sha256='F8994EC70460FDAB33107B1F3722BD358CD641F691BCDCFE6FDAF0E581650FEF')
    before_clipped_awp_scope=dict(current,bytes=57795,
        sha256='70B83F918E82FCD7FAA8923B109624CC1591A2C4874E80E8009D60A37EC394C9')
    before_owned_switches=dict(current,bytes=59232,
        sha256='1C2D28B7B996FED399EBB8FF5A720FC17FE406949F80F0A4B341240B3B48E755')
    before_detached_equipment=dict(current,bytes=60331,
        sha256='EB2711050EBD91204D4D2E0958287D0339D8375A32C1FDFAC20A4C83E1DC91A4')
    before_cross_slot_gun_drops=dict(current,bytes=61756,
        sha256='15D1F0A8A73ADB0927FA3D6B0BC59B28D841867F0254F7C4A39F112FF41A7619')
    before_elite_draw=dict(current,bytes=62453,
        sha256='AEED0FF6E4B33C8B84C665AFB85089DEA4EE3F5097DD5562F86BB37F468338A4')
    before_action_returns=dict(current,bytes=63064,
        sha256='500264D90D6347841CBCDFE2542D83B2C0DC5D2ACC9BB5263FE1612F681831C3')
    before_deleted_grenades=dict(current,bytes=63879,
        sha256='C78CC0ECA36418347EE5F6D8D26FFA025DF03345EF762788D256D36EBE068FA6')
    before_clipped_knife=dict(current,bytes=64582,
        sha256='0346BC7B8B76FE5F4457257C9C07C0B9F6659C595755ED29D471BE9D766A99F2')
    before_deleted_idle=dict(current,bytes=66730,
        sha256='B46B6B203BA710C75D257EF1B63EF6C81543FD633595B43DD9CB46C5B8968760')
    before_reload_drops=dict(current,bytes=67436,
        sha256='901E46C3CB460BE42A45A9AEF50C15386ECA330A1DDB0BD7B434CFF756C82706')
    before_knife_c4=dict(current,bytes=68118,
        sha256='859D92CBC5777F9C7D315411434E981287BAA03652989989937AE02C7BA3EA62')
    before_draw_drops=dict(current,bytes=68735,
        sha256='4F02B8D0E286DB16432675724641E3F419BF98E7CE3C4653727BD28BD41A2A9C')
    before_deleted_draw=dict(current,bytes=69806,
        sha256='BB542BEE880FB2FB590A8655EE62F4D7C74D1B746B51487DCA502CDA004346C1')
    before_grenade_cancel_and_round_draw=dict(current,bytes=69982,
        sha256='5578830285B9B04A5CCAEE42523B7E7B41AB066FF63716B12FB769EAA2DD0566')
    before_fire_idle_c4=dict(current,bytes=71268,
        sha256='AFE489FA21F1311D906396208D694190291BA5DC81AE6D4C935B79E364EA6F1A')
    before_owned_c4_exit=dict(current,bytes=72213,
        sha256='C3A0FEF2A939274E8B9CF2CF0124755CABFFEFF4E55B767FA24D931EFEB264DB')
    before_freeze_m9=dict(current,bytes=73189,
        sha256='C305570058949E47C82AA921C9BAF58E0C4643980B1D6E4AC3051FEF70703704')
    before_map_routing=dict(current,bytes=73955,
        sha256='3B0FDEBF26FB6E1A700AB9D8FEEC76EC26A8C8D838E9E566E03D5F22AB11CF63')
    before_opening_equips=dict(current,bytes=74109,
        sha256='D6EA68E09CD3B55DB6CA2292E0E968DED8CB6F2DEB91908FEA7E547F84F437DF')
    before_hand_switches=dict(current,bytes=75007,
        sha256='BE996C6CCB612AAFB8E425A7A7BAB381794A9868142A0EA9AB1922696C365504')
    before_knife_drops=dict(current,bytes=76038,
        sha256='B973630F4E3DFA93735402405FC3B8A5244682FCBE104305A4634A7BFBCC47CE')
    before_legacy_rebind=dict(current,bytes=76202,
        sha256='DE442752EE0B19B756BA3579B5A000E00ABCC2FB71D516A96600DEE75520E30D')
    before_calibration_rebind=dict(current,bytes=77296,
        sha256='4E0D77E7C95053C6AAECE67051BE6E5A9A3A974CEB294ED162B3F93C0E74564D')
    before_clock_reference=dict(current,bytes=77820,
        sha256='B30C6B19BD4DF660EA756C607C287228DD090E1DE10DD526E632F0F05C74F5CB')
    before_clipped_knife_deploy=dict(current,bytes=79637,
        sha256='935F372945523BBA16B733DEC99C86975C456277D0D86288E4EA9ABF501FBA69')
    before_stock_ssg08_reload=dict(current,bytes=81778,
        sha256='A6162013F73E87554612EC518A3B80BCBE2E133BD0EBCE2D324118FCB7B06608')
    before_stock_ssg08_round=dict(current,bytes=83989,
        sha256='27256AF1E3CCCD75BD136B8D5F1098BDF19C0CEAD26A935D9073F0F42DCE160C')
    before_idle_he_c4=dict(current,bytes=85625,
        sha256='7BA8BDE9045319BD69AF64D24CC1E5CBB9C3D8DB49DDFB4B0552659014339B09')
    before_t_smoke_return=dict(current,bytes=86721,
        sha256='0A2C47F55B11DC6E3C136D2A6624BEE4EB1387A41911C1EB548B9F7D6E32B2FB')
    before_flash_throw_he=dict(current,bytes=86989,
        sha256='B0C1B852DD3DE780451AA5533022E871192B2B60B937CCD6E7FC212FC934791F')
    return ref in (current,before_flash_throw_he,before_t_smoke_return,before_idle_he_c4,before_stock_ssg08_round,before_stock_ssg08_reload,before_clipped_knife_deploy,before_clock_reference,before_calibration_rebind,before_legacy_rebind,before_knife_drops,before_hand_switches,before_opening_equips,before_map_routing,before_ssg08,before_economy_opening,before_armored_contacts,
                   before_proof_driven_contacts,before_primary_attacks,before_legacy_knife_clocks,
                   before_glock_timing,before_draw_reload,before_shared_draw_reload,before_aug_scope,
                   before_burst_redraw,before_ak_drop_he_reload,before_knife_contacts,before_knife_idle_switches,
                   before_deagle_reload,before_awp_scope_return,before_rapid_smoke,before_round_replacement,
                   before_clipped_ak_deploy,before_clipped_awp_scope,before_owned_switches,before_detached_equipment,
                   before_cross_slot_gun_drops,before_elite_draw,before_action_returns,before_deleted_grenades,
                   before_clipped_knife,before_deleted_idle,before_reload_drops,before_knife_c4,before_draw_drops,
                   before_deleted_draw,before_grenade_cancel_and_round_draw,before_fire_idle_c4,before_owned_c4_exit,
                   before_freeze_m9)


def append_span(spans,tick,status,reason):
    if spans and spans[-1]['end']+1==tick and (spans[-1]['status'],spans[-1]['reason'])==(status,reason):
        spans[-1]['end']=tick
    else:spans.append(dict(start=tick,end=tick,status=status,reason=reason))


def feature_gap(pawn,weapon,*,allow_scope=False,allow_burst=False):
    if pawn.get('m_bIsScoped')and not allow_scope:return 'scope'
    if pawn.get('m_bIsLookingAtWeapon') or pawn.get('m_bIsHoldingLookAtWeapon'):return 'inspect'
    if weapon.get('m_bBurstMode') and not allow_burst:return 'burst_mode'
    return None


def observed_burst_redraw(previous, state, hold, tick, observed):
    """Admit the measured full-magazine Glock redraw from AK-47 or AWP."""
    if (previous is None or tick != hold['start'] or not hold['draw_intent_observed']
            or tick not in observed or tick - 1 not in observed or state['handle'] == previous['handle']):
        return False
    outgoing = previous['weapon'] or {}
    weapon = state['weapon']
    ammo = weapon.get('m_iClip1')
    return (outgoing.get('m_iItemDefinitionIndex') in (7, 9)
            and weapon.get('m_bBurstMode') is True and type(ammo) is int and ammo == 20
            and weapon.get('m_bInReload') is False)


def unchanged_inactive_he(previous, current):
    return (previous == current and current.get('m_iItemDefinitionIndex') == 44
            and current.get('m_bPinPulled') is False and current.get('m_bInReload') is False
            and current.get('m_bRedraw') is False and current.get('m_fThrowTime') == 0)


def error_code(error):
    message=str(error)
    for needle,code in (('Knife action','knife_action'),('clip variant','clip_variant'),
        ('Economy knife attack','knife_attack_evidence'),
        ('Knife idle-breaker','knife_idle_breaker'),
        ('Outgoing grenade','outgoing_grenade_phase'),('Grenade','grenade_clock'),
        ('Outgoing gun action/draw','outgoing_gun_phase'),('Outgoing knife','outgoing_knife_phase'),
        ('same-graph','same_graph_switch'),('unresolved','graph_selection'),('Unresolved','graph_selection'),
        ('different qualified clock family','weapon_family'),('Reload interrupts','reload_interrupt'),
        ('reloading','opening_reload'),('cooldown','opening_transient'),('Looping idle','opening_loop_phase'),
        ('static idle','opening_loop_phase'),('not an observed','opening_state')):
        if needle in message:return code
    return 'clock_template'


def body_action_snapshot(row,status,reason,*,seed,weapon,kind,handle):
    """Expose a proved incoming phase without admitting an outgoing graft gap."""
    partial=(status=='gap'and reason=='unknown_outgoing_context'and seed=='draw'and row is not None)
    known=row is not None and (status=='built_pending_native'or partial)
    return dict(current_phase_available=known,weapon=weapon if known else None,kind=kind if known else None,
                phase=row['phase']if known else None,handle=handle if known else None,
                complete_weapon_recipe_available=status=='built_pending_native',
                outgoing_unqualified=partial,source_status=status,source_gap_reason=reason)


def main(argv=None, *, checked_legacy_trace=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for key in ('signals','resource-bank','exporter','vrf-library','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--only-pawn',type=int,help='Construct one explicitly selected source pawn')
    p.add_argument('--emit-body-action-intents',action='store_true',help='Separately export known current phases, retaining all outgoing graft gaps')
    p.add_argument('--ssg08-bindings',type=Path,help='Bind the verified legacy SSG 08 graph to exact holds')
    p.add_argument('--legacy-clock-reference',type=Path,
                   help='Reuse the verified clock calibration from a complete 14055/10231 Nuke trace')
    p.add_argument('--economy-opening-evidence',type=Path,help='Use measured economy knife opening clocks for a candidate')
    p.add_argument('--armored-knife-contact-evidence',type=Path,nargs='+',metavar='PROOF',
                   help='Use armored secondary clocks with reproducible native measurements')
    p.add_argument('--primary-knife-attack-evidence',type=Path,nargs='+',metavar='PROOF',
                   help='Use native-verified primary attacks and legacy knife contacts')
    args=p.parse_args(argv);fresh_directory(args.out)
    signals_ref,signals=io.document(args.signals,maximum=SOURCE_TIMING_JSON_LIMIT)
    _,intents=io.document(signals['intents']['path'],maximum=SOURCE_TIMING_JSON_LIMIT)
    io.require(signals['schema']=='legacy-timing-signals.v1' and signals['sparse_roundtrip_exact']
        and signals['controller_conflict_count']==0 and pin_demo(signals['source']['path'])==signals['source']
        and io.pin(signals['intents']['path'])==signals['intents'],'Unchanged complete original signal binding required')
    reconcile_primary = (pre_ag2_protocol(read_header(Path(signals['source']['path'])))
                         and signals['interval'] == 1/64)
    clock_ref = None
    calibration_source = signals['source']
    if args.legacy_clock_reference:
        from .build_legacy_timing_timeline_pilot_v1 import clock_source_matches

        io.require(checked_legacy_trace is None and reconcile_primary
                   and recorded_map(read_header(Path(calibration_source['path']))) == 'de_nuke',
                   'A 64 Hz pre-AG2 Nuke source is required for independent calibration reuse')
        clock_ref, checked_legacy_trace = io.document(args.legacy_clock_reference)
        calibration_source = checked_legacy_trace['source']
        io.require(trace_producer_matches(checked_legacy_trace['producer'])
                   and pin_demo(calibration_source['path']) == calibration_source
                   and legacy_knife_clock.qualified_source(calibration_source['path'])
                   and recorded_map(read_header(Path(calibration_source['path']))) == 'de_nuke'
                   and all(clock_source_matches(ref) for ref in checked_legacy_trace['clock_sources']),
                   'Independent calibration requires an unchanged, reviewed 14055/10231 Nuke trace')
    legacy_primary_adjustments = []
    bank_type=ResourceBank
    sequence_type=SourceWeaponTimingSequence
    ssg08_ref=None
    if args.ssg08_bindings:
        from .legacy_ssg08_timing_policy_v1 import LegacySSG08Bank,LegacySSG08Sequence
        bank_type,sequence_type=LegacySSG08Bank,LegacySSG08Sequence
    bank=bank_type(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    if args.ssg08_bindings:
        ssg08_ref=bank.bind_ssg08(args.ssg08_bindings,signals_ref,signals['source'])
    legacy_rebind = None
    legacy_viewmodel_supported = reconcile_primary and legacy_glock.supports(bank,signals['interval'])
    if reconcile_primary and not legacy_viewmodel_supported and checked_legacy_trace:
        from .timing_asset_binding_v1 import rebind_legacy_viewmodel
        legacy_rebind = rebind_legacy_viewmodel(checked_legacy_trace, calibration_source, bank, signals['interval'])
        bank.legacy_timing_binding = legacy_rebind
        legacy_viewmodel_supported = True
    ssg08_reload_supported = (legacy_viewmodel_supported and ssg08_ref is not None
                              and stock_ssg08_reload.supported(bank, driver_profile()['client']))
    armored_refs, armored_profiles, armored_contacts = [], {}, []
    if args.armored_knife_contact_evidence:
        from .armored_knife_contact_policy_v1 import contact_intent
        from .armored_knife_contact_policy_v2 import armored_sequence_type, measured_contacts
        from .upgrade_weapon_timing_v1 import source_identity
        io.require(source_identity(Path(signals['source']['path'])) == signals['source'] and signals['interval'] == 1/64,
                   'Original 64 Hz legacy demo required for measured armored contacts')
        armored_refs, armored_profiles = measured_contacts(args.armored_knife_contact_evidence,bank,
                                                           asset_binding=legacy_rebind)
        sequence_type = armored_sequence_type(sequence_type)
    primary_refs, primary_profiles, primary_attacks = [], {}, []
    contact_refs = []
    if args.primary_knife_attack_evidence:
        from .primary_knife_attack_policy_v1 import measured_primary_attacks, primary_sequence_type
        from .upgrade_weapon_timing_v1 import source_identity
        io.require(source_identity(Path(signals['source']['path'])) == signals['source'] and signals['interval'] == 1/64,
                   'Original 64 Hz legacy demo required for measured primary attacks')
        primary_paths, contact_paths = [], []
        for path in args.primary_knife_attack_evidence:
            _, evidence = io.document(path)
            (contact_paths if evidence.get('schema') == knife_contacts.SCHEMA else primary_paths).append(path)
        if primary_paths:
            primary_refs, primary_profiles = measured_primary_attacks(primary_paths,bank,asset_binding=legacy_rebind)
        if contact_paths:
            io.require(reconcile_primary, 'Native contact profiles require a 64 Hz pre-AG2 source')
            contact_refs, contact_profiles = knife_contacts.measured_contacts(contact_paths,bank,
                                                                            asset_binding=legacy_rebind)
            io.require(not primary_profiles.keys() & contact_profiles.keys(), 'Duplicate knife attack evidence')
            primary_profiles.update(contact_profiles)
        sequence_type = primary_sequence_type(sequence_type)
    glock_subshots = []
    glock_burst_redraws = []
    draw_reloads = []
    aug_scope_edges = []
    awp_return_scope_edges = []
    ak_draw_drops = []
    he_reload_noops = []
    rapid_smoke_releases = []
    knife_idle_switches = []
    flash_cancel_switches = []
    flash_throw_he_switches = []
    detached_equipment_switches = []
    cross_slot_gun_drops = []
    elite_draw_switches = []
    action_return_switches = []
    deleted_grenade_switches = []
    deleted_idle_switches = []
    reload_drop_switches = []
    knife_c4_switches = []
    grenade_cancel_switches = []
    fire_idle_drop_switches = []
    owned_c4_equip_switches = []
    owned_c4_exit_switches = []
    idle_he_supported = legacy_viewmodel_supported and driver_profile()['client']['sha256'] == idle_he_c4.CLIENT
    flash_throw_he_supported = (legacy_viewmodel_supported and
                                 driver_profile()['client']['sha256'] == owned_switch.FLASH_THROW_HE_CLIENT)
    if legacy_viewmodel_supported:
        sequence_type = legacy_glock.glock_sequence_type(sequence_type)
        sequence_type = aug_timing.aug_sequence_type(sequence_type)
        sequence_type = cross_slot_gun_drop.cross_slot_gun_drop_sequence_type(sequence_type)
        sequence_type = ak_draw_drop.ak_draw_drop_sequence_type(sequence_type)
        sequence_type = knife_idle_switch.knife_idle_switch_sequence_type(sequence_type,
            t_smoke_return=driver_profile()['client']['sha256'] == knife_idle_switch.T_SMOKE_RETURN_CLIENT)
        sequence_type = owned_switch.owned_switch_sequence_type(sequence_type)
        sequence_type = detached_equipment.detached_equipment_sequence_type(sequence_type)
        sequence_type = elite_draw.elite_draw_sequence_type(sequence_type)
        sequence_type = action_return_switch.action_return_sequence_type(sequence_type)
        sequence_type = deleted_grenade_switch.deleted_grenade_switch_sequence_type(sequence_type)
        sequence_type = deleted_idle_switch.deleted_idle_switch_sequence_type(sequence_type)
        sequence_type = reload_drop_switch.reload_drop_switch_sequence_type(sequence_type)
        sequence_type = knife_c4_switch.knife_c4_switch_sequence_type(sequence_type)
        sequence_type = grenade_cancel_switch.grenade_cancel_sequence_type(sequence_type)
        if idle_he_supported:
            sequence_type = idle_he_c4.sequence_type(sequence_type)
    action_data=WeaponActionData(bank)
    classes,_=class_and_packet_index(signals['source']['path']);pawn_class=classes['CCSPlayerPawn']
    deletion_tools=Toolset()
    deletion_raw=subprocess.check_output([str(deletion_tools.tool('inspect-entity-events')),signals['source']['path']],timeout=120)
    io.require(len(deletion_raw)<=32*1024**2,'Bounded original lifetime evidence required')
    original_lifetimes=json.loads(deletion_raw);deletion_proofs=[]
    loaded=[];items=set()
    for entry in signals['actors']:
        ref,actor=io.document(entry['signals']['path'],maximum=SOURCE_TIMING_JSON_LIMIT)
        io.require(ref==entry['signals'],'Original actor signals changed')
        loaded.append((entry,actor))
        for row in actor['changes']:
            if row.get('weapon',{}):
                item=row['weapon'].get('m_iItemDefinitionIndex')
                if item:items.add(item)
    if args.only_pawn is not None:
        io.require(any(entry['actor']['pawn']==args.only_pawn for entry,_ in loaded),'Selected source pawn is absent')
    catalog=item_models(sorted(items));names={r['item_def_index']:r['name'] for r in catalog['items']}
    all_actions=collections.defaultdict(list)
    for action in intents['actions']:all_actions[action['pawn_wire'],action['tick']].append(action)
    damage={}
    events=source_weapon_events.read_events(Path(signals['source']['path']))
    round_pickups=round_replacement.round_pickups(events,intents['roster']) if legacy_viewmodel_supported else {}
    freeze_releases={e['tick'] for e in events if e['name']=='round_freeze_end'} if reconcile_primary else set()
    bomb_drops=detached_equipment.c4_drop_events(events) if legacy_viewmodel_supported else set()
    lifetimes_by_entity=collections.defaultdict(list)
    for event in original_lifetimes:
        lifetimes_by_entity[event['entity']].append(event)
    round_replacements=[]
    clipped_ak_deploys=[]
    clipped_knife_attacks=[]
    clipped_knife_deploys=[]
    stock_ssg08_reload_edges=[]
    stock_ssg08_round_carries=[]
    clipped_awp_scopes=[]
    spawn_profile_ref, spawn_profile = opening_profile(bank) if 0 in signals['checkpoints'] or args.economy_opening_evidence else (None,None)
    economy_ref = None
    spawn_items = {int(item) for item in spawn_profile['items']} if spawn_profile else set()
    if args.economy_opening_evidence:
        from .economy_knife_opening_policy_v1 import measured_items
        from .upgrade_weapon_timing_v1 import source_identity
        io.require(spawn_profile and source_identity(Path(signals['source']['path'])) == signals['source'],
                   'Original compatible legacy demo and installed spawn profile required')
        economy_ref, economy_items = measured_items(args.economy_opening_evidence,bank,spawn_profile_ref,spawn_profile,
                                                    asset_binding=legacy_rebind)
        spawn_items.update(economy_items)
    spawn_anchors = source_spawns(events,signals,intents,spawn_items)
    spawn_seeds = []
    equip_anchors = observed_opening_equips(events,signals,intents) if legacy_viewmodel_supported else {}
    equip_seeds = []
    hand_redraws = []
    reload_ref, reload_profile = io.document(Path(__file__).with_name('profiles')/'legacy_reload_locks_14055.json')
    io.require((reload_profile['schema'],reload_profile['protocol'],reload_profile['header'],reload_profile['interval'])
        == ('source-reload-locks.14055.10231.v1',14055,10231,signals['interval']),
        'An exact legacy reload lock profile is required')
    legacy_reload_starts = []
    observed=set(signals['observed_ticks']);first,last=min(observed),max(observed)
    for event in events:
        if event['name']!='player_hurt' or 'knife' not in event['keys'].get('weapon',''):continue
        if event['tick']<first:continue
        raw_attacker=event['keys'].get('attacker_pawn')
        if type(raw_attacker) is not int or (raw_attacker&0xffffffff)==0xffffffff:continue
        pawn=event_projection(raw_attacker)
        candidates=[a for a in intents['roster'] if a['pawn']==pawn['index15']
            and a['pawn_wire']>>14&1023==pawn['serial_low10']]
        io.require(len(candidates)==1,'Knife damage attacker is not source-bound')
        key=(candidates[0]['pawn_wire'],event['tick'])
        io.require(key not in damage,'Multiple knife contacts need explicit source ordering')
        damage[key]=(event['keys']['dmg_health'],event['keys'].get('dmg_armor'))
    holds=collections.defaultdict(list)
    for hold in intents['hold_intervals']:holds[hold['pawn_wire']].append(hold)
    args.out.mkdir();totals=collections.Counter();reasons=collections.Counter();examples={};outputs=[]
    ready_cache={};kind_cache={};scope_cache={};scope_profile_ref=None
    clip_opening=(legacy_viewmodel_supported and first==1 and first in signals['checkpoints']
                  and 0 not in signals['checkpoints'])
    def scope_allowed(weapon):
        nonlocal scope_profile_ref
        if weapon is None:return False
        if weapon not in scope_cache:
            try:
                if kind_of(weapon)[0]!='gun':
                    scope_cache[weapon]=False
                    return False
                data=action_data.get(weapon)
                if data.get('m_nZoomLevels',0)<=0:scope_cache[weapon]=False
                elif legacy_viewmodel_supported and weapon == aug_timing.WEAPON:
                    scope_cache[weapon]=True
                    scope_profile_ref,_=calibrated_scope_profile()
                else:
                    _,graph,clips=bank.weapon(weapon)
                    scope_cache[weapon]=compatible_scope_clock(graph,weapon,data,clips)
                    if scope_cache[weapon]:scope_profile_ref,_=calibrated_scope_profile()
            except (ValueError,KeyError):
                scope_cache[weapon]=False
        return scope_cache[weapon]
    def kind_of(weapon):
        if weapon not in kind_cache:
            try:kind_cache[weapon]=(sequence_type.weapon_kind(bank,weapon),None)
            except ValueError as error:kind_cache[weapon]=(None,(error_code(error),str(error)))
        return kind_cache[weapon]
    def ready(weapon,state,wire,tick):
        if weapon not in ready_cache:
            root,graph,clips=bank.weapon(weapon)
            _,idle=select_action_clip(graph,clips,'actions/Actions/SM/Idle')
            ready_cache[weapon]=dict(max_shoot_duration=transient_bounds(graph,clips,'actions/Attack'),
                max_draw_duration=transient_bounds(graph,clips,'actions/Actions/SM/Deploying'),
                return_duration=return_bound(graph),idle_duration=idle['m_flDuration'])
        opening=dict(pawn_state=state['pawn'],weapon=dict(handle=state['handle'],fields=state['weapon'],
            ownership_verified=True,full_generation_verified=True))
        return ready_gun_seed(opening,server_tick=signals['origin']+tick,interval=signals['interval'],
            allow_scope=scope_allowed(weapon),**ready_cache[weapon])
    if clip_opening:
        sequence_type = clipped_knife_deploy.with_clipped_knife_draw(sequence_type)
    for entry,actor_data in loaded:
        actor=entry['actor'];wire=actor['pawn_wire'];identity=(actor['pawn'],pawn_class,wire>>14)
        if args.only_pawn is not None and actor['pawn']!=args.only_pawn:continue
        changes={r['tick']:r for r in actor_data['changes']};knife_actions=[]
        actor_first=entry.get('first_tick',actor.get('first_tick',holds[wire][0]['start']))
        actor_last=entry.get('last_tick',actor.get('last_tick',holds[wire][-1]['end']))
        s_idx=bisect.bisect_left(signals['observed_ticks'],actor_first)
        e_idx=bisect.bisect_right(signals['observed_ticks'],actor_last)
        actor_observed=signals['observed_ticks'][s_idx:e_idx]
        stream=iter(expand_signals(actor_data['changes'],actor_observed))
        next_observed=next(stream);state=None;previous=None;sequence=None;hold_at=0
        spans=[];records=[];last_record=None;timestamps={};digest=hashlib.sha256();counts=collections.Counter()
        lost_handle=loss_reason=None
        pending_round=None
        opening_deploy=None
        opening_knife=None
        burst = legacy_glock.BurstInputs() if legacy_viewmodel_supported else None
        body_actions=[];last_body_action=None;body_counts=collections.Counter()
        def new_sequence():
            options = dict(armored_profiles=armored_profiles) if armored_profiles else {}
            if primary_profiles:
                options['primary_profiles'] = primary_profiles
            return sequence_type(bank,pawn_index=actor['pawn'],class_id=pawn_class,serial=wire>>14,
                interval=signals['interval'],action_scale=1,empty_overlay_tracks=True,**options)
        for tick in range(actor_first,actor_last+1):
            first_round_draw,pending_round=pending_round,None
            round_spawn=None
            retained_spawn=None
            round_unqualified=False
            opening_timestamp=None
            hand_redraw=False
            clipped_scope=None
            burst_timestamp = None
            burst_redraw = False
            draw_reload_timestamp = None
            rapid_smoke_timestamp = None
            while next_observed and next_observed['tick']<tick:
                state=next_observed;next_observed=next(stream,None)
            if next_observed and next_observed['tick']==tick:
                state=next_observed;next_observed=next(stream,None)
            while hold_at+1<len(holds[wire]) and holds[wire][hold_at]['end']<tick:hold_at+=1
            hold=holds[wire][hold_at];pawn,fields=state['pawn'],state['weapon']
            status=role(state['handle'],pawn,fields,wire);reason=None;row=None;seed=None;spawn_seed=None
            if status=='dead_no_weapon':
                sequence=None;opening_deploy=None;opening_knife=None;status='not_required_dead'
            elif status!='live_owned':sequence=None;opening_deploy=None;opening_knife=None;reason='source_'+status;status='gap'
            else:
                weapon=names.get(fields.get('m_iItemDefinitionIndex'))
                use_legacy_ssg08=ssg08_ref is not None and weapon=='weapon_ssg08'
                use_stock_ssg08_reload = ssg08_reload_supported and use_legacy_ssg08
                use_aug=legacy_viewmodel_supported and weapon == aug_timing.WEAPON
                actions=all_actions.get((wire,tick),[]);action=None;scope_input=False;placement=False;armored_item=None
                primary_attack=None
                aug_scoped=None
                matches=[a for a in actions if a['weapon']['handle']==state['handle']]
                if len(matches)>1:reason='same_tick_actions'
                elif matches:
                    action={'weapon_fire':'fire','weapon_reload':'reload'}.get(matches[0]['kind'])
                    if matches[0]['kind']=='weapon_zoom'and not scope_allowed(weapon):reason='scope'
                continuing_glock = (legacy_viewmodel_supported and weapon == legacy_glock.WEAPON
                    and sequence is not None and sequence.handle == state['handle']
                    and isinstance(sequence.clock, legacy_glock.GlockTimingClock)
                    and previous is not None and previous['handle'] == state['handle'])
                if legacy_viewmodel_supported and weapon == legacy_glock.WEAPON and fields.get('m_bBurstMode') and not matches:
                    burst_redraw = observed_burst_redraw(previous, state, hold, tick, observed)
                if continuing_glock and not reason and (burst.pending is not None
                        or fields.get('m_bBurstMode') or (previous['weapon'] or {}).get('m_bBurstMode')):
                    try:
                        action, burst_timestamp = burst.advance(previous['weapon'],fields,action=action,
                            phase=sequence.clock.phase,packet=tick in observed,previous_packet=tick-1 in observed,
                            server_tick=signals['origin']+tick,interval=signals['interval'])
                    except (ValueError, KeyError) as error:
                        reason='burst_source_intent';examples.setdefault(reason,str(error))
                elif burst is not None:
                    burst.pending = None
                if not reason:reason=feature_gap(pawn,fields,allow_scope=scope_allowed(weapon)if weapon else False,
                    allow_burst=continuing_glock or burst_redraw)
                if use_legacy_ssg08 and not bank.admits(hold):reason='graph_selection'
                if weapon is None:reason='item_identity'
                kind=None
                if not reason:
                    kind,kind_error=kind_of(weapon)
                    if kind_error:
                        reason,message=kind_error;examples.setdefault(reason,message)
                if use_aug and not reason:
                    try:
                        aug_scoped=aug_timing.scope_mode(pawn,fields)
                    except ValueError as error:
                        reason='scope_source_intent';examples.setdefault(reason,str(error))
                if not reason and kind=='knife' and tick==first and wire in spawn_anchors:
                    spawn_seed=legacy_spawn_seed(spawn_anchors[wire],state,pawn=wire,origin=signals['origin'],
                        interval=signals['interval'],draw_delay=spawn_profile['first_evaluated_tick_after_spawn'])
                opening_draw = spawn_seed
                if (not reason and kind=='knife' and tick==first and wire in equip_anchors and not matches
                        and state['handle']==equip_anchors[wire]['handle']
                        and fields.get('m_iItemDefinitionIndex')==equip_anchors[wire]['item']
                        and deploy_deadline(fields,signals['interval'])==signals['origin']+64):
                    opening_draw = equip_anchors[wire]
                changed=previous is not None and previous['handle']!=state['handle']
                if not reason and previous and previous['handle']==state['handle']:
                    old_fields=previous['weapon'] or {}
                    if (old_fields.get('m_bSilencerOn')!=fields.get('m_bSilencerOn')):reason='silencer_switch'
                    if old_fields.get('m_bInReload') is False and fields.get('m_bInReload') is True:
                        if action not in (None,'reload'):reason='same_tick_actions'
                        else:action='reload'
                    if (use_stock_ssg08_reload and not reason and not matches and action is None
                            and tick in observed and tick - 1 in observed):
                        retained_spawn = stock_ssg08_round.qualified_carry(
                            sequence, previous, state, tick=tick, server_tick=signals['origin']+tick,
                            wire=wire, interval=signals['interval'], pickups=round_pickups.get((wire,tick)))
                    if kind=='gun'and tick in observed and scope_allowed(weapon) and retained_spawn is None:
                        try:
                            scope_input=scope_change(old_fields,fields,previous['pawn'],pawn,action=action)
                            if use_legacy_ssg08 and scope_input!=any(r['kind']=='weapon_zoom' for r in matches):
                                raise ValueError('Legacy SSG 08 scope requires its exact accepted source event')
                        except(ValueError,KeyError)as error:
                            reason='scope_source_intent';examples.setdefault(reason,str(error))
                    if (legacy_viewmodel_supported and kind=='knife' and tick in observed and tick-1 in observed
                            and action in (None,'fire') and not damage.get((wire,tick))):
                        hand_redraw=hand_switch_redraw(previous,state,pawn=wire,server_tick=signals['origin']+tick,
                            interval=signals['interval'],primary_fire=action=='fire')
                    if hand_redraw:
                        hand_redraws.append(dict(tick=tick,pawn=wire,handle=state['handle'],primary_fire=action=='fire'))
                        sequence=new_sequence()
                        opening_knife=None
                        action=None
                        seed='draw'
                    elif kind=='knife' and tick in observed:
                        try:
                            if action not in (None,'fire'):raise ValueError('Knife action is not an accepted attack')
                            contact=damage.get((wire,tick))
                            classifier_fields, clock_adjustment = (fields, None)
                            if reconcile_primary and action == 'fire':
                                classifier_fields, clock_adjustment = legacy_knife_clock.reconciled_primary_fields(
                                    fields, interval=signals['interval'])
                                if (clock_adjustment is None and contact is None and tick - 1 in freeze_releases
                                        and tick - 1 in observed and (508,'primary_miss',None) in primary_profiles):
                                    classifier_fields, clock_adjustment = legacy_knife_clock.reconciled_freeze_m9_fields(
                                        old_fields, fields, server_tick=signals['origin']+tick, interval=signals['interval'])
                            knife_args = dict(primary_fire=action=='fire', server_tick=signals['origin']+tick,
                                              interval=signals['interval'])
                            measured_primary = knife_contacts.measured_armored_primary(
                                primary_profiles,old_fields,classifier_fields,contact,**knife_args)
                            if measured_primary:
                                action=measured_primary
                            elif armored_profiles:
                                action,armored_item=contact_intent(old_fields,classifier_fields,damage=contact,
                                    profiles=armored_profiles,**knife_args)
                            else:
                                action=knife_intent(old_fields,classifier_fields,
                                    damage=contact[0] if contact else None,**knife_args)
                            if action:knife_actions.append(dict(tick=tick,handle=state['handle'],
                                item=fields['m_iItemDefinitionIndex'],intent=action))
                            if clock_adjustment is not None:
                                legacy_primary_adjustments.append(dict(pawn=wire,tick=tick,handle=state['handle'],
                                    item=fields['m_iItemDefinitionIndex'],intent=action,damage=contact,**clock_adjustment))
                            key = (fields['m_iItemDefinitionIndex'], action, contact)
                            if key in primary_profiles:
                                primary_attack = key
                        except (ValueError,KeyError) as error:
                            reason='knife_source_intent';examples.setdefault(reason,str(error))
                    if kind=='grenade' and tick in observed:
                        try:
                            if (legacy_viewmodel_supported and action == 'reload' and tick - 1 in observed
                                    and sequence is not None and sequence.kind == 'grenade'
                                    and sequence.clock.mode == 'draw' and unchanged_inactive_he(old_fields, fields)):
                                action = None
                                he_reload_noops.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle']))
                            if action not in (None,'fire'):raise ValueError('Unexpected grenade action event')
                            action=grenade_intent(old_fields,fields)
                        except (ValueError,KeyError) as error:
                            reason='grenade_source_intent';examples.setdefault(reason,str(error))
                    if kind=='c4' and tick in observed:
                        try:
                            if action is not None:raise ValueError('Unexpected source C4 action event')
                            action=c4_intent(old_fields,fields)
                            placement=c4_placement_edge(old_fields,fields)
                        except (ValueError,KeyError) as error:
                            reason='c4_source_intent';examples.setdefault(reason,str(error))
                scope_args=dict(scope_input=scope_input) if use_legacy_ssg08 else {}
                if use_aug:
                    scope_args=dict(aug_scoped=aug_scoped,aug_scope_input=scope_input)
                knife_start=None
                if (not reason and clip_opening and tick==first and weapon==clipped_knife_attack.WEAPON
                        and not (action or scope_input or placement)
                        and fields.get('m_hOwnerEntity')==fields.get('m_hParent')==wire):
                    knife_start=clipped_knife_attack.secondary_miss_start(fields,server_tick=signals['origin']+tick)
                knife_deploy_start = None
                if (not reason and clip_opening and tick == first and weapon == clipped_knife_deploy.WEAPON
                        and not matches and not (action or scope_input or placement) and hold['start'] == tick
                        and hold['begin_kind'] == 'opening_state' and not hold['draw_intent_observed']
                        and hold['handle'] == state['handle'] and hold['weapon_generation']
                        and hold['weapon_generation']['checkpoint'] and hold['weapon_generation']['tick'] == tick):
                    knife_deploy_start = clipped_knife_deploy.deploy_start(state, pawn_wire=wire,
                        server_tick=signals['origin']+tick, interval=signals['interval'])
                if opening_knife is not None and (changed or action is not None):
                    opening_knife=None
                if reason:sequence=None;opening_deploy=None;opening_knife=None;status='gap'
                elif sequence is None and kind in ('knife','grenade','c4') and not (
                    opening_knife is not None or knife_start is not None or knife_deploy_start is not None or opening_draw
                    or tick==hold['start'] and hold['draw_intent_observed'] or action in INTENT_STATES
                    and previous is not None and previous['handle']==state['handle'] or action=='grenade_charge'
                    and previous is not None and previous['handle']==state['handle']):
                    reason=loss_reason if lost_handle==state['handle'] else 'opening_'+kind+'_phase'
                    status='gap'
                else:
                    departure=changes.get(tick,{}).get('outgoing')
                    disposition='owned'
                    if departure:
                        disposition={'owned':'owned','detached':'dropped_outgoing'}.get(departure['role'],departure['role'])
                    try:
                        server_tick=signals['origin']+tick
                        if knife_start is not None:
                            opening_knife=clipped_knife_attack.OpeningKnifeAttack(new_sequence(),identity=identity,
                                accepted=knife_start,first_server_tick=server_tick,state=state)
                            clipped_knife_attacks.append(dict(pawn=actor['pawn'],handle=state['handle'],
                                first_observed=tick,accepted_server_tick=knife_start,
                                first_evaluation_tick=opening_knife.first_evaluation_tick,
                                timestamp=opening_knife.timestamp,intent=clipped_knife_attack.INTENT))
                        if (clip_opening and tick==first and weapon==clipped_ak_deploy.WEAPON
                                and not (action or scope_input or placement)):
                            start=clipped_ak_deploy.deploy_start(state,pawn_wire=wire,server_tick=server_tick,
                                                                    interval=signals['interval'])
                            if start is not None:
                                opening_deploy=clipped_ak_deploy.OpeningDeploy(new_sequence(),identity=identity,
                                    start=start,first_server_tick=server_tick,state=state)
                        if disposition=='deleted_predecessor':
                            io.require(departure['field_tick']==tick-1,'Dense previous source snapshot required for deletion')
                            proof=exact_deletion(lifetimes_by_entity[departure['generation']['entity']],departure['generation'],tick)
                            deletion_proofs.append(dict(pawn=actor['pawn'],handle=departure['handle'],**proof))
                            pickups=round_pickups.get((wire,tick))
                            if pickups and changed and previous['handle']==departure['handle'] and not (
                                action or scope_input or placement or burst_redraw) and tick==hold['start'] and hold['draw_intent_observed']:
                                old_weapon=names.get(departure['fields'].get('m_iItemDefinitionIndex'))
                                if old_weapon and round_replacement.qualified_spawn(tick=tick,server_tick=signals['origin']+tick,
                                        wire=wire,state=state,outgoing=departure,old_kind=kind_of(old_weapon)[0],
                                        incoming_events=lifetimes_by_entity[state['handle']&16383],pickup_items=pickups):
                                    round_spawn=round_replacement.RoundReplacement(sequence,identity=identity,tick=tick,
                                        server_tick=signals['origin']+tick,outgoing=departure,incoming_handle=state['handle'],
                                        incoming_item=fields['m_iItemDefinitionIndex'],incoming_kind=kind)
                        if opening_deploy is not None:
                            io.require(not (changed or action or scope_input or placement),
                                'Opening AK deploy requires an uninterrupted source hold')
                        elif opening_knife is not None:
                            io.require(not (changed or action or scope_input or placement),
                                'Opening knife attack requires an uninterrupted source hold')
                        elif first_round_draw is not None:
                            io.require(sequence is not None and not (changed or action or scope_input or placement),
                                'First round evaluation requires the same fresh weapon without action input')
                        elif retained_spawn is not None:
                            sequence = new_sequence()
                        elif round_spawn is not None:
                            sequence=new_sequence()
                            seed='draw'
                        elif sequence is None:
                            if opening_draw:
                                sequence=new_sequence()
                                draw_tick=opening_draw['draw_tick']
                                for warm in range(draw_tick,tick):
                                    sequence.advance(tick=warm,identity=identity,weapon_handle=state['handle'],weapon=weapon,
                                        ammo=fields.get('m_iClip1'),seed='draw' if warm==draw_tick else None,
                                        server_tick=signals['origin']+warm)
                                seed='draw' if draw_tick==tick else None
                            elif knife_deploy_start is not None:
                                sequence = new_sequence()
                                sequence.clipped_knife_draw = knife_deploy_start, server_tick
                                seed = 'draw'
                                opening_timestamp = f32(knife_deploy_start * signals['interval'])
                            elif kind=='knife' and action in INTENT_STATES and previous is not None and previous['handle']==state['handle']:
                                seed='knife_attack'
                            elif kind=='grenade' and action=='grenade_charge' and previous is not None and previous['handle']==state['handle']:
                                seed='grenade_charge'
                            elif tick==hold['start'] and hold['draw_intent_observed']:seed='draw'
                            else:
                                ready_state=state
                                if clip_opening and tick==first and weapon==clipped_awp_scope.WEAPON and scope_allowed(weapon):
                                    _,scope_profile=calibrated_scope_profile()
                                    clipped_scope=clipped_awp_scope.settled_unscoped(state,server_tick=server_tick,
                                        interval=signals['interval'],profile=scope_profile)
                                    if clipped_scope is not None:
                                        ready_state=dict(state,weapon=clipped_scope['readiness_weapon'])
                                ready(weapon,ready_state,wire,tick)
                                seed='static_idle'
                            if sequence is None:sequence=new_sequence()
                        elif changed:seed='draw'
                        if armored_profiles and sequence is not None:
                            sequence.armored_contact=armored_item
                        if primary_profiles and sequence is not None:
                            sequence.primary_attack=primary_attack
                        prior_phase = sequence.last['phase'] if sequence is not None and sequence.last is not None else None
                        if (legacy_viewmodel_supported and prior_phase is not None and previous is not None
                                and changed and kind in ('gun', 'knife') and disposition == 'dropped_outgoing'
                                and sequence.weapon in detached_equipment.WEAPONS
                                and tick in observed and tick - 1 in observed and not matches and action is None):
                            sequence.admit_detached_equipment(previous, departure, incoming=weapon,
                                wire=wire, tick=tick, bomb_drops=bomb_drops)
                        if (legacy_viewmodel_supported and sequence is not None and previous is not None
                                and changed and weapon == owned_switch.MP9 and departure
                                and tick in observed and tick - 1 in observed and not matches
                                and action is None):
                            sequence.admit_flash_cancel(previous, departure, wire=wire, tick=tick, server_tick=server_tick)
                        if (flash_throw_he_supported and prior_phase == 'throw' and previous is not None
                                and changed and weapon == owned_switch.HE_GRENADE and departure and disposition == 'owned'
                                and tick in observed and tick - 1 in observed and not matches and action is None):
                            sequence.admit_flash_throw_he(previous, departure, state, wire=wire, tick=tick,
                                                          server_tick=server_tick)
                        if (legacy_viewmodel_supported and prior_phase in ('charge', 'charge_return', 'ready')
                                and previous is not None and changed and departure and disposition == 'owned'
                                and tick in observed and tick - 1 in observed and not matches and action is None):
                            sequence.admit_grenade_cancel(previous, departure, incoming=weapon, wire=wire,
                                                          tick=tick, server_tick=server_tick)
                        if (legacy_viewmodel_supported and prior_phase in ('plant', 'abort_return')
                                and previous is not None and changed and departure and disposition == 'owned'
                                and kind == 'gun' and tick in observed and tick - 1 in observed and action is None):
                            sequence.admit_owned_c4_exit(previous, departure, wire=wire, tick=tick, incoming=weapon)
                        if (idle_he_supported and prior_phase == 'idle' and previous is not None
                                and changed and weapon == idle_he_c4.C4 and departure and disposition == 'owned'
                                and tick in observed and tick - 1 in observed and not matches and action is None):
                            sequence.admit_idle_he(previous, departure, state, wire=wire, tick=tick,
                                                   server_tick=server_tick)
                        if (legacy_viewmodel_supported and weapon == rapid_smoke.WEAPON and action == 'grenade_throw'
                                and not changed and previous is not None and prior_phase == 'charge'
                                and tick in observed and tick-1 in observed and tick-2 in observed):
                            rapid_smoke_timestamp = rapid_smoke.release_timestamp(
                                previous['weapon'], fields, server_tick=signals['origin']+tick,
                                interval=signals['interval'], charge_ticks=tick-sequence.clock.clock.first,
                                fire_event=any(event['kind']=='weapon_fire' for event in matches))
                        if (legacy_viewmodel_supported and weapon in draw_reload.WEAPONS and action == 'reload'
                                and not changed and previous is not None and not scope_input
                                and tick in observed and tick-1 in observed and sequence.clock is not None
                                and sequence.clock.phase == 'draw_return'):
                            draw_reload_timestamp = draw_reload.admit_legacy_reload(sequence.clock,tick,fields,
                                previous['weapon'] or {},server_tick=signals['origin']+tick,
                                rule=reload_profile['weapons'].get(weapon),action_data=action_data.get(weapon))
                        if (use_stock_ssg08_reload and action == 'reload' and not changed and not scope_input
                                and previous is not None and tick in observed and tick - 1 in observed
                                and sequence.last is not None and sequence.clock.phase == 'draw_return'):
                            draw_reload_timestamp = stock_ssg08_reload.source_reload_stamp(
                                fields, previous['weapon'], server_tick=server_tick, interval=signals['interval'])
                            stock_ssg08_reload.cancel_draw_return(sequence.clock, tick, draw_reload_timestamp)
                        if opening_deploy is not None:
                            row=opening_deploy.advance(state,tick=tick,server_tick=server_tick)
                            opening_timestamp=opening_deploy.timestamp
                            if opening_deploy.ready_for_idle:
                                sequence=new_sequence()
                                settled=sequence.advance(tick=tick,identity=identity,weapon_handle=state['handle'],
                                    weapon=weapon,ammo=fields.get('m_iClip1'),seed='static_idle',server_tick=server_tick)
                                io.require((row['payload'],row['gameplay_state'])==(settled['payload'],settled['gameplay_state']),
                                    'Opening AK deploy needs an exact static-idle rejoin')
                                clipped_ak_deploys.append(dict(pawn=actor['pawn'],handle=state['handle'],
                                    before_clip_server_tick=opening_deploy.start,first_observed=first,
                                    idle_rejoin=tick,idle_state_timestamp=opening_timestamp))
                                opening_deploy=None
                        elif opening_knife is not None:
                            row=opening_knife.advance(state,tick=tick,server_tick=server_tick)
                            opening_timestamp=opening_knife.timestamp
                        elif retained_spawn is not None:
                            row = retained_spawn.spawn_row()
                            opening_timestamp = retained_spawn.timestamp
                            pending_round = retained_spawn
                            stock_ssg08_round_carries.append(dict(pawn=actor['pawn'],tick=tick,
                                handle=retained_spawn.handle,first_draw_tick=tick+1,timestamp=opening_timestamp))
                        elif round_spawn is not None:
                            row=round_spawn.spawn_row()
                            pending_round=round_spawn
                            round_unqualified=round_spawn.mode is None
                            round_replacements.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                                retiring_handle=departure['handle'],first_draw_tick=tick+1,mode=round_spawn.mode))
                        else:
                            row=sequence.advance(tick=tick,identity=identity,weapon_handle=state['handle'],weapon=weapon,
                                ammo=fields.get('m_iClip1'),action=action,seed='draw' if first_round_draw else seed,
                                outgoing_disposition=disposition,server_tick=signals['origin']+tick,
                                throw_strength=fields.get('m_flThrowStrength'),**scope_args)
                            if first_round_draw is not None:
                                row=first_round_draw.finish(row,tick=tick,handle=state['handle'],kind=kind)
                                round_unqualified=first_round_draw.mode is None
                        if row['gameplay_state'] is None:raise ValueError('Gameplay stage is not source-qualified')
                        status='built_pending_native'
                        if knife_deploy_start is not None:
                            clipped_knife_deploys.append(dict(pawn=actor['pawn'], handle=state['handle'],
                                observed_label=tick, start_server_tick=knife_deploy_start,
                                observation_server_tick=server_tick, timestamp=opening_timestamp))
                        if round_unqualified or (seed=='draw' and not hand_redraw and previous and previous['handle']!=0xffffff and row['outgoing_mode'] is None):
                            status='gap';reason='unknown_outgoing_context'
                    except (ValueError,KeyError) as error:
                        sequence=None;opening_deploy=None;opening_knife=None;status='gap';reason=error_code(error)
                        examples.setdefault(reason,str(error))
                        # An explicit new draw recovers the incoming context;
                        # never count the missing outgoing switch tick as built.
                        if tick==hold['start'] and hold['draw_intent_observed']:
                            try:
                                sequence=new_sequence()
                                row=sequence.advance(tick=tick,identity=identity,weapon_handle=state['handle'],
                                    weapon=weapon,ammo=fields.get('m_iClip1'),action=action,seed='draw',server_tick=signals['origin']+tick,
                                    throw_strength=fields.get('m_flThrowStrength'),**(scope_args if use_aug else {}))
                                seed='draw'
                                reason='unknown_outgoing_context'
                            except (ValueError,KeyError) as recovery_error:
                                sequence=None;row=None;reason=error_code(recovery_error)
                                examples.setdefault(reason,str(recovery_error))
            if (status=='gap' and reason=='unknown_outgoing_context' and row is not None and seed=='draw'):
                # The incoming draw clock is known even though the outgoing
                # branch prevents emitting this switch tick. Preserve its
                # observed start for the next tick; do not shift it forward
                # merely because last_record is empty across the gap.
                try:
                    timestamps[state['handle']]=state_timestamp(kind,None,server_tick=signals['origin']+tick,
                        interval=signals['interval'],fields=fields,deploy=True)
                except(ValueError,KeyError)as error:
                    reason='gameplay_timestamp';examples.setdefault(reason,str(error));sequence=None
            if status=='built_pending_native':
                try:
                    awp_return_scope = False
                    if scope_input and not use_aug and row['phase']not in('idle','draw_return') and not row.get('ssg08_scope_interrupted'):
                        awp_return_scope = (legacy_viewmodel_supported and weapon == awp_scope_return.WEAPON
                            and row['phase'] == 'return' and awp_scope_return.first_zoom_during_return(
                                previous['weapon'],fields,previous['pawn'],pawn,prior_phase=prior_phase,
                                return_from=sequence.clock.return_from,
                                zoom_event=any(event['kind']=='weapon_zoom' for event in matches)))
                        if not awp_return_scope:
                            raise ValueError('Scope input interrupts unqualified source phase: '+row['phase'])
                    if opening_timestamp is not None:
                        timestamps[state['handle']]=opening_timestamp
                    elif clipped_scope is not None:
                        timestamps[state['handle']]=clipped_scope['timestamp']
                        clipped_awp_scopes.append(dict(pawn=actor['pawn'],handle=state['handle'],first_observed=tick,
                                                       timestamp=clipped_scope['timestamp']))
                    elif opening_draw:
                        timestamps[state['handle']]=opening_draw['timestamp']
                        (spawn_seeds if spawn_seed else equip_seeds).append(dict(opening_draw,pawn=actor['pawn'],first_observed=tick))
                    elif burst_timestamp is not None:
                        timestamps[state['handle']] = burst_timestamp
                        glock_subshots.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                            timestamp=burst_timestamp,ammo=fields.get('m_iClip1')))
                        if burst.pending is None:
                            sequence.note_completed_glock_burst()
                    elif draw_reload_timestamp is not None:
                        timestamps[state['handle']] = draw_reload_timestamp
                        draw_reloads.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],weapon=weapon,
                            draw_tick=sequence.clock.first,timestamp=draw_reload_timestamp))
                        if use_stock_ssg08_reload:
                            stock_ssg08_reload_edges.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                                phase='draw_return', age=tick-sequence.clock.first,timestamp=draw_reload_timestamp))
                    elif rapid_smoke_timestamp is not None:
                        timestamps[state['handle']] = rapid_smoke_timestamp
                        rapid_smoke_releases.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                            timestamp=rapid_smoke_timestamp))
                    elif (action or seed or scope_input or placement or state['handle']not in timestamps
                        or last_record is not None and last_record.get('state')!=row['gameplay_state']):
                        data=action_data.get(weapon)
                        if scope_input:
                            _,profile=calibrated_scope_profile();data=dict(data,scope_cooldown_seconds=profile['scope_cooldown_seconds'])
                        source_reload = None
                        if (kind=='gun' and action=='reload' and not scope_input and previous
                                and previous['handle']==state['handle'] and tick in observed and tick-1 in observed):
                            source_reload = legacy_reload_start(fields,previous['weapon'] or {},
                                server_tick=signals['origin']+tick,interval=signals['interval'],
                                rule=reload_profile['weapons'].get(weapon))
                            if legacy_viewmodel_supported and weapon == deagle_reload.WEAPON:
                                source_reload = deagle_reload.settled_reload_start(
                                    fields, previous['weapon'] or {}, server_tick=signals['origin']+tick,
                                    interval=signals['interval'], prior_phase=prior_phase,
                                    reload_event=any(event['kind']=='weapon_reload' for event in matches))
                            if use_stock_ssg08_reload:
                                source_reload = stock_ssg08_reload.source_reload_stamp(fields, previous['weapon'],
                                    server_tick=signals['origin']+tick, interval=signals['interval'])
                                if source_reload is not None:
                                    stock_ssg08_reload_edges.append(dict(pawn=actor['pawn'],tick=tick,
                                        handle=state['handle'],phase=prior_phase,timestamp=source_reload))
                        if source_reload is not None:
                            timestamps[state['handle']]=source_reload
                            legacy_reload_starts.append(dict(pawn=actor['pawn'],weapon=weapon,tick=tick,timestamp=source_reload))
                        else:
                            timestamps[state['handle']]=state_timestamp(kind,'c4_place'if placement else'scope'if scope_input else action,
                                server_tick=signals['origin']+tick,previous_server_tick=signals['origin']+tick-1 if tick-1 in observed else None,
                                interval=signals['interval'],fields=fields,action_data=data,deploy=seed=='draw')
                        if use_aug and scope_input:
                            aug_scope_edges.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                                scoped=aug_scoped,timestamp=timestamps[state['handle']]))
                        if awp_return_scope:
                            awp_return_scope_edges.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                                after=sequence.clock.return_from,return_age=tick-sequence.clock.clock.first,
                                timestamp=timestamps[state['handle']]))
                except(ValueError,KeyError)as error:
                    reason='gameplay_timestamp';examples.setdefault(reason,str(error));status='gap';sequence=None;pending_round=None
            if status=='built_pending_native':
                if row['outgoing_mode'] == 'restart_dropped_ak_draw':
                    ak_draw_drops.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] == owned_switch.KNIFE_MODE:
                    knife_idle_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] == owned_switch.FLASH_MODE:
                    flash_cancel_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] == owned_switch.FLASH_THROW_HE:
                    flash_throw_he_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] in detached_equipment.MODES:
                    detached_equipment_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] == cross_slot_gun_drop.MODE:
                    cross_slot_gun_drops.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] == elite_draw.MODE:
                    elite_draw_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] in action_return_switch.MODES:
                    action_return_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] == deleted_grenade_switch.MODE:
                    deleted_grenade_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] in deleted_idle_switch.MODES:
                    deleted_idle_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] in reload_drop_switch.MODES:
                    reload_drop_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] in reload_drop_switch.FIRE_IDLE_MODES:
                    fire_idle_drop_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] == knife_c4_switch.MODE:
                    knife_c4_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle']))
                if row['outgoing_mode'] in (knife_c4_switch.GRENADE_MODE, knife_c4_switch.AK_ACTION_MODE, idle_he_c4.MODE):
                    owned_c4_equip_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] == knife_c4_switch.C4_EXIT_MODE:
                    owned_c4_exit_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if row['outgoing_mode'] in grenade_cancel_switch.MODES:
                    grenade_cancel_switches.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        outgoing_handle=previous['handle'],mode=row['outgoing_mode']))
                if burst_redraw:
                    glock_burst_redraws.append(dict(pawn=actor['pawn'],tick=tick,handle=state['handle'],
                        previous_handle=previous['handle'],timestamp=timestamps[state['handle']]))
                sample=dict(tick=tick,handle=state['handle'],state=row['gameplay_state'],
                    timestamp=timestamps[state['handle']],hex=row['payload'].hex(),
                    outgoing_state=row['outgoing_gameplay_state'],
                    outgoing_handle=previous['handle'] if row['outgoing_gameplay_state'] is not None else None)
                if disposition=='deleted_predecessor':
                    sample['deleted_outgoing_handle']=previous['handle']
                if armored_item is not None:
                    armored_contacts.append(dict(pawn=wire,tick=tick,item=armored_item,handle=state['handle'],
                                                 state=row['gameplay_state'],timestamp=timestamps[state['handle']]))
                if primary_attack is not None:
                    item, intent, contact = primary_attack
                    primary_attacks.append(dict(pawn=wire,tick=tick,item=item,intent=intent,damage=contact,
                                                handle=state['handle'],state=row['gameplay_state'],
                                                timestamp=timestamps[state['handle']]))
                digest.update(struct.pack('<i',tick)+row['payload'])
                comparable={k:v for k,v in sample.items() if k!='tick'}
                if (tick in observed and (comparable!=last_record or tick in signals['checkpoints'])):
                    records.append(dict(sample,checkpoint=tick in signals['checkpoints']))
                last_record=comparable
            else:last_record=None
            if args.emit_body_action_intents and tick in observed:
                current=body_action_snapshot(row,status,reason,seed=seed,
                    weapon=weapon if row is not None else None,kind=kind if row is not None else None,handle=state['handle'])
                body_counts['observed_rows']+=1
                if current['current_phase_available']:body_counts['known_current_phases']+=1
                if current['outgoing_unqualified']:body_counts['known_current_with_outgoing_gap']+=1
                if current!=last_body_action:
                    body_actions.append(dict(tick=tick,**current));last_body_action=current
            append_span(spans,tick,status,reason);counts[status]+=1;totals[status]+=1
            if reason:
                reasons[reason]+=1;lost_handle=state['handle'];loss_reason=reason
            elif status=='built_pending_native':lost_handle=loss_reason=None
            previous=state
        output=dict(schema='legacy-actor-built-timing-trace.v1',actor=actor,first_tick=actor_first,last_tick=actor_last,
            source_signals=entry['signals'],spans=spans,recipes=records,knife_actions=knife_actions,
            counts=dict(counts),recipe_digest=digest.hexdigest().upper(),qualified_for_demo_grafting=False)
        raw=(json.dumps(output,indent=2)+'\n').encode()
        io.require(len(raw)<=SOURCE_TIMING_JSON_LIMIT,'Bounded actor recipe trace required')
        path=args.out/(str(actor['pawn'])+'-'+str(wire>>14)+'.json');path.write_bytes(raw)
        outputs.append(dict(actor=actor,first_tick=actor_first,last_tick=actor_last,trace=io.pin(path),
            counts=dict(counts),recipe_records=len(records),inferred_knife_actions=len(knife_actions)))
        if args.emit_body_action_intents:
            action_path=args.out/(str(actor['pawn'])+'-'+str(wire>>14)+'-body-actions.json')
            action_path.write_text(json.dumps(dict(schema='source-current-body-action-intents.v1',actor=actor,
                producer=io.pin(__file__),source_signals=entry['signals'],observed_ticks_source=signals_ref,
                changes=body_actions,counts=dict(body_counts),native_recipes_used_as_inputs=False,
                outgoing_graft_gaps_preserved=True,conversion_qualified=False),indent=2)+'\n',encoding='utf8')
            outputs[-1]['body_action_intents']=io.pin(action_path)
    io.require(pin_demo(signals['source']['path'])==signals['source'],'Original changed during construction')
    deletion_tools.check_unchanged()
    result=dict(schema='legacy-built-timing-trace.v1',producer=io.pin(__file__),signals=signals_ref,
        source=signals['source'],item_catalog=catalog,resource_bank=bank.receipt(),actors=outputs,
        logical_tick_count=last-first+1,source_packet_gaps=signals['packet_gaps'],counts=dict(totals),
        gap_reasons=dict(reasons),gap_examples=examples,
        verified_source_deletions=deletion_proofs,
        clock_sources=[io.pin(Path(__file__).with_name(name)) for name in (
            'source_weapon_timing_sequence_v1.py','knife_attack_timing_v1.py','knife_idle_timing_v1.py',
            'weapon_idle_driver_v2.py','gun_timing_clock_v1.py','source_action_timing_v1.py',
            'source_fire_clip_selection_v1.py','source_reload_clip_selection_v1.py','viewmodel_timing_sequence_v1.py',
            'build_viewmodel_draw_timing_v1.py','network_anim_timing_v1.py','timing_signal_deltas_v1.py',
            'legacy_ready_gun_seed_v1.py','build_legacy_opening_idle_pilot_v1.py',
            'grenade_timing_clock_v1.py','source_grenade_intents_v1.py','c4_timing_clock_v1.py','source_c4_intents_v1.py',
            'knife_deploy_timing_v1.py','source_gameplay_timestamp_v1.py','installed_weapon_action_data_v1.py','scope_input_timing_v1.py',
            'weapon_deletion_generation_v1.py','source_knife_opening_v1.py')]+[io.pin(ECONOMY_PROOF),reload_ref]
            +([spawn_profile_ref] if spawn_profile else []),
        opening_knife_spawn_seeds=spawn_seeds,opening_knife_spawn_profile=spawn_profile_ref if spawn_profile else None,
        opening_knife_equip_seeds=equip_seeds,
        knife_hand_redraws=hand_redraws,
        legacy_reload_starts=legacy_reload_starts,legacy_reload_profile=reload_ref,
        weapon_action_data=action_data.receipt(names.values()),
        scope_input_profile=scope_profile_ref,
        legacy_deploy_timestamp_policy='When m_nDeployTick is absent, the observed active-handle edge starts the new template at the source server tick; no original input subtick is claimed.',
        weapon_idle_driver=driver_profile(),full_coverage=totals['gap']==0,
        native_qualified=False,DEM_written=False,conversion_qualified=False,promoted=False)
    if ssg08_ref:
        result['legacy_ssg08_bindings']=ssg08_ref
        result['clock_sources'].extend(io.pin(Path(__file__).with_name(name)) for name in (
            'legacy_ssg08_timing_policy_v1.py','ssg08_timing_clock_v1.py',
            'compare_ssg08_graph_variants_2000948_v1.py','prove_ssg08_scope_return_2000948_v1.py'))
    if legacy_rebind:
        from .timing_asset_binding_v1 import check_binding_unchanged
        check_binding_unchanged(legacy_rebind)
        io.require(result['resource_bank']['selected_resource_count']
                   == checked_legacy_trace['resource_bank']['selected_resource_count'],
                   'Legacy timing replay selected resources absent from the verified bank')
        result['legacy_viewmodel_asset_binding'] = legacy_rebind
        result['clock_sources'].append(io.pin(Path(__file__).with_name('timing_asset_binding_v1.py')))
    if clock_ref:
        io.require(io.pin(clock_ref['path']) == clock_ref and pin_demo(calibration_source['path']) == calibration_source,
                   'Independent legacy calibration input changed')
        result['legacy_clock_reference'] = clock_ref
        result['clock_sources'].append(clock_ref)
    if economy_ref:
        io.require(io.pin(economy_ref['path']) == economy_ref, 'Economy opening evidence changed during construction')
        result.update(economy_opening_evidence=economy_ref,economy_opening_candidate_items=sorted(economy_items))
        result['clock_sources'].extend((io.pin(Path(__file__).with_name('economy_knife_opening_policy_v1.py')),economy_ref))
    if armored_refs:
        io.require(all(io.pin(ref['path']) == ref for ref in armored_refs),'Armored knife evidence changed during reconstruction')
        result.update(armored_knife_contact_evidence=armored_refs,armored_knife_contacts=armored_contacts)
        result['clock_sources'].extend(io.pin(Path(__file__).with_name(name)) for name in (
            'armored_knife_contact_policy_v1.py','armored_knife_contact_policy_v2.py',
            'prove_armored_knife_contact_2000948_v1.py'))
        result['clock_sources'].extend(armored_refs)
    if primary_refs or contact_refs:
        proofs = primary_refs + contact_refs
        io.require(all(io.pin(ref['path']) == ref for ref in proofs),'Knife attack evidence changed during reconstruction')
        result.update(primary_knife_attack_evidence=proofs,primary_knife_attacks=primary_attacks)
        result['clock_sources'].extend(io.pin(Path(__file__).with_name(name)) for name in (
            'primary_knife_attack_policy_v1.py','prove_primary_knife_attack_2000948_v1.py'))
        result['clock_sources'].extend(proofs)
        if contact_refs:
            result['clock_sources'].append(io.pin(knife_contacts.__file__))
    if reconcile_primary:
        result['legacy_primary_knife_clocks'] = legacy_primary_adjustments
        result['clock_sources'].append(io.pin(legacy_knife_clock.__file__))
    if legacy_viewmodel_supported:
        result['glock_burst_subshots'] = glock_subshots
        result['glock_burst_redraws'] = glock_burst_redraws
        result['draw_reloads'] = draw_reloads
        result['aug_scope_edges'] = aug_scope_edges
        result['awp_return_scope_edges'] = awp_return_scope_edges
        result['ak_draw_drops'] = ak_draw_drops
        result['he_reload_noops'] = he_reload_noops
        result['rapid_smoke_releases'] = rapid_smoke_releases
        result['round_replacements'] = round_replacements
        result['clipped_ak_deploys'] = clipped_ak_deploys
        result['clipped_knife_attacks'] = clipped_knife_attacks
        if clipped_knife_deploys:
            result['clipped_knife_deploys'] = clipped_knife_deploys
            result['clock_sources'].append(io.pin(clipped_knife_deploy.__file__))
        if stock_ssg08_reload_edges:
            result['stock_ssg08_reload_edges'] = stock_ssg08_reload_edges
        if stock_ssg08_round_carries:
            result['stock_ssg08_round_carries'] = stock_ssg08_round_carries
            result['clock_sources'].append(io.pin(stock_ssg08_round.__file__))
        if stock_ssg08_round_carries or stock_ssg08_reload_edges:
            result['clock_sources'].append(io.pin(stock_ssg08_reload.__file__))
        result['clipped_awp_scopes'] = clipped_awp_scopes
        result['knife_idle_switches'] = knife_idle_switches
        result['flash_cancel_switches'] = flash_cancel_switches
        if flash_throw_he_switches:
            result['flash_throw_he_switches'] = flash_throw_he_switches
        result['detached_equipment_switches'] = detached_equipment_switches
        result['cross_slot_gun_drops'] = cross_slot_gun_drops
        result['elite_draw_switches'] = elite_draw_switches
        result['action_return_switches'] = action_return_switches
        result['deleted_grenade_switches'] = deleted_grenade_switches
        result['deleted_idle_switches'] = deleted_idle_switches
        result['reload_drop_switches'] = reload_drop_switches
        result['knife_c4_switches'] = knife_c4_switches
        result['grenade_cancel_switches'] = grenade_cancel_switches
        result['fire_idle_drop_switches'] = fire_idle_drop_switches
        result['owned_c4_equip_switches'] = owned_c4_equip_switches
        if any(row['mode'] == idle_he_c4.MODE for row in owned_c4_equip_switches):
            result['clock_sources'].append(io.pin(idle_he_c4.__file__))
        result['owned_c4_exit_switches'] = owned_c4_exit_switches
        result['clock_sources'].extend(io.pin(module.__file__) for module in
            (legacy_glock,draw_reload,aug_timing,ak_draw_drop,knife_idle_switch,deagle_reload,awp_scope_return,
             rapid_smoke,round_replacement,clipped_ak_deploy,clipped_awp_scope,owned_switch,detached_equipment,
             cross_slot_gun_drop,elite_draw,action_return_switch,deleted_grenade_switch,deleted_idle_switch,
             clipped_knife_attack,reload_drop_switch,knife_c4_switch,grenade_cancel_switch))
    (args.out/'trace.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(counts=dict(totals),gap_reasons=dict(reasons),gap_examples=examples)))


if __name__=='__main__':main()
