import io
import subprocess
import unittest
from unittest.mock import patch
from .owned_netcon_shutdown_2000943_v1 import quit_and_wait


class ShutdownTests(unittest.TestCase):
    def test_process_requiring_console_drain_exits_normally(self):
        class Channel:
            pending=[b'Game shutdown\n',b'Engine shutdown\n']
            def settimeout(self,value):pass
            def recv(self,count):return self.pending.pop(0)
        channel=Channel()
        class Process:
            def poll(self):return None if channel.pending else 0
        commands=[];record={};log=io.StringIO()
        quit_and_wait(Process(),channel,commands.append,log,record)
        self.assertEqual(commands,['quit']);self.assertEqual(record['netcon_bytes_drained'],30)
        self.assertEqual(log.getvalue(),'Game shutdown\nEngine shutdown\n')

    def test_netcon_eof_does_not_stand_in_for_process_exit(self):
        class Channel:
            def settimeout(self,value):pass
            def recv(self,count):return b''
        class Process:
            args=['owned-cs2'];done=False
            def poll(self):return 0 if self.done else None
            def wait(self,timeout):self.done=True;return 0
        process=Process();record={}
        quit_and_wait(process,Channel(),lambda command:None,io.StringIO(),record)
        self.assertTrue(record['netcon_eof']);self.assertEqual(process.poll(),0)

    def test_unresponsive_process_times_out_without_termination(self):
        class Process:
            args=['owned-cs2']
            def poll(self):return None
        record={}
        with patch('tools.upgrader.current_capture_2000939.owned_netcon_shutdown_2000943_v1.time.monotonic',side_effect=[0,21]):
            with self.assertRaises(subprocess.TimeoutExpired):
                quit_and_wait(Process(),None,lambda command:None,io.StringIO(),record)
        self.assertFalse(record['quit_sent'])


if __name__=='__main__':unittest.main()
