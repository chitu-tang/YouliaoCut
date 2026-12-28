"""Verify the streaming pixel checks on known raw and encoded frame sequences."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_pixels as rp


def shot(n=48):
    return dict(number=1,timing=dict(start_frame=0,end_frame=n))


def frame():
    image=np.full((78,192),25,dtype='uint8')
    image[20:50,60:130]=182
    return image


def inspect(scene,images):
    return list(rp._measure(scene,24,iter(images)))


class Pixels(unittest.TestCase):
    def test_exclude_intro_join_outro_and_short_gaps(self):
        s=shot()
        base=frame()
        night=np.zeros_like(base)
        s.update(transition_frames=10,fade_out=.4)
        images=[night]*10+[base]*10+[night]*7+[base]*11+[night]*10
        self.assertEqual(inspect(s,images),[])

    def test_near_uniform_with_sparks_and_logo(self):
        s=shot()
        s['channel']='晚安'
        a=frame()
        sky=np.full_like(a,31)
        sky[:12,:92]=155
        sky[23::20,15::35]=201
        issues=inspect(s,[a]*10+[sky]*8+[a]*10+[sky]*10+[a]*10)
        row,=issues
        self.assertEqual(row['code'],'pixel_blank')
        self.assertEqual(row['observed']['frames'],10)
        self.assertEqual(row['observed']['last_frame'],37)
        original=deepcopy(s)
        rp.repair(dict(scenes=[s]),issues)
        self.assertEqual(s,original)
        self.assertEqual(row['fix'],'')
        json.dumps(issues,allow_nan=False)

    def test_flash_requires_both_neighbors(self):
        a=frame()
        b=np.full_like(a,255)
        row,=inspect(shot(),[a]*22+[b]+[a]*25)
        self.assertEqual((row['code'],row['frame']),('pixel_flash',22))
        self.assertEqual(inspect(shot(),[a]*24+[255-a]*24),[])

    def test_disappearance_only_for_long_visible_translation(self):
        a=frame()
        s=shot()
        self.assertEqual(inspect(s,[a]*48),[])
        s['draw']=[dict(op='circle',x=1150,y=350,r=150,motion=dict(type='slide',**{'from':[-510,0]}))]
        row,=inspect(s,[a]*48)
        self.assertEqual(row['code'],'pixel_still')
        self.assertEqual(inspect(s,[np.roll(a,i,axis=1) for i in range(48)]),[])
        s['draw'][0]['motion']['from']=[5,0]
        self.assertEqual(inspect(s,[a]*48),[])

    @unittest.skipUnless(shutil.which('ffmpeg'),'requires FFmpeg')
    def test_decode_real_film_ignore_subtitle_band_and_check_length(self):
        a=frame()
        with tempfile.TemporaryDirectory() as tmp:
            source=np.full((48,108,192),30,dtype='uint8')
            source[:,:78,:]=a
            source[11:20,:78,:]=32
            source[27,:78,:]=245
            source[32,84:,:]=255
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','gray',
                            '-s','192x108','-framerate','24','-i','pipe:0','-an','-c:v','libx264',
                            '-pix_fmt','yuv420p','-crf','12',str(Path(tmp)/'film.mp4')],
                           input=source.tobytes(),check=True)
            data=dict(scenes=[shot()],frames=48,fps=24)
            rows=rp.inspect(data,tmp)
            self.assertEqual([(r['code'],r['frame']) for r in rows],
                             [('pixel_blank',15),('pixel_flash',27)])
            data.update(scenes=[shot(49)],frames=49)
            with self.assertRaises(ValueError):
                rp.inspect(data,tmp)
