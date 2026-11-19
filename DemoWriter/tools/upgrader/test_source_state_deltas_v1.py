import math
import unittest
from .source_state_deltas_v1 import States,expand,verify

class SparseStates(unittest.TestCase):
    def test_vector_signed_zero_survives_and_source_gaps_are_not_filled(self):
        e=States();e.observe(1,100,dict(v=[0.,0.,0.],missing=None));e.observe(3,102,dict(v=[0.,-0.,0.],missing=None))
        clocks=[(1,100),(3,102)];self.assertEqual(verify(e.records,clocks,e.digest.hexdigest().upper(),2),2)
        rows=list(expand(e.records,clocks));self.assertEqual([r[0]for r in rows],[1,3]);self.assertEqual(math.copysign(1,rows[1][2]['v'][1]),-1.)
    def test_inputs_and_returned_rows_cannot_mutate_stored_history(self):
        e=States();v=dict(v=[1.,2.,3.]);e.observe(1,100,v);v['v'][0]=99.
        row=list(expand(e.records,[(1,100)]))[0];row[2]['v'][0]=88.
        self.assertEqual(list(expand(e.records,[(1,100)]))[0][2]['v'][0],1.)
    def test_field_sets_order_and_digest_mismatch_are_refused(self):
        e=States();e.observe(1,100,dict(v=1))
        with self.assertRaises(ValueError):e.observe(1,100,dict(v=2))
        with self.assertRaises(ValueError):e.observe(2,101,dict(other=2))
        with self.assertRaises(ValueError):verify(e.records,[(1,100)],'0'*64,1)
        with self.assertRaises(ValueError):list(expand(e.records,[(2,101)]))

if __name__=='__main__':unittest.main()
