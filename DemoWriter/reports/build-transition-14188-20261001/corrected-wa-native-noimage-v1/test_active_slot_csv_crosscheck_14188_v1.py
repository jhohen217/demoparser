import csv,importlib.util,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('actual_active_fields',HERE/'active_slot_csv_crosscheck_14188_v1.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def history(rows):return '\n'.join('  tick '+str(t)+'\n    '+name+' '+value+' path '+str(path)+' bits 8:00' for t,name,value,path in rows)
top='CCSPlayerPawn.CBodyComponentBaseAnimGraph.AnimGraph2SerializedPoseRecipeSlot_t.m_topology';slot='CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_nSerializePoseRecipeAG2ActiveSlot'
class Tests(unittest.TestCase):
    def check(self,change=None):
        h={'topology':history([(0,top,'Binary([1])',[12,58,0,0]),(0,top,'Binary([2])',[12,58,1,0]),(1,top,'Binary([3])',[12,58,1,0])]),'active_slot':history([(0,slot,'U32(1)',[12,60]),(1,slot,'U32(0)',[12,60])]),'vector_lengths':history([(0,'<vector length>','U32(2)',[12,58])])}
        rows=[{'tick':0,'slot':1,'topology_hex':'02'},{'tick':1,'slot':0,'topology_hex':'01'}]
        if change:change(h,rows)
        with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as d:
            p=Path(d)/'p.csv'
            with p.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=['tick','slot','topology_hex']);w.writeheader();w.writerows(rows)
            return m.crosscheck(p,h)
    def test_actual_selected_slot_not_last_topology_write(self):self.assertEqual(self.check()['checked_rows'],2)
    def test_last_written_topology_false_positive_rejected(self):
        with self.assertRaises(ValueError):self.check(lambda h,r:r[1].update(topology_hex='03'))
    def test_missing_lengths_wrong_selector_duplicate_or_unsorted_reject(self):
        changes=[lambda h,r:h.update(vector_lengths=''),lambda h,r:r[1].update(slot=1),lambda h,r:r.append(r[-1]),lambda h,r:r.reverse()]
        for change in changes:
            with self.assertRaises(ValueError):self.check(change)
    def test_shrink_invalidates_outside_slot(self):
        def change(h,r):h['vector_lengths']+= '\n'+history([(1,'<vector length>','U32(1)',[12,58])]);h['active_slot']=history([(0,slot,'U32(1)',[12,60]),(1,slot,'U32(1)',[12,60])])
        with self.assertRaises(ValueError):self.check(change)
    def test_null_pool_or_malformed_field_reject(self):
        for change in [lambda h,r:h.update(vector_lengths=history([(0,'<vector length>','U32(0)',[12,58])])),lambda h,r:h.update(topology=h['topology'].replace('Binary([1])','Bogus(1)'))]:
            with self.assertRaises(ValueError):self.check(change)
if __name__=='__main__':unittest.main(verbosity=2)
