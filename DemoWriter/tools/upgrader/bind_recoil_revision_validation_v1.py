"""Retest a source-tick repair with unchanged complete seam/reference scopes."""
import argparse
import copy
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .ground_context_seam_policy_v4 import design_at


def validate_transition(parent, successor):
    changed = {'producer','sealed_at_unix_ns','candidate','capture_plans','controls',
               'candidate_capture','previous_design','source_revision_binding'}
    io.require(set(parent) == set(successor), 'No reference design fields may disappear or be added')
    io.require(all(parent[k] == successor[k] for k in parent if k not in changed),
               'Reference ancestry, eligibility, formulas, clocks and scopes must remain exact')
    io.require(sum(len(row['starts']) for row in successor['training']) == 130,
               'All130 genuine reference windows required')
    io.require(set(parent['controls']) == set(successor['controls']) == {'settled-control','landing-control'},
               'Both original independent controls required')
    for name, old in parent['controls'].items():
        new = successor['controls'][name]
        io.require(set(old) == set(new) and all(old[k] == new[k] for k in old if k != 'observation')
                   and old['observation'] != new['observation'], 'Only fresh control destinations may change')
    old, new = parent['candidate_capture'], successor['candidate_capture']
    io.require(set(old) == set(new) and all(old[k] == new[k] for k in old if k != 'candidate_observation')
               and old['candidate_observation'] != new['candidate_observation'],
               'Full original19pairs, critical pairs and observation budget required')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('design','construction','native-repair-audit','prior-comparison','out-prefix'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    design_ref, parent = design_at(args.design)
    build_ref, build = io.document(args.construction)
    native_ref, native = document(args.native_repair_audit)
    prior_ref, prior = io.document(args.prior_comparison)
    io.require(build['schema'] == 'source-recoil-base-tick-repair.v1'
               and build['parent'] == parent['candidate']
               and build['scheduled_writes'] == build['resident_readbacks'] > 0
               and build['opening_create_seeds'] == 10 and build['events_preserved'] == 768
               and build['complementary_fields_before']['excluded_recoil_ticks'] == 0
               and all(build['complementary_fields_before'][k] == build['complementary_fields_after'][k]
                       for k in ('sha256','field_writes'))
               and not build['conversion_qualified'] and not build['promoted'],
               'Audited whole-timeline tick-only successor required')
    io.require(io.pin(build['producer']['path']) == build['producer']
               and all(io.pin(build[k]['path']) == build[k] for k in ('original','parent','candidate','schedule')),
               'Exact conserved original,parent,successor and construction source required')
    io.require(native['diagnostic_gate_pass'] and native['repaired_source_tick_binding_pass']
               and io.pin(native['producer']['path']) == native['producer'], 'Passed native repair gate required')
    policy_ref, policy = io.document(native['policy']['path'])
    io.require(policy_ref == native['policy'] and policy['repair'] == build_ref
               and policy['entries'][0]['demo'] == build['parent']
               and policy['entries'][1]['demo'] == build['candidate'], 'Native repair must bind this exact construction')
    for row in native['entries']:
        observed_ref, observed = document(row['native']['path'])
        io.require(observed_ref == row['native'] and observed['owned_process_closed']
                   and observed['process_exit_code'] == 0 and observed['source_unchanged']
                   and observed['runtime_unchanged'] and observed['adapter_sources_unchanged']
                   and observed['alias_removed'] and observed['demo_prediction_control_restored'],
                   'Actual closed restored repair observations required')
    io.require(prior['design'] == design_ref and prior['mode'] == 'candidate'
               and prior['focus_gate']['expected_pairs'] == 19 and prior['focus_gate']['passed'],
               'Preserve the actual prior complete candidate result')
    prefix = args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH), 'Dockcase validation destination required')
    io.ordinary_path(prefix.parent, (io.SCRATCH,))
    successor = copy.deepcopy(parent)

    def write(path, value):
        io.require(not path.exists(), 'Fresh immutable pre-seal artifact required')
        with path.open('x',encoding='utf8',newline='') as stream:
            json.dump(value,stream,indent=2,allow_nan=False)
            stream.write('\n')
        return io.pin(path)

    plans = {}
    for name, ref in parent['capture_plans'].items():
        original_ref, plan = io.document(ref['path'])
        io.require(original_ref == ref, 'Original capture plan changed')
        if name == 'candidate':
            io.require(plan['source'] == build['parent'] and plan['original_source'] == build['original'],
                       'Original source and previous candidate must remain independently pinned')
            plan = dict(plan,source=build['candidate'],previous=ref,source_revision=build_ref,
                        purpose='Source recoil-tick repair C3;unchanged full130reference ancestry,19focus pairs;entry remains unqualified.')
        plans[name] = write(Path(str(prefix)+'.'+name+'-plan.json'), plan)
    successor.update(producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),candidate=build['candidate'],
        capture_plans=plans,previous_design=design_ref,source_revision_binding=dict(construction=build_ref,
            native_repair_audit=native_ref,prior_comparison=prior_ref,
            prior_source_revision_binding=parent['source_revision_binding'],
            candidate_bytes_changed=True,prior_failed_results_replaced=False,entry_remains_unqualified=True))
    for name, entry in successor['controls'].items():
        output = Path(str(prefix)+'-'+name)/'result.json'
        io.require(not output.parent.exists(), 'Control output must not predate calibration')
        entry['observation'] = str(output)
    output = Path(str(prefix)+'-candidate')/'result.json'
    io.require(not output.parent.exists(), 'Candidate output must not predate calibration')
    successor['candidate_capture']['candidate_observation'] = str(output)
    validate_transition(parent, successor)
    path = Path(str(prefix)+'.design.json')
    ref = write(path, successor)
    design_at(path)
    io.require(io.pin(args.design) == design_ref and io.pin(args.construction) == build_ref
               and io.pin(args.native_repair_audit) == native_ref and io.pin(args.prior_comparison) == prior_ref,
               'Successor binding inputs changed')
    print(json.dumps(dict(design=ref,candidate=build['candidate'],reference_windows=130,
                         original_scopes_preserved=True,entry_qualified=False,conversion_qualified=False)))


if __name__ == '__main__':
    main()
