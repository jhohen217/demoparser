import unittest
from .owned_frame_time_2000943_v1 import apply,restore


class FrameTimeTests(unittest.TestCase):
    def control(self,reject=False):
        self.value=0.;self.commands=[]
        def send(command):
            self.commands.append(command)
            if ' 'in command and not reject:self.value=float(command.split()[1])
        return send,lambda seconds:'host_framerate = '+str(self.value)+'\n'

    def test_temporary_value_is_read_back_and_original_is_restored(self):
        send,read=self.control();records=[]
        apply(send,read,1/64,records);self.assertEqual(self.value,1/64)
        restore(send,read,records);self.assertEqual(self.value,0)
        self.assertTrue(records[0]['restored'])

    def test_rejected_setting_keeps_the_restoration_obligation(self):
        send,read=self.control(reject=True);records=[]
        with self.assertRaisesRegex(ValueError,'not accepted'):apply(send,read,1/64,records)
        self.assertEqual(len(records),1);self.assertFalse(records[0]['restored'])
        restore(send,read,records);self.assertTrue(records[0]['restored'])

    def test_unbounded_or_nonfinite_value_never_sends_a_command(self):
        for value in(float('nan'),float('inf'),1,0):
            send,read=self.control()
            with self.subTest(value=value),self.assertRaises(ValueError):apply(send,read,value,[])
            self.assertEqual(self.commands,[])

    def test_failed_restoration_cannot_report_success(self):
        send,read=self.control();records=[];apply(send,read,1/64,records)
        with self.assertRaisesRegex(ValueError,'restoration differs'):
            restore(lambda command:self.commands.append(command),read,records)
        self.assertFalse(records[0]['restored']);self.assertEqual(self.value,1/64)


if __name__=='__main__':unittest.main()
