"""Additive per-sample selector directory; immutable Attachment9 is the parent."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_named_weapon_attachment_14188_v9.py'
PARENT_SHA='7A0CCDCC0D039EE36B85674E7E6F090D719C4C1E891F792D8920A68235CB9AC7'
def source():
    raw=PARENT.read_bytes()
    if hashlib.sha256(raw).hexdigest().upper()!=PARENT_SHA:raise ValueError('Frozen Attachment9 changed')
    s=raw.decode('utf-8').replace('named-weapon-attachment-plan.14188.v9','named-weapon-attachment-plan.14188.v10').replace('named-weapon-attachment-run.14188.v9','named-weapon-attachment-run.14188.v10')
    marker="    original=HERE/'run_named_weapon_attachment_14188_v1.py';"
    if s.count(marker)!=1:raise ValueError('Parent admission marker differs')
    s=s.replace(marker,"    previous=HERE/'run_named_weapon_attachment_14188_v9.py';require(sha(previous)=='"+PARENT_SHA+"','Frozen Attachment9 changed')\n"+marker)
    marker="    pins[str(original)]=sha(original)"
    if s.count(marker)!=1:raise ValueError('Parent pins marker differs')
    s=s.replace(marker,marker+"\n    pins[str(previous)]=sha(previous)")
    marker="        label=sample['label'];target=sample['target_index'];tick=sample['seek']"
    if s.count(marker)!=1:raise ValueError('Selector marker differs')
    s=s.replace(marker,marker+"\n        require(type(label) is str and label.isalnum() and 0<len(label)<=40,'Unsafe selector sample label')\n        selector_out=out/('selector-'+label);selector_out.mkdir()")
    marker="parent.named_selector.select(nc,tick,target,sess,out,names,"
    if s.count(marker)!=1:raise ValueError('Selector dispatch shape differs')
    s=s.replace(marker,"parent.named_selector.select(nc,tick,target,sess,selector_out,names,")
    return s.encode('utf-8')
if __name__=='__main__':
    target=HERE/'run_named_weapon_attachment_14188_v10.py'
    with target.open('xb') as f:f.write(source())
    print(hashlib.sha256(target.read_bytes()).hexdigest().upper())
