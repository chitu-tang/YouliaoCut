"""No fabricated faults in examples. Test failure and recovery with small private fixtures."""
from copy import deepcopy
from pathlib import Path
import contextlib
import io
import json
import sys
import tempfile
import unittest
import wave
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import cut
import director
import motion
import review
import review_motion
import studio
import tts_local


def timed():
    group=dict(op='circle',x=410,y=320,r=22,
               motion=dict(type='pop',cue=[1,1],part=[0,.03]))
    scene=dict(draw=[group],kind='diagram',number=1,text='走吧',
               timing=dict(start_frame=0,end_frame=73,mode='local',speech_end=3.0),
               cues=[dict(start=0,end=3,text='走吧')],transition_frames=10)
    motion.bind(scene,scene['timing'],scene['cues'],24)
    return dict(scenes=[scene],frames=73,fps=24)


class Review(unittest.TestCase):
    def test_retime_and_hold(self):
        for interval,code in [([0,.03],'motion_join'),([.5,.53],'motion_short'),
                              ([.7,1],'motion_hold')]:
            info=timed()
            scene=info['scenes'][0]
            scene['draw'][0]['motion']['part']=interval
            motion.bind(scene,scene['timing'],scene['cues'],24)
            items=review_motion.inspect(info,None)
            self.assertEqual([row['code'] for row in items],[code])
            copy=review._edit(info,[dict(row,domain='motion') for row in items])
            self.assertFalse(review_motion.inspect(copy,None))
            self.assertEqual(info['scenes'][0]['draw'][0]['motion']['part'],interval)
            review._guard(info,copy)

    def test_separate_layers(self):
        info=timed()
        s=info['scenes'][0]
        s['draw'].append(deepcopy(s['draw'][0]))
        a,b=review_motion.inspect(info,None)
        self.assertNotEqual(a['message'],b['message'])
        self.assertNotEqual(a['key'],b['key'])

    def test_protected_asset_and_speech(self):
        info=timed()
        s=info['scenes'][0]
        s.update(protected=[[0]],draw=[dict(op='group',children=s['draw'])])
        self.assertFalse(review_motion.inspect(info,None)[0]['fix'])
        for modify in (lambda t:t['draw'][0]['children'][0].update(x=0),
                       lambda t:t['cues'][0].update(text='偷换'),
                       lambda t:t['timing'].update(end_frame=99),
                       lambda t:t.update(channel='署名')):
            alt=deepcopy(info)
            modify(alt['scenes'][0])
            with self.assertRaises(ValueError):review._guard(info,alt)

    def test_modes(self):
        d=json.loads((ROOT/'examples/flight.json').read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):
            director.unpack(json.dumps(dict(d,auto_review='force')))
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            studio.arguments(['--preview','--review','off','题目'])
        self.assertEqual(studio.arguments(['--quick','--review','report']).review,'report')

    def test_guard_volume_and_clipping(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a.wav',Path(tmp)/'b.wav'
            with wave.open(str(a),'wb') as f:
                f.setparams((1,2,24000,0,'NONE','NONE'))
                f.writeframes((21000).to_bytes(2,'little')*24000)
            row=dict(timing=dict(mode='local',end_frame=24),review_gain_db=6)
            with self.assertRaises(ValueError):review._level(a,b,[row],24)
            row.update(review_gain_db=-3)
            review._level(a,b,[row],24)
            with wave.open(str(b),'rb') as f:
                self.assertAlmostEqual(int.from_bytes(f.readframes(1),'little'),14867,delta=2)
                self.assertEqual(f.getnframes(),24000)
            row['timing']['mode']='audio'
            with self.assertRaises(ValueError):review._level(a,b,[row],24)

    def test_reject_new_or_persistent_findings(self):
        item=dict(shot=2,severity='warn',code='a')
        self.assertFalse(review._judge({'a':item},{'a'},{}))
        self.assertEqual(review._judge({'a':item},{'a'},{'a':item}),{2})
        self.assertEqual(review._judge({'a':item},{'a'},{'b':dict(item,shot=3)}),{3})
        self.assertEqual(review._judge({'a':item},{},{'a':dict(item,severity='error')}),{2})

    def test_failed_candidate_keeps_original(self):
        info=timed()
        info['height']=720
        issue=dict(review_motion.inspect(info,None)[0],domain='motion')
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'job'
            (folder/'build/.segments').mkdir(parents=True)
            for name in ('film.mp4','timeline.json','subtitles.srt','narration.wav'):
                (folder/'build'/name).write_bytes(b'unchanged')
            with patch.object(review,'_inspect',return_value=(info,{'a':issue})), \
                    patch.object(cut,'run',side_effect=RuntimeError('codec error')), \
                    patch.object(review.review_view,'write'):
                final,_,summary=review.process({},folder,info,dict(sha256='test',captions=1),None,mode='auto')
            self.assertEqual(final,info)
            self.assertEqual(summary['reverted'],1)
            self.assertEqual((folder/'build/film.mp4').read_bytes(),b'unchanged')
            self.assertEqual((folder/'review/initial.mp4').read_bytes(),b'unchanged')
            data=json.loads((folder/'review.json').read_bytes())
            self.assertFalse(data['changes'])
            self.assertFalse(data['attempts'][0]['accepted'])

    def test_actual_film_and_report_only(self):
        if not (tts_local.DIRECTORY/tts_local.MODEL).is_file():self.skipTest('无本地音色')
        d=json.loads((ROOT/'examples/flight.json').read_text(encoding='utf-8'))
        d['title']='安全显示 </script>'
        d['scenes'][1]['draw'].append(dict(op='text',text='送信',size=29,x=250,y=220,fill='cream'))
        with tempfile.TemporaryDirectory() as tmp:
            folder=studio.build('信',d,Path(tmp)/'auto',mode='local',height=720)
            rpt=json.loads((folder/'review.json').read_bytes())
            self.assertGreater(rpt['summary']['fixed'],0)
            self.assertIn('visual_small',[r['code'] for r in rpt['issues'] if r['status']=='fixed'])
            self.assertEqual(rpt['initial']['sha256'],cut.digest(folder/'review/initial.mp4'))
            self.assertEqual(rpt['final_sha256'],cut.digest(folder/'build/film.mp4'))
            self.assertNotEqual(rpt['initial']['sha256'],rpt['final_sha256'])
            self.assertNotIn('安全显示 </script>',(folder/'审片台.html').read_text(encoding='utf-8'))
            other=studio.build('信',d,Path(tmp)/'report',mode='local',height=720,review_mode='report')
            rpt=json.loads((other/'review.json').read_bytes())
            self.assertFalse(rpt['attempts'])
            self.assertFalse(rpt['changes'])
            self.assertEqual(rpt['initial']['sha256'],rpt['final_sha256'])
            self.assertTrue(rpt['remaining'])
