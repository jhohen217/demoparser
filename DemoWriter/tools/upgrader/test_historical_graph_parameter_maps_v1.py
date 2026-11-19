import copy
import unittest
from .catalog_historical_graph_parameters_v1 import validate_manager


def manager():
    return dict(_class='CAnimParameterManagerUpdater',
        m_parameters=[dict(m_name='move',m_id=dict(m_id=123)),dict(m_name='turn',m_id=dict(m_id=456))],
        m_indexToHandle=[dict(m_type='ANIMPARAM_FLOAT',m_index=9),dict(m_type='ANIMPARAM_BOOL',m_index=9)],
        m_nameToIndexMap=dict(move=0,turn=1),m_idToIndexMap=[dict(key=dict(m_id=123),value=0),dict(key=dict(m_id=456),value=1)])


class ParameterIdentityMaps(unittest.TestCase):
    def test_equal_numeric_indices_in_different_types_remain_distinct(self):
        result=validate_manager(manager())
        self.assertEqual([v['typed_handle']['m_index']for v in result],[9,9])
        self.assertNotEqual(result[0]['typed_handle'],result[1]['typed_handle'])

    def test_inconsistent_name_id_and_handle_aliases_are_refused(self):
        for key in('name','id','handle'):
            with self.subTest(key=key):
                value=copy.deepcopy(manager())
                if key=='name':value['m_nameToIndexMap']['turn']=0
                elif key=='id':value['m_idToIndexMap'][1]['value']=0
                else:value['m_indexToHandle'][1]=value['m_indexToHandle'][0]
                with self.assertRaises(ValueError):validate_manager(value)


if __name__=='__main__':unittest.main()
