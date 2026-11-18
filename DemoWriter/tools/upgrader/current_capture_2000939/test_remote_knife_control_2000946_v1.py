"""Ownership regressions for the two-process console host; no game launches."""
import unittest
from unittest.mock import patch
from . import capture_remote_knife_control_2000946_v1 as host


class ConsoleOwnership(unittest.TestCase):
    def test_closed_connection_does_not_hold_lane(self):
        with patch.object(host,'read_netcon_tcp_rows',return_value=[dict(State='TimeWait',OwningProcess=0)]):
            self.assertEqual(host.active_console_rows(31397),[])

    def test_live_listener_or_connection_still_holds_lane(self):
        for state in ('Listen','Established','CloseWait'):
            row=dict(State=state,OwningProcess=1234)
            with self.subTest(state=state),patch.object(host,'read_netcon_tcp_rows',return_value=[row]):
                self.assertEqual(host.active_console_rows(31397),[row])


if __name__=='__main__':unittest.main()
