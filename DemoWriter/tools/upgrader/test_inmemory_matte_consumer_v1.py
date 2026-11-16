import io
import unittest
from unittest.mock import patch
from .inmemory_matte_consumer_v1 import consume,measure,replace_when_available


class InMemoryMatteConsumerTests(unittest.TestCase):
    def test_black_geometry_is_present_and_transparent_background_is_absent(self):
        self.assertEqual(measure(bytes([0,0,0,0]),1,1,'rgba')['opaque_pixels'],0)
        value=measure(bytes([0,0,0,255]),1,1,'rgba')
        self.assertEqual(value['opaque_pixels'],1);self.assertEqual(value['near_black_fraction'],1)

    def test_bgra_and_rgba_have_the_same_colours_and_bounds(self):
        rgba=bytes([255,0,0,255,0,0,0,0]);bgra=bytes([0,0,255,255,0,0,0,0])
        a=measure(rgba,2,1,'rgba');self.assertEqual(a,measure(bgra,2,1,'bgra'))
        self.assertEqual(a['bbox'],[0,0,1,1]);self.assertEqual(a['mean_rgb'],[255,0,0])

    def test_measurement_is_bounded_but_remaining_frames_are_drained(self):
        source=io.BytesIO(bytes([255,255,255,255])*10)
        result=consume(source,1,1,'rgba',2,lambda _:None)
        self.assertEqual(result['state'],'complete');self.assertEqual(result['received_frames'],10)
        self.assertEqual(len(result['measured_frames']),2);self.assertEqual(source.read(),b'')

    def test_partial_frames_are_not_counted_as_success(self):
        value=consume(io.BytesIO(b'abc'),1,1,'rgba',2,lambda _:None)
        self.assertEqual(value['state'],'truncated');self.assertFalse(value['measured_frames'])

    def test_transient_windows_report_reader_does_not_kill_the_pixel_consumer(self):
        with patch('os.replace',side_effect=[PermissionError('sharing'),None]) as replace, \
                patch('time.sleep') as sleep:
            replace_when_available('numeric.json.tmp','numeric.json')
        self.assertEqual(replace.call_count,2)
        sleep.assert_called_once_with(.005)

    def test_persistent_report_access_failure_remains_bounded(self):
        with patch('os.replace',side_effect=PermissionError('denied')), \
                patch('time.monotonic',side_effect=[0,.6]),patch('time.sleep') as sleep:
            with self.assertRaises(PermissionError):
                replace_when_available('numeric.json.tmp','numeric.json')
        sleep.assert_not_called()


if __name__=='__main__':unittest.main()
