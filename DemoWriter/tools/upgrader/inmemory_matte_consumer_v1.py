"""Consume HLAE ffmpegEx raw pixels in RAM; write numeric JSON only.

This program never writes an image or video. It drains the stream after the
bounded measured sample so stopping the producer cannot deadlock on stdin.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import numpy as np


def measure(data,width,height,pixel_format):
    if pixel_format not in ('rgba','bgra'):raise ValueError('An alpha-bearing rgba/bgra stream is required')
    if len(data)!=width*height*4:raise ValueError('Complete raw frame required')
    image=np.frombuffer(data,dtype=np.uint8).reshape(height,width,4)
    mask=image[:,:,3]>=128;count=int(mask.sum())
    result=dict(opaque_pixels=count,total_pixels=width*height,opaque_fraction=count/(width*height))
    if not count:return dict(result,bbox=None,mean_rgb=None,mean_luma=None,near_black_fraction=None)
    ys,xs=np.nonzero(mask);rgb=image[:,:,:3][:,:,::-1] if pixel_format=='bgra' else image[:,:,:3]
    values=rgb[mask].astype(np.float32);luma=values@np.array([.2126,.7152,.0722],dtype=np.float32)
    return dict(result,bbox=[int(xs.min()),int(ys.min()),int(xs.max())+1,int(ys.max())+1],
                mean_rgb=[float(x) for x in values.mean(axis=0)],mean_luma=float(luma.mean()),
                near_black_fraction=float((values.max(axis=1)<8).mean()))


def validate_output(path):
    root=Path(__file__).resolve().parents[3]/'.scratch/demo-upgrader'
    if not path.is_absolute() or '..' in path.parts or not path.is_relative_to(root) or path.exists():
        raise ValueError('Fresh numeric report on Dockcase required')
    for parent in (path.parent,*path.parent.parents):
        if os.lstat(parent).st_file_attributes&0x400:raise ValueError('Reparse output ancestor')


def consume(stream,width,height,pixel_format,limit,save):
    size=width*height*4;report=dict(schema='inmemory-render-matte-measurements.v1',
        width=width,height=height,pixel_format=pixel_format,state='reading',received_frames=0,
        measured_frames=[],raw_image_files_written=0,video_files_written=0)
    started=time.monotonic();save(report)
    while True:
        frame=bytearray()
        while len(frame)<size:
            part=stream.read(size-len(frame))
            if not part:break
            frame.extend(part)
        if not frame:break
        if len(frame)!=size:
            report.update(state='truncated',partial_bytes=len(frame));save(report);return report
        report['received_frames']+=1
        if len(report['measured_frames'])<limit:
            report['measured_frames'].append(measure(frame,width,height,pixel_format))
            save(report)
    report.update(state='complete',elapsed_seconds=round(time.monotonic()-started,3));save(report)
    return report


def replace_when_available(temporary,destination,timeout=.5):
    """Windows readers can briefly prevent replacement of numeric JSON.

    Keep raw pixels in RAM while retrying this specific sharing failure;
    a persistent access failure still terminates the capture.
    """
    deadline=time.monotonic()+timeout
    while True:
        try:
            os.replace(temporary,destination)
            return
        except PermissionError:
            if time.monotonic()>=deadline:raise
            time.sleep(.005)


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--width',type=int,required=True);parser.add_argument('--height',type=int,required=True)
    parser.add_argument('--format',choices=['rgba','bgra'],required=True);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--frames',type=int,choices=range(1,9),default=4)
    args=parser.parse_args();validate_output(args.out)
    if not (16<=args.width<=2048 and 16<=args.height<=1080):raise ValueError('Bounded capture dimensions required')
    def save(report):
        temporary=args.out.with_suffix('.json.tmp');temporary.write_text(json.dumps(report,indent=2)+'\n')
        replace_when_available(temporary,args.out)
    result=consume(sys.stdin.buffer,args.width,args.height,args.format,args.frames,save)
    return 0 if result['state']=='complete' and result['measured_frames'] else 1


if __name__=='__main__':raise SystemExit(main())
