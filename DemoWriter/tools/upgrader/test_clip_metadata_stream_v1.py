import json
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from .clip_metadata_stream_v1 import export_batch


class ClipMetadataTests(unittest.TestCase):
    def metadata(self):
        return dict(m_skeleton='animation/skeletons/characters/worldmodel.vnmskel',
                    m_nNumFrames=31,m_flDuration=1,m_syncTrack={},m_events=[],m_bIsAdditive=False)

    def response(self,ordinal=0,metadata=None):
        return SimpleNamespace(returncode=0,stderr=b'',stdout=json.dumps(
            dict(ordinal=ordinal,metadata=self.metadata()if metadata is None else metadata)).encode()+b'\n')

    def call(self):
        return export_batch([('animation/anims/world/draw.vnmclip_c',b'abc')],
                            exporter='helper.dll',vrf_library='libraries')

    def test_length_framing_and_exact_metadata_without_resource_copy(self):
        with patch('subprocess.run',return_value=self.response())as run:
            self.assertEqual(self.call()[0]['metadata'],self.metadata())
            self.assertEqual(run.call_args.kwargs['input'],struct.pack('<I',3)+b'abc')
            self.assertEqual(run.call_args.kwargs['timeout'],60)

    def test_missing_or_reordered_responses_and_unknown_fields_refused(self):
        invalid=[self.response(1),SimpleNamespace(returncode=0,stderr=b'',stdout=b''),
                 self.response(metadata=dict(self.metadata(),m_compressedPoseData=[1]))]
        for response in invalid:
            with self.subTest(response=response),patch('subprocess.run',return_value=response):
                with self.assertRaises(ValueError):self.call()

    def test_invalid_clip_identity_and_nonfinite_timing_refused(self):
        with patch('subprocess.run')as run:
            with self.assertRaises(ValueError):export_batch([('animation/a.vnmgraph_c',b'abc')],exporter='x',vrf_library='x')
            run.assert_not_called()
        for key,value in [('m_nNumFrames',0),('m_nNumFrames',True),('m_flDuration',float('nan'))]:
            meta=self.metadata();meta[key]=value
            with self.subTest(key=key,value=value),patch('subprocess.run',return_value=self.response(metadata=meta)):
                with self.assertRaises(ValueError):self.call()


if __name__=='__main__':unittest.main()
