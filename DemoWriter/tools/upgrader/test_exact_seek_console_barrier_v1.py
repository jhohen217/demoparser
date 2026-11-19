import unittest

from .exact_seek_console_barrier_v1 import wait_exact_seek


class ExactSeekConsoleBarrierTests(unittest.TestCase):
    def run_barrier(self,replies,timeout=30):
        sent=[];counter=iter(range(100));times=iter(range(100))
        def read(_):
            reply=replies.pop(0)
            begin=sent[-3].split(' ',1)[1];end=sent[-1].split(' ',1)[1]
            return begin+'\n'+reply+'\n'+end
        result=wait_exact_seek(lambda *cmds:sent.extend(cmds),read,1,timeout=timeout,
                               clock=lambda:next(times),token_factory=lambda:str(next(counter)))
        return result,sent

    def test_two_actual_exact_labels_work_without_skip_acknowledgement(self):
        result,sent=self.run_barrier(["Marked tick 1 in 'owned.dem'","Marked tick 1 in 'owned.dem'"])
        self.assertTrue(result['stable_paused_label'])
        self.assertFalse(result['completion_acknowledged'])
        self.assertEqual(sent.count('demo_marktick'),2)

    def test_wrong_label_resets_consecutive_confirmation(self):
        result,_=self.run_barrier(["Marked tick 1 in 'a'","Marked tick 2 in 'a'",
                                    "Marked tick 1 in 'a'","Marked tick 1 in 'a'"])
        self.assertEqual(len(result['observations']),4)

    def test_acknowledgement_alone_and_ambiguous_labels_are_refused(self):
        for reply in ('Demo Skipping finished at tick 1',"Marked tick 1 in 'a'\nMarked tick 1 in 'a'"):
            with self.assertRaises(ValueError):self.run_barrier([reply])

    def test_permanently_wrong_label_hits_the_original_time_budget(self):
        with self.assertRaises(ValueError):self.run_barrier(["Marked tick 2 in 'a'"]*20,timeout=5)


if __name__ == '__main__':
    unittest.main()
