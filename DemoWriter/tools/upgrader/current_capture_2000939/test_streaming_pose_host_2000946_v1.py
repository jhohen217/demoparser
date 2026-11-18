import ast
from pathlib import Path
import unittest


class StreamingHostTests(unittest.TestCase):
    def test_only_reviewed_timed_window_save_and_poll_policy_differs(self):
        folder=Path(__file__).parent
        parent=(folder/'capture_readonly_pose_2000943_v1.py').read_bytes()
        expected=parent.replace(b';previous_frame=None;last_save=time.monotonic()',b';previous_frame=None')
        old=b"                    if time.monotonic()-last_save>1:\n                        window['refusals']=dict(refused);save();last_save=time.monotonic()\n                    time.sleep(.01)"
        new=b"                    # Serialize the growing report only after pausing.\n                    # In-window JSON checkpoints can skip native labels.\n                    time.sleep(.002)"
        self.assertEqual(expected.count(old),1)
        expected=expected.replace(old,new)
        self.assertEqual((folder/'capture_readonly_pose_stream_2000946_v1.py').read_bytes(),expected)

    def test_running_sampling_loop_has_no_json_save_and_keeps_short_poll_sleep(self):
        path=Path(__file__).with_name('capture_readonly_pose_stream_2000946_v1.py')
        tree=ast.parse(path.read_text())
        loops=[node for node in ast.walk(tree)if isinstance(node,ast.While)and
               'run_sample_limit'in ast.unparse(node.test)]
        self.assertEqual(len(loops),1)
        calls=[node for node in ast.walk(loops[0])if isinstance(node,ast.Call)]
        self.assertFalse(any(isinstance(call.func,ast.Name)and call.func.id=='save'for call in calls))
        sleeps=[call for call in calls if ast.unparse(call.func)=='time.sleep']
        self.assertEqual(len(sleeps),1);self.assertEqual(ast.literal_eval(sleeps[0].args[0]),.002)


if __name__=='__main__':unittest.main()
