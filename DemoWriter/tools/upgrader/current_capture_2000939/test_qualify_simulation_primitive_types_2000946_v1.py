import copy
import unittest
from .qualify_simulation_primitive_types_2000946_v1 import validate_types,EXPECTED


def rows():
    return [dict(field=field,schema_class='C_BaseEntity',offset=offset,type_name=name,
        type_object=123 if name=='int32' else 456,vtable=999,owner_module={'name':'schemasystem.dll'},
        type_rtti=dict(name='.?AVCSchemaType_Builtin@@',file_matches_loaded=True))for field,(name,offset)in EXPECTED.items()]


class LoadedPrimitiveTypeTests(unittest.TestCase):
    def test_shared_float_type_requires_a_distinct_integer_positive_control(self):
        original=rows();before=copy.deepcopy(original)
        self.assertTrue(validate_types(original));self.assertEqual(original,before)
        for field,value in [('type_name','int32'),('offset',0),('type_object',123),('vtable',888)]:
            values=rows();values[-1][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):validate_types(values)

    def test_rtti_and_installed_module_cannot_be_inferred_from_a_field_name(self):
        for kind in('rtti','module','file','missing'):
            values=rows()
            if kind=='rtti':values[0]['type_rtti']['name']='.?AVCSchemaType_DeclaredClass@@'
            elif kind=='module':values[0]['owner_module']['name']='client.dll'
            elif kind=='file':values[0]['type_rtti']['file_matches_loaded']=False
            else:values.pop()
            with self.subTest(kind=kind),self.assertRaises(ValueError):validate_types(values)


if __name__=='__main__':unittest.main()
