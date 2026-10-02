import importlib.util,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('pose_v5b_pin_test',HERE/'run_corrected_combined_exact_pose_14188_v6.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)

class Tests(unittest.TestCase):
    def prepare(self,bad=False):
        helper=types.SimpleNamespace(read_profile_source=lambda:None,verify_recipe_import_candidate=lambda:None)
        oldsha=m.sha
        def sha(path):
            return '0'*64 if bad and Path(path)==Path(m.recipes.previous.old.__file__) else oldsha(path)
        with patch.object(m.simple,'prepare',return_value={'pins':{}}),patch.object(m,'admit_binding'),patch.object(m.pose,'verify_static'),patch.object(m.context,'verify_static'),patch.object(m.recipes,'admit',return_value=({}, {}, {})),patch.object(m.pose,'load_helper',return_value=helper),patch.object(m,'sha',side_effect=sha):
            return m.prepare(Path('CPU_UNUSED'),Path('CPU_UNUSED.dem'),'A'*64,HERE/'cpu-context-pose-v5-review-v1.json',m.sha(HERE/'cpu-context-pose-v5-review-v1.json'),HERE/'cpu-context-pose-v5-review-v1.json')
    def test_actual_prepare_pins_imported_old_recipe_and_frozen_parent(self):
        r=self.prepare();self.assertEqual(r['schema'],'corrected-combined-context-pose-plan.14188.v6');self.assertEqual(r['pins'][str(Path(m.recipes.previous.old.__file__))],'A87B977E54AAF8B154E4EA1378E8916F5094FB1BD21DE6E950407E7047B70B02');self.assertEqual(r['pins'][str(HERE/'run_corrected_combined_exact_pose_14188_v5.py')],'F20FEC87CD190E9A6A3954DDFDFD67BCA38FD060BA3F3D2DD4373116D7A46904')
    def test_changed_imported_dependency_refuses(self):
        with self.assertRaisesRegex(ValueError,'Frozen recipe v1 import changed'):self.prepare(True)

if __name__=='__main__':unittest.main(verbosity=2)
