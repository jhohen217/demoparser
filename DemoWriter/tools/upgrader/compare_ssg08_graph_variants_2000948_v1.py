"""Measure compiled stock/legacy SSG 08 timing equivalence on recorded inputs."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .network_anim_timing_v1 import decode, encode
from .numeric_report_io_v1 import document
from .prove_ssg08_scope_return_2000948_v1 import WEAPON, prove, stock_root
from .scope_input_timing_v1 import calibrated_scope_profile
from .viewmodel_sync_catalog_v1 import weapon_branches


LEGACY_GRAPH = 'animation/graphs/viewmodel/viewmodel_gun.vnmgraph+ssg08_legacy.vnmgraph'


def legacy_root(raw, stock):
    state = raw['m_nodes'][stock['state_node']]
    selector = raw['m_nodes'][state['m_nChildNodeIdx']]
    stock_key, legacy_key = selector['m_optionNodeIndices']
    io.require(stock_key == stock['node_key'] and stock_key != legacy_key,
               'Verified stock branch must share the installed SSG 08 selector')
    root = dict(raw,m_nodes=list(raw['m_nodes']))
    root['m_nodes'][stock['state_node']] = dict(state,m_nChildNodeIdx=legacy_key)
    legacy = weapon_branches(root)['weapons'][WEAPON]
    io.require(legacy['graph_resource'] == LEGACY_GRAPH, 'Installed legacy SSG 08 graph differs')
    return root,legacy


def retag(hex_value, before, after):
    tree = decode(bytes.fromhex(hex_value))
    (child,) = tree['root']['children']
    io.require(child['key'] == before,'Exactly one branch key required after the draw-entry tick')
    child['key'] = after
    return encode(tree).hex()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('stock-proof','resource-bank','exporter','vrf-library','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    ref, control = document(args.stock_proof)
    io.require(control['schema'] == 'ssg08-stock-scope-return-proof.2000948.v1' and control['passed'] and
               all(io.pin(row['path']) == row for row in control['builders']+[control['producer']]),
               'Exact positive stock scope-return comparison required')
    bank = ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    io.require(bank.environment == control['resource_bank']['environment'],'Different installed graph assets')
    raw = bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph')
    _, stock = stock_root(raw)
    io.require(stock == control['branch'],'Stock graph selector changed')
    projection, legacy = legacy_root(raw,stock)
    scope_ref, scope = calibrated_scope_profile()
    io.require(scope_ref == control['scope_profile'],'Scope profile changed')
    results = []
    for previous in control['results']:
        result = prove(Path(previous['reference']['path']),bank,projection,legacy,scope['scope_cooldown_seconds'],
                       apply_interrupt=True)
        io.require(all(result[field] == previous[field] for field in ('source','reference','scored','scope')),
                   'Legacy comparison must use identical recorded inputs and scope timestamps')
        after_retag = []
        for row in result['mismatches']:
            if (retag(row['predicted'],legacy['node_key'],stock['node_key']) != row['actual'] or
                    row['predicted_state'] != row['native_state']):
                after_retag.append(row)
        results.append(dict(source=result['source'],reference=result['reference'],scored=result['scored'],
            raw_branch_differences=len(result['mismatches']),non_key_mismatches=after_retag,
            first_difference=result['mismatches'][0] if result['mismatches'] else None))
    passed = all(row['scored'] == row['raw_branch_differences'] and not row['non_key_mismatches'] for row in results)
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='ssg08-compiled-graph-variant-comparison.2000948.v1',producer=io.pin(__file__),
        resource_bank=bank.receipt(),stock_proof=ref,stock_branch=stock,legacy_branch=legacy,results=results,
        exact_after_key_remap=passed,legacy_runtime_qualified=False,converted_integration_qualified=False)))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
