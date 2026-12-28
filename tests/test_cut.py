"""Public regression tests. Every fixture is synthesized in a temporary directory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import art
import cut
import plan
import foley

class Edit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.out=self.base/'build'
        self.src=self.base/'project.json'

    def test_autoplan(self):
        txt=self.base/'sample.txt'
        txt.write_text('# 我的小故事\n朋友发来一条消息。\n过了五分钟。',encoding='utf-8')
        self.assertEqual([s['kind'] for s in plan.plan(plan.project(txt))],['chat','clock'])
        self.assertEqual(plan.decide(dict(text='例子',items=['A'],values=[1]))[0],'bars')

    def test_captions(self):
        c=plan.captions(dict(text='你好。晚安。',captions=['你好。','晚安。'],marks=[0.05,1.1]),
                        dict(start_frame=24,end_frame=96,speech_end=3.6),[],24)
        self.assertEqual(c[1]['start'],2.1)
        self.assertEqual(c[1]['start'],c[0]['end'])
        self.assertEqual(plan.stamp(3600.41),'01:00:00,410')

    def test_invalid_project(self):
        with self.assertRaises(ValueError):plan.plan({'channel':'','scenes':[dict(text='试',kind='other')]})
        with self.assertRaises(ValueError):plan.plan({'channel':'','scenes':[dict(text='试',values=[-1],items=['A'])]})
        self.src.write_text('{"scenes":[]}',encoding='utf-8')
        with self.assertRaises(ValueError):plan.project(self.src)
        with self.assertRaises(ValueError):cut.local(self.base,'../private.png')

    def test_full_edit(self):
        picture=self.base/'image.png'
        Image.new('RGB',(180,240),'red').save(picture)
        with wave.open(str(self.base/'voice.wav'),'wb') as v:
            v.setparams((1,2,24000,0,'NONE','NONE'))
            v.writeframes(bytes(48000))
        scenes=[dict(text='你好',image='image.png',start=0,end=.5,pause=0),
                dict(text='晚安',kind='moon',start=.5,end=1,pause=0,
                     effects=[{'at':.1,'name':'click','duration':.1}])]
        data={'title':'问候','track':'voice.wav','scenes':scenes}
        self.src.write_text(json.dumps(data),encoding='utf-8')
        result=cut.run(self.src,self.out,height=720)
        self.assertEqual(result['frames'],24)
        self.assertTrue((self.out/'mix.wav').exists())
        for f in ('film.mp4','cover.jpg','storyboard.jpg','timeline.json','subtitles.srt'):
            self.assertGreater((self.out/f).stat().st_size,0)
        parts=list((self.out/'.segments').glob('*.mp4'))
        self.assertEqual(len(parts),2)
        scenes[1]['heading']='新标题'
        self.src.write_text(json.dumps(data),encoding='utf-8')
        cut.run(self.src,self.out,height=720)
        self.assertEqual(len(list((self.out/'.segments').glob('*.mp4'))),3)
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(self.out/'film.mp4'),'-f','null','-'],check=True)

    def test_short_silence(self):
        p=self.base/'hi.txt'
        p.write_text("嗨。",encoding="utf-8")
        report=cut.run(p,self.out,mode="silent",height=720)
        self.assertLess(report["frames"],72)
        self.assertTrue((self.out/"film.mp4").is_file())

    def test_cue_bounds(self):
        with wave.open(str(self.base/'voice.wav'),'wb') as v:
            v.setparams((1,2,24000,0,'NONE','NONE'))
            v.writeframes(bytes(48000))
        with self.assertRaises(ValueError):
            foley.mix(self.base/'voice.wav',[dict(effects=[dict(at=3,name='tick')])],[dict(start_frame=0,end_frame=24)],24)

if __name__=='__main__':unittest.main()
