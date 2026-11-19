import copy
import unittest

from ..test_task_resource_index_map_v1 import fixture
from .publish_resource_map_2000947_v1 import build


def inputs():
    prior=fixture();environment={k:dict(path=k,bytes=1,sha256='A'*64)
                               for k in ('client','resource_system','vpk')};records=[]
    for key in ('2','65539'):
        c=prior['contexts'][key]
        entries=[dict(index=row['indices'][key],compiled_name=row['name'],
                      resource_id=int(row['resource_id_hex'],16),is_null=False)
                 for row in prior['resources']if key in row['indices']]
        actor=dict(two_pass_equal=True,
            task_serialization_context=dict(two_pass_equal=True,recipe_version=int(key),
                resource_index_bits=c['resource_index_bits'],resource_vector_candidate=dict(count=c['resource_count']),
                mask_index_bits=c['mask_index_bits'],mask_vector_candidate=dict(count=c['mask_count'])),
            task_resources=dict(two_pass_equal=True,same_tick_time=True,complete_table=True,unresolved_indices=[],
                module=environment['resource_system'],resource_count=c['resource_count'],entries=entries),
            task_mask_bindings=dict(two_pass_equal=True,context_to_definition_index=[0]))
        record=dict(state='observations_collected',process_exit_code=0,failures=[],
            samples=[dict(errors=[],scene_errors=[],actors=[actor])],modules={'client.dll':environment['client']})
        for name in ('owned_process_closed','adapter_sources_unchanged','fps_limit_controls_restored',
                     'source_unchanged','runtime_unchanged','alias_removed','task_context_source_unchanged',
                     'task_resource_reader_unchanged','task_resource_names_source_unchanged','task_mask_reader_unchanged'):
            record[name]=True
        for name in ('frames_saved','process_memory_writes','engine_function_calls','dll_injection'):record[name]=False
        records.append((key,record))
    return prior,records,environment


class PublicationTests(unittest.TestCase):
    def test_extended_low2_recipe_keeps_its_observed_complete_resource_bank(self):
        prior,records,environment=inputs()
        records[0][1]['samples'][0]['actors'][0]['task_serialization_context']['recipe_version']=65538
        out=build(prior,records,environment)
        self.assertEqual(out['contexts'],prior['contexts'])
        self.assertEqual(out['native_snapshot_counts'],{'2':1,'65539':1})

    def test_every_identity_and_context_survives_publication(self):
        prior,records,environment=inputs();out=build(prior,records,environment)
        self.assertEqual(out['contexts'],prior['contexts'])
        self.assertEqual(sorted(out['resources'],key=lambda r:r['name']),sorted(prior['resources'],key=lambda r:r['name']))
        self.assertEqual(out['native_snapshot_counts'],{'2':1,'65539':1})
        self.assertFalse(out['conversion_qualified'])

    def test_null_duplicate_missing_or_reordered_slots_are_rejected(self):
        for change in ('null','duplicate','missing','order','identity','unresolved'):
            prior,records,environment=inputs();r=records[0][1]['samples'][0]['actors'][0]['task_resources']
            if change=='null':r['entries'][0]['is_null']=True
            elif change=='duplicate':r['entries'][1]['index']=r['entries'][0]['index']
            elif change=='missing':r['entries'].pop()
            elif change=='order':r['entries'][0]['index'],r['entries'][1]['index']=r['entries'][1]['index'],r['entries'][0]['index']
            elif change=='identity':r['entries'][0]['resource_id']+=1
            else:r['unresolved_indices']=[0]
            with self.subTest(change=change),self.assertRaises(ValueError):build(prior,records,environment)

    def test_wrong_client_context_masks_and_unrestored_run_are_rejected(self):
        for change in ('client','version','mask','restoration','native-call','one-context'):
            prior,records,environment=inputs();record=records[0][1];actor=record['samples'][0]['actors'][0]
            if change=='client':record['modules']['client.dll']=dict(environment['client'],sha256='B'*64)
            elif change=='version':actor['task_serialization_context']['recipe_version']=65539
            elif change=='mask':actor['task_mask_bindings']['context_to_definition_index']=[1]
            elif change=='restoration':record['fps_limit_controls_restored']=False
            elif change=='native-call':record['engine_function_calls']=1
            else:records.pop()
            with self.subTest(change=change),self.assertRaises(ValueError):build(prior,records,environment)

    def test_a_later_conflicting_snapshot_cannot_be_ignored(self):
        prior,records,environment=inputs();other=copy.deepcopy(records[0])
        other[1]['samples'][0]['actors'][0]['task_resources']['entries'][0]['resource_id']+=1
        records.append(other)
        with self.assertRaisesRegex(ValueError,'identities or order differ'):build(prior,records,environment)


if __name__=='__main__':unittest.main()
