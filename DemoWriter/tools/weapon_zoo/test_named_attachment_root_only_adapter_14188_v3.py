import hashlib, importlib.util, unittest
from pathlib import Path

SRC=Path(__file__).with_name('run_named_attachment_with_recovery_manifest_14188_v3.py').resolve()
spec=importlib.util.spec_from_file_location('named_attachment_root_only_adapter_test',SRC)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

class AdapterIntegrationTests(unittest.TestCase):
    def test_frozen_v20_gets_only_the_exact_capture_guard_specialization(self):
        base,*_=mod.load_base('v20')
        path,pin=mod.modules()[0]._modules()[0].BASES['v20']
        source=path.read_text(encoding='utf-8')
        old="state['latest_all_nvidia_provider_event']['record_id']==76139"
        new="state['latest_all_nvidia_provider_event']['record_id']==plan['recovery_context_admission']['expected_nvidia_event_record_id']"
        old_capture="        require(measured['all_bones_valid'],'Incomplete exact-target pose');return measured"
        new_capture="        if measured.get('all_bones_valid') is not True:\n            root_only_capture.qualify_capture(measured,row,manifest)\n        return measured"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest().upper(),pin)
        self.assertEqual(source.count(old),1);self.assertEqual(source.count(old_capture),1)
        specialized=source.replace(old,new).replace(old_capture,new_capture)
        self.assertEqual(base.root_only_runner_specialized_sha256,hashlib.sha256(specialized.encode()).hexdigest().upper())
        self.assertEqual(Path(base.bone_metric.__file__).resolve(),mod.ROOT_METRIC_PATH.resolve())
        self.assertEqual(base.parent.cadence.startup.__name__,'pause_first_load')

    def test_v3_loader_keeps_startup_and_metric_helpers_pinned(self):
        base,*_=mod.load_base('v19')
        self.assertEqual(Path(base.root_only_capture.__file__).resolve(),mod.ROOT_METRIC_PATH.resolve())
        self.assertEqual(Path(base.bone_metric.__file__).resolve(),mod.ROOT_METRIC_PATH.resolve())
        self.assertEqual(base.parent.cadence.startup.__code__.co_argcount,6)

if __name__=='__main__':unittest.main()
