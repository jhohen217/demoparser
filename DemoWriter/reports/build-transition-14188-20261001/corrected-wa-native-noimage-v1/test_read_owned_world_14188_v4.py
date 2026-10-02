"""Run the production wrapper; external ownership/read acquisition is mocked."""
import types,unittest
from unittest.mock import patch
import read_owned_world_14188_v4 as m
import test_weapon_holster_cache_14188_v1 as cache_fixture

class Tests(unittest.TestCase):
    def run_capture(self,fail=False):
        reader,item,_=cache_fixture.Tests().fixture();frames=iter(range(10,30))
        clock=lambda *a:{'pointer':1,'client_tick':3,'client_time':1,'client_frame':next(frames)}
        initial={'pointer':1,'client_tick':3,'client_time':1,'client_frame':9}
        acquire=lambda *a:{'target':{'active':{'identity':item,'presentation':{'scene_model_name':'AWP'}},'inactive_same_owner':[]},'raw_clock_bracket':[initial]}
        original_acquire=m.old.acquire;original_observer=m.old.owned.observer.read_state
        def capture(a):
            r=m.old.acquire(reader,1,2,3,{},326,item['handle'],298)
            if fail:raise ValueError('original capture failure')
            return {'sources':{},'before':r}
        ancestry=types.SimpleNamespace(ancestry=lambda *a:['.?AVC_CSWeaponBase@@',item['rtti']['name']])
        with patch.object(m.old,'acquire',acquire),patch.object(m.old,'capture',capture),patch.object(m.old,'load',return_value=ancestry),patch.object(m.observer,'verify_inputs'),patch.object(m.old.census,'identity',return_value=item),patch.object(m.old.owned,'clock',side_effect=clock):
            patched_acquire=m.old.acquire;patched_observer=m.old.owned.observer.read_state
            try:return m.capture(None)
            finally:
                self.assertIs(m.old.acquire,patched_acquire);self.assertIs(m.old.owned.observer.read_state,patched_observer)
        self.assertIs(m.old.acquire,original_acquire);self.assertIs(m.old.owned.observer.read_state,original_observer)
    def test_production_target326_cache_bytes_equal_despite_frame_progress(self):
        r=self.run_capture();o=r['before']['holster_cache_observations'][0]
        self.assertEqual(o['handle'],15827518);self.assertTrue(o['raw_equal']);self.assertFalse(o['raw_clock_brackets_equal']);self.assertEqual(len(bytes.fromhex(o['before']['raw_hex'])),65)
    def test_original_failure_restores_both_wrappers(self):
        with self.assertRaisesRegex(ValueError,'original capture failure'):self.run_capture(True)
if __name__=='__main__':unittest.main(verbosity=2)
