import unittest

from .retarget_task_context_v1 import retarget
from .animtask_context_codec_2000943_v1 import decode


class Map:
    def context(self,v):return dict(resource_count=976 if v==2 else 1041,resource_index_bits=10 if v==2 else 11,mask_count=12,mask_index_bits=4)
    def resource_name(self,i,v):return 'animation/test_'+str(i if v==2 else i-50)+'.vnmclip_c'
    def clip_index(self,name,v):return int(name.removeprefix('animation/test_').split('.')[0])+50


class RetargetContextTests(unittest.TestCase):
    top=bytes.fromhex('d4211c88706402a20aca2e204ca76501')
    data=bytes.fromhex('9d170200a7015c790070c5655f80ab10cf0100fc0f80eb0050ff0780adb071ff5411c1fdfeaf00dcf75601f60001')
    context=dict(Map().context(2),recipe_version=65538)

    def test_variable_width_samples_and_permuted_masks_preserve_other_fields(self):
        mapping=Map();masks={i:11-i for i in range(12)}
        result=retarget(self.top,self.data,self.context,mapping,masks)
        old=decode(self.top,self.data,self.context)['payload']['fields']
        new=decode(self.top,result['payload'],result['context'])['payload']['fields']
        self.assertEqual(len(old),len(new))
        for a,b in zip(old,new):
            self.assertEqual(a['name'],b['name'])
            if a['name'].endswith('.sample.resource_index'):
                self.assertEqual((b['width'],b['raw']),(11,a['raw']+50))
            elif '.mask.op'in a['name']and a['name'].endswith('.named_index'):
                self.assertEqual(b['raw'],11-a['raw'])
            else:self.assertEqual((a['width'],a['raw']),(b['width'],b['raw']))

    def test_unknown_suffix_and_missing_mask_or_low2_context_refuse(self):
        masks={i:i for i in range(12)}
        for data,context,m in [(self.data[:-1]+bytes([self.data[-1]|128]),self.context,masks),
                               (self.data,dict(self.context,recipe_version=65539),masks),
                               (self.data,self.context,{0:0})]:
            with self.assertRaises(ValueError):retarget(self.top,data,context,Map(),m)
