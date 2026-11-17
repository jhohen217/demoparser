import unittest
from .owned_fps_limit_2000943_v1 import apply,restore


class FpsLimitTests(unittest.TestCase):
    def control(self,reject=False):
        self.value=0.;self.pending=[];self.commands=[]
        def send(command):
            self.commands.append(command)
            if command.startswith('echo '):self.pending.append(command[5:])
            elif command=='fps_max':self.pending.append('fps_max = '+str(self.value))
            elif not reject:self.value=float(command.split()[1])
        def read(seconds):
            result='\n'.join(self.pending)+'\n';self.pending=[];return result
        return send,read

    def test_unlimited_original_is_restored_after_temporary_cap(self):
        send,read=self.control();records=[];apply(send,read,64,records)
        self.assertEqual(self.value,64);restore(send,read,records)
        self.assertEqual(self.value,0);self.assertTrue(records[0]['restored'])

    def test_failed_readback_keeps_restoration_duty(self):
        send,read=self.control(True);records=[]
        with self.assertRaisesRegex(ValueError,'not accepted'):apply(send,read,64,records)
        self.assertEqual(len(records),1);restore(send,read,records)
        self.assertTrue(records[0]['restored'])

    def test_invalid_cap_sends_nothing(self):
        for value in(0,29,301,64.,True):
            send,read=self.control()
            with self.subTest(value=value),self.assertRaises(ValueError):apply(send,read,value,[])
            self.assertEqual(self.commands,[])

    def test_recorded_original_recovers_a_previous_failed_restoration(self):
        send,read=self.control();self.value=64.;records=[]
        apply(send,read,64,records,restore_original=120.)
        self.assertEqual(records[0]['observed_before'],64.)
        restore(send,read,records);self.assertEqual(self.value,120.)


if __name__=='__main__':unittest.main()
