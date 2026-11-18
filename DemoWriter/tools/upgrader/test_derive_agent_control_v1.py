import unittest
from .derive_agent_control_v1 import model_schedule,PHOENIX
from .prove_shared_agent_assets_v1 import graph_bindings,GRAPH,SKELETON
from tools.source2_resource_id import resource_id


class DerivedControlAdmission(unittest.TestCase):
    def row(self):
        value=resource_id(PHOENIX)
        return dict(record_kind='packet_write',class_name='CCSPlayerPawn',
            field_name='CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel',
            schema_type='CStrongHandle< InfoForResourceTypeCModel >',entity_id=421,serial=213,
            warning_paths=[PHOENIX+'_c'],resource_id=f'0x{value:016X}',value=f'U64({value})',
            tick=519,class_id=45,field_path=[9,15])

    def test_only_local_typed_model_is_admitted(self):
        local=dict(pawn_index=421,pawn_wire_handle=(213<<14)|421)
        self.assertEqual(len(model_schedule(dict(matches=[self.row()]),local)['writes']),1)
        for field,value in [('serial',212),('entity_id',422),('record_kind','effective_create_snapshot'),
                            ('class_name','CWeaponAK47'),('schema_type','uint64'),
                            ('field_name','CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hAnimGraph')]:
            row=self.row();row[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):model_schedule(dict(matches=[row]),local)
        with self.assertRaises(ValueError):model_schedule(dict(matches=[self.row(),self.row()]),local)

    def test_graph_binding_must_be_complete_and_use_shared_world_graph(self):
        text=('m_animGraph2Refs = [ { m_sIdentifier = "" m_hGraph = resource:"'+GRAPH+'" }, '
              '{ m_sIdentifier = "worldmodel" m_hGraph = resource:"'+GRAPH+'" }, ] '
              'm_vecNmSkeletonRefs = [ resource:"'+SKELETON+'", ]')
        self.assertEqual(len(graph_bindings(text)['graphs']),2)
        for bad in (text.replace(GRAPH,'other/graph.vnmgraph'),text.replace('m_sIdentifier = "worldmodel"','m_sIdentifier = ""'),
                    text.replace('}, ]','}, unknown = 1 ]')):
            with self.subTest(bad=bad),self.assertRaises(ValueError):graph_bindings(bad)


if __name__=='__main__':unittest.main()
