import unittest
from unittest.mock import patch

from .owned_demo_prediction_2000946_v1 import Control,parse


class PredictionControlTests(unittest.TestCase):
    def test_disable_and_restore_observed_original(self):
        replies=iter(['cl_demo_predict = 1\n','set','cl_demo_predict = 0\n','restore','cl_demo_predict = 1\n'])
        commands=[]
        def exchange(send,read,rows):commands.extend(rows);return next(replies)
        record={};control=Control(0)
        with patch('tools.upgrader.current_capture_2000939.owned_demo_prediction_2000946_v1.exchange',exchange):
            control.apply(None,None,record);control.restore(None,None,record)
        self.assertTrue(record['restored']);self.assertEqual(record['original'],1)
        self.assertEqual([x for x in commands if x.startswith('cl_demo_predict ')],['cl_demo_predict 0','cl_demo_predict 1'])

    def test_failed_setter_keeps_restoration_obligation(self):
        replies=iter(['cl_demo_predict = 2\n','set','cl_demo_predict = 1\n','restore','cl_demo_predict = 2\n'])
        record={};control=Control(0)
        with patch('tools.upgrader.current_capture_2000939.owned_demo_prediction_2000946_v1.exchange',lambda *args:next(replies)):
            with self.assertRaises(ValueError):control.apply(None,None,record)
            self.assertTrue(record['attempted']);control.restore(None,None,record)
        self.assertTrue(record['restored'])

    def test_read_only_and_ambiguous_or_unsupported_readbacks(self):
        with patch('tools.upgrader.current_capture_2000939.owned_demo_prediction_2000946_v1.exchange',return_value='cl_demo_predict = 1\n'):
            record={};c=Control();c.apply(None,None,record);c.restore(None,None,record)
            self.assertFalse(record['attempted']);self.assertTrue(record['restored'])
        for text in ['cl_demo_predict = 3\n','cl_demo_predict = 1.0\n','cl_demo_predict = 0\ncl_demo_predict = 1\n','']:
            with self.assertRaises(ValueError):parse(text)
