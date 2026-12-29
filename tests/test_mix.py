"""Offline policy, ranking, rendering boundaries and re-editability."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import director
import media_library
import mix


def plan(**kw):
    return dict(scenes=[dict(text='小鱼抬头',material=kw)])


def movie(*tags,kind='footage',sha='b'):
    return dict(sha256=sha*64,name='movie.mp4',title='一段实拍',tags=list(tags),kind=kind,
                start=0,duration=10,focus=[.5,.5],width=1920,height=1080,warnings=[])


class Selection(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.file=self.root/'橘猫_抬眼.jpg'
        im=Image.new('RGB',(960,540),'#346A89')
        im.paste('#ae6712',(20,20,400,350))
        im.save(self.file)
        self.note=Path(str(self.file)+'.json')
        self.meta=dict(title='橘猫',tags=['橘猫','眼神'],kind='photo',reviewed=True,source='自有',
                       author='测试',license='原创',sha256=media_library.digest(self.file))

    def write(self,**updates):
        self.note.write_text(json.dumps(dict(self.meta,**updates)),encoding='utf-8')

    def test_default_is_fail_closed_and_own_never_overrides(self):
        self.assertFalse(media_library.scan(self.root)[0])
        self.assertTrue(media_library.scan(self.root,True)[0])
        for updates in [dict(reviewed=False),dict(reviewed=1),dict(author=''),dict(license='CC BY-ND 4.0'),
                        dict(license='CC BY-NC-SA 3.0'),dict(sha256='a'*64),dict(sha256=None)]:
            self.write(**updates)
            self.assertFalse(media_library.scan(self.root,True)[0])
        self.write()
        self.assertTrue(media_library.scan(self.root)[0])
        self.file.write_bytes(self.file.read_bytes()+b'x')
        self.assertFalse(media_library.scan(self.root,True)[0])

    def test_no_symlink_or_recursive_reads(self):
        inner=self.root/'in'
        inner.mkdir()
        try:
            (inner/'outside.jpg').symlink_to(self.file)
        except OSError:
            self.skipTest('当前用户不能建立符号链接')
        self.assertFalse(media_library.scan(inner,True)[0])
        self.note.symlink_to(self.file)
        self.assertFalse(media_library.scan(self.root,True)[0])

    def test_action_not_deduced_from_subject(self):
        self.write()
        d,r=mix.compose(plan(query='橘猫抬爪'),self.root)
        self.assertNotIn('_media',d['scenes'][0])
        self.assertEqual(r['tasks'][0]['kind'],'ai_video')
        self.assertIn('抬爪',r['tasks'][0]['tags'])
        for cand in (movie('橘猫'),movie('橘猫','抬爪')):
            pool=mix.ranked({'text':''},{'must':['橘猫']},'橘猫抬爪','footage',[cand],[],None)
            self.assertEqual(bool(pool),'抬爪' in cand['tags'])

    def test_location_conflict_and_explicit_exclusions(self):
        items=[movie('小鱼','游动','鱼缸'),movie('小鱼','游动','岸边',sha='c')]
        pool=mix.ranked({'text':'池塘里的小鱼'},{},'小鱼游动','footage',items,[],None)
        self.assertEqual(len(pool),1)
        self.assertEqual(pool[0][1],items[1])
        self.assertFalse(mix.ranked({'text':'池塘'},{'avoid':['岸边']},'小鱼游动','footage',items,[],None))

    def test_logic_and_facts(self):
        self.write(kind='ai_image')
        d=plan(query='橘猫',prefer='ai_image')
        self.assertTrue(mix.compose(d,self.root)[0]['scenes'][0].get('_media'))
        for role in ('fact','math'):
            d['scenes'][0]['role']=role
            self.assertFalse(mix.compose(d,self.root)[0]['scenes'][0].get('_media'))
        d=plan(query='橘猫')
        self.assertFalse(mix.compose(d,self.root)[0]['scenes'][0].get('_media'))

    def test_screen_is_never_cropped(self):
        self.write(kind='screen')
        d,_=mix.compose(plan(query='橘猫网页操作界面',look='moonlight',motion='push'),self.root)
        c=d['scenes'][0]['_media'][0]
        self.assertEqual((c['fit'],c['motion'],c['look']),('contain','still','natural'))

    def test_old_plans_need_no_metadata_modification(self):
        s={'text':'橘猫抬眼'}
        data={'scenes':[s]}
        selected,report=mix.compose(data,self.root,True)
        self.assertEqual(len(report['shots'][0]['selected']),1)
        self.assertNotIn('_media',s)
        target=self.root/'project'
        target.mkdir()
        mix.stage(selected,self.root,target)
        clip=selected['scenes'][0]['_media'][0]
        (target/clip['file']).write_bytes(b'x')
        with self.assertRaises(ValueError):
            mix.activate(selected['scenes'],target)

    def test_explicit_offsets_and_blank_repair(self):
        assets=[movie('橘猫'),movie('橘猫',sha='e')]
        assets[1]['name']='two.mp4'
        def check(path,kind,start):
            self.assertEqual(start,4)
            return dict(warnings=['起始画面接近纯色'] if path.name=='movie.mp4' else [])
        with patch.object(media_library,'scan',return_value=(assets,[])),patch.object(
                mix.media_render,'inspect_asset',side_effect=check) as inspect:
            d,r=mix.compose(plan(query='橘猫',**{'in':4}),self.root)
        self.assertEqual(inspect.call_count,2)
        self.assertEqual(r['repairs'][0]['discard'],'movie.mp4')
        self.assertEqual(d['scenes'][0]['_media'][0]['name'],'two.mp4')

    def test_actual_cuts_follow_visible_cues(self):
        s=dict(transition_frames=15,clips=[dict(warnings=[],start=0,duration=None,cue=1),
               dict(warnings=[],start=0,duration=.5,cue=2)])
        mix.sync(s,dict(start_frame=24,end_frame=80),[{},dict(start=2.015)],24)
        self.assertEqual(s['clips'][1]['first'],49)
        self.assertEqual(s['clips'][0]['last'],49)
        self.assertTrue(s['clips'][1]['warnings'])
        self.assertEqual(mix.cue_frame(48/24,24),48)
        self.assertEqual(s['transition_frames'],12)

    def test_multi_part_is_atomic(self):
        self.write()
        data=dict(scenes=[dict(text='猫和鱼',captions=['猫','和鱼'],material=[
            dict(query='橘猫',required=True),dict(query='金鱼',cue=2)])])
        d,r=mix.compose(data,self.root)
        self.assertNotIn('_media',d['scenes'][0])
        with self.assertRaises(ValueError):mix.explain(r)
        data['scenes'][0]['material'][0]['required']=False
        d,r=mix.compose(data,self.root)
        self.assertFalse(r['missing'])
        self.assertNotIn('_media',d['scenes'][0])

    def test_strict_requests(self):
        for intent in [dict(query='猫',path='../a'),dict(zoom=4),dict(focus=[0,2]),
                       dict(required=1),dict(cue=2),dict(prefer='file'),dict(id='../a'),
                       dict(look='cinema'),dict(must=['x']*35),[],[{},{}]]:
            with self.assertRaises((ValueError,TypeError)):mix.validate(dict(material=intent))
        for k in ('_media','clips'):
            data=json.loads((ROOT/'examples/moon-mix.json').read_text(encoding='utf-8'))
            data['scenes'][0][k]=[dict(file='../../secret')]
            with self.assertRaises(ValueError):director.unpack(json.dumps(data))

    def test_demo_requires_no_personal_media(self):
        d=director.unpack((ROOT/'examples/moon-mix.json').read_text(encoding='utf-8'))
        selected,report=mix.compose(d,ROOT/'examples/moon-media')
        self.assertFalse(report['rejected'])
        self.assertFalse(report['missing'])
        self.assertEqual(len(selected['scenes'][3]['_media']),2)
        self.assertEqual(selected['scenes'][1]['_media'][0]['kind'],'photo')
        self.assertNotIn('_media',selected['scenes'][5])

if __name__=='__main__':
    unittest.main()
