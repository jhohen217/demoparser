"""Typed sniper-scope inputs whose compiled graph keeps the normal gun clock."""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_idle_driver_2000943_v1 import CLIENT_SHA as LEGACY_SHA
from .weapon_idle_driver_v2 import REVIEWED_BUILDS, driver_profile
from .source_action_timing_v1 import select_action_clip


PROFILE=Path(__file__).parent/'profiles/sniper_scope_input_2000943_v1.json'


def compatible_scope_clock(graph,weapon,data,clips):
    if data.get('m_nZoomLevels',0)<=0:return False
    def node(path,kind):
        found=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])if p==path and n['_class']==kind]
        if len(found)!=1:raise ValueError('Unqualified scoped gun predicate: '+path)
        return found[0]
    typ=node('weapon_is_using_ironsights/ID Comparison','CNmIDComparisonNode::CDefinition')
    amount=node('weapon_is_using_ironsights/Float Comparison','CNmFloatComparisonNode::CDefinition')
    both=node('weapon_is_using_ironsights/And','CNmAndNode::CDefinition')
    params=graph['m_controlParameterIDs']
    if (typ['m_comparison']!='Matches'or params[typ['m_nInputValueNodeIdx']]!='weapon_type'
        or params[amount['m_nInputValueNodeIdx']]!='weapon_ironsight_amount'
        or amount['m_comparison']!='GreaterThanEqual'or amount['m_nComparandValueNodeIdx']!=-1
        or both['m_conditionNodeIndices']!=[typ['m_nNodeIdx'],amount['m_nNodeIdx']]):
        raise ValueError('Scoped gun needs another compiled clock template')
    if weapon in typ['m_comparisionIDs']:return False
    _,idle=select_action_clip(graph,clips,'actions/Actions/SM/Idle')
    return idle['m_flDuration']==0


def scope_change(before,after,before_pawn,after_pawn,*,action=None):
    if action in ('fire','reload')or after.get('m_bInReload')is True:return False
    if 'm_fLastShotTime'in before and 'm_fLastShotTime'in after and before['m_fLastShotTime']!=after['m_fLastShotTime']:
        return False
    if any(type(p.get('m_bIsScoped'))is not bool for p in (before_pawn,after_pawn)):
        raise ValueError('Explicit source scope flag required')
    if any(type(w.get('m_zoomLevel'))is not int for w in (before,after)):
        raise ValueError('Explicit source zoom level required')
    changed=before['m_zoomLevel']!=after['m_zoomLevel']or before_pawn['m_bIsScoped']!=after_pawn['m_bIsScoped']
    if not changed:return False
    keys=('m_nNextSecondaryAttackTick','m_flNextSecondaryAttackTickRatio')
    if any(k not in w for k in keys for w in (before,after)):raise ValueError('Explicit source secondary cooldown required')
    return any(before[k]!=after[k]for k in keys)


def calibrated_scope_profile():
    client=driver_profile()['client']['sha256']
    build=2000943 if client==LEGACY_SHA else REVIEWED_BUILDS.get(client)
    io.require(build is not None, 'Reviewed current-client scope input calibration required')
    ref,data=io.document(PROFILE.with_name(f'sniper_scope_input_{build}_v1.json'))
    io.require(data['schema']=='sniper-scope-input-profile.v1'and data['client_sha256']==client
        and data['calibration_count']>=3,'Reviewed current-client scope input calibration required')
    return ref,data
