import importlib.util,unittest
from pathlib import Path
D=Path(__file__).resolve().parent
def mod(name,file):
    s=importlib.util.spec_from_file_location(name,D/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=mod('control_v6','run_corrected_combined_noimage_14188_v6.py');old=mod('control_v4_tests','test_noimage_control_14188_v4.py');old.m=m
class PreservedControls(old.Tests):pass
class NewControls(unittest.TestCase):
    def test_authentic_WF2_source_retirement_acquisition_and_knife_subclasses(self):
        self.assertEqual(m.expected_at(2178)[95]['weapon_class'],'CWeaponM4A1');self.assertEqual(m.expected_at(2178)[95]['subclass_id'],'4152478990');self.assertEqual(m.expected_at(2178)[95]['item_def_index'],'')
        self.assertEqual(m.expected_at(2179)[95]['weapon_class'],'CWeaponHKP2000');self.assertEqual(m.expected_at(2179)[95]['subclass_id'],'2343690088')
        self.assertEqual(m.expected_at(2279)[95]['subclass_id'],'2746029779');self.assertEqual(m.expected_at(2279)[95]['item_def_index'],'16')
        self.assertEqual(m.expected_at(1549)[381]['subclass_id'],'1338637359');self.assertEqual(m.expected_at(145)[298]['subclass_id'],'4269888884')
    def test_frozen_V4_source_preserved(self):
        self.assertEqual(m.sha(D/'run_corrected_combined_noimage_14188_v4.py'),'12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B')
    def test_actual_fresh_asset_proof_inputs_and_auditor_source_pin(self):
        auditor=m.load(m.AUDITOR,'check_actual_catalog');self.assertEqual(m.sha(m.AUDITOR),m.AUDITOR_SHA);self.assertEqual(len(auditor.verify_asset_inputs()),10)
if __name__=='__main__':unittest.main(verbosity=2)
