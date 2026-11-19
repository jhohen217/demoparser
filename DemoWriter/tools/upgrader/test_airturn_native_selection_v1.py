import copy
import unittest

from .prepare_airturn_native_pilot_v1 import select


class Selection(unittest.TestCase):
    def fixture(self):
        summaries=[];windows=[]
        for sign in ('positive','negative'):
            for end in (72,74,76):
                for repeat in range(3):
                    landing=100+100*len(summaries);case=sign+'_airturn_end_'+str(end)
                    summaries.append(dict(case=case,repeat=repeat,one_takeoff_and_landing=True,
                                          transitions=[dict(kind='takeoff',tick=landing-47),dict(kind='landing',tick=landing)]))
                    windows.append(dict(case=case,repeat=repeat,rows=[dict(tick=t)for t in range(landing-10,landing+30)]))
        return dict(windows=summaries),dict(windows=windows)

    def test_all_repeats_both_signs_fixed_event_window(self):
        outcome,motion=self.fixture();before=copy.deepcopy((outcome,motion));rows=select(outcome,motion)
        self.assertEqual([(w['case'],w['repeat'])for w in rows],[(s+'_airturn_end_74',r)for s in ('positive','negative')for r in range(3)])
        self.assertTrue(all(w['start']==w['source_landing']['tick']-8 and w['end']==w['start']+31 for w in rows))
        self.assertEqual((outcome,motion),before)

    def test_missing_or_reordered_trial_or_label_refuses(self):
        for change in ('trial','order','label','landing'):
            outcome,motion=self.fixture()
            if change=='trial':motion['windows'].pop()
            elif change=='order':motion['windows'][0],motion['windows'][1]=motion['windows'][1],motion['windows'][0]
            elif change=='label':motion['windows'][3]['rows'].pop(2)
            else:outcome['windows'][3]['one_takeoff_and_landing']=False
            with self.subTest(change=change),self.assertRaises(Exception):select(outcome,motion)


if __name__=='__main__':unittest.main()
