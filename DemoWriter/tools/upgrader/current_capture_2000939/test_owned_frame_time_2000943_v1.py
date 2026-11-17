import unittest
from .owned_frame_time_2000943_v1 import apply,restore,query


class FrameTimeTests(unittest.TestCase):
    def control(self,reject=False):
        self.value=0.;self.commands=[];self.pending=[]
        def send(command):
            self.commands.append(command)
            if command.startswith('echo '):self.pending.append(command[5:])
            elif command=='host_framerate':self.pending.append('host_framerate = '+str(self.value))
            elif not reject:self.value=float(command.split()[1])
        def read(seconds):
            text='\n'.join(self.pending)+'\n';self.pending=[];return text
        return send,read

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
        def ignore_write(command):
            if command.startswith('host_framerate '):self.commands.append(command)
            else:send(command)
        with self.assertRaisesRegex(ValueError,'restoration differs'):
            restore(ignore_write,read,records)
        self.assertFalse(records[0]['restored']);self.assertEqual(self.value,1/64)

    def test_late_or_split_reply_waits_for_the_matching_acknowledgement(self):
        send,read=self.control();calls=[]
        def delayed(seconds):
            calls.append(seconds)
            if len(calls)==1:return 'Unrelated startup message\n'
            return read(seconds)
        self.assertEqual(query(send,delayed),0);self.assertEqual(len(calls),2)

    def test_two_values_in_one_tagged_reply_are_ambiguous(self):
        send,read=self.control()
        def duplicate(command):
            send(command)
            if command=='host_framerate':self.pending.append('host_framerate = 1')
        with self.assertRaisesRegex(ValueError,'One numeric'):query(duplicate,read)


if __name__=='__main__':unittest.main()
