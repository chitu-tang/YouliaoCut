"""Offline review handoff. No synthesis, network or browser required."""
from pathlib import Path
import json
import tempfile
import unittest
import wave

import listening_desk


class ListeningDeskTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root/'project'
        (self.out/'takes').mkdir(parents=True)
        self.row = dict(shot=1, text='想去哪里？', emotion='好奇', instruction='轻轻地问',
                        before='takes/01.wav', after='takes/01.wav', candidate=None,
                        findings=[], remaining=[], actions=[], decision='保持原读法',
                        result='kept', start=0, end=1, source='api', candidate_source=None,
                        removed_ms=0)
        self.report = dict(title='试音', engine='演示', preview=False, shots=[self.row])
        self.wav(self.out/'takes/01.wav')

    def wav(self, file, channels=1):
        with wave.open(str(file), 'wb') as w:
            w.setparams((channels, 2, 24000, 0, 'NONE', ''))
            w.writeframes(b'\0\0\0\x80'*12000*channels)

    def desk(self):
        listening_desk.write(self.out, self.report)
        html=(self.out/'审听台.html').read_text(encoding='utf-8')
        self.assertEqual(json.loads((self.out/'审听记录.json').read_bytes()), self.report)
        def block(name):
            return json.loads(html.split('id="'+name+'">',1)[1].split('</script>',1)[0])
        self.assertEqual(block('data'), listening_desk._display(self.report))
        return block('media'), html

    def test_fresh_no_retake(self):
        media, html = self.desk()
        self.assertFalse(media['film'])
        a = media['tracks'][0]
        self.assertIsNone(a['candidate'])
        self.assertEqual(a['before'], a['after'])
        self.assertEqual(a['before']['seconds'], 1)
        self.assertEqual(a['before']['peaks'], [32768]*160)
        self.assertIn('href="审听记录.json"', html)
        self.assertNotIn('href="配音凭证.json"', html)
        self.assertNotIn(str(self.out), html)

    def test_candidate_rejected_and_prompt(self):
        self.wav(self.out/'takes/新 #%.wav')
        self.row.update(candidate='takes\\新 #%.wav', candidate_source='api',
                        decision='保留初配', result='reverted',
                        mood=dict(label='平静', confidence=.69),
                        findings=[dict(level='retake', reason='有明显停顿', start=.2, end=.5)])
        (self.out/'build').mkdir()
        (self.out/'build/film.mp4').touch()
        (self.out/'配音凭证.json').touch()
        media, html = self.desk()
        self.assertTrue(media['film'])
        self.assertIn('href="配音凭证.json"', html)
        self.assertEqual(media['tracks'][0]['candidate']['src'], 'takes/%E6%96%B0%20%23%25.wav')
        self.report['preview'] = True
        self.assertFalse(self.desk()[0]['film'])

    def test_no_markup_and_no_remote_media(self):
        text='</script><img src=x onerror=alert(1)> __MEDIA__ __NAV__'
        self.row.update(text=text, actions=[text], final_mood=dict(label=text))
        self.report['title']=text
        media,html = self.desk()
        self.assertNotIn('</script><img', html)
        self.assertNotIn('innerHTML', html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn('fetch(', html)

    def test_only_display_fields_embedded(self):
        note=dict(code='gap', reason='句中断口', start=.3, end=.7,
                  level='fix', excerpt='句｜中')
        self.row.update(candidate='takes/01.wav', candidate_source='api',
                        original_take=dict(request_id='private-id'),
                        candidate_review=dict(findings=[note]),
                        candidate_mood=dict(label='平静', confidence=.53, scores={'平静':.53}))
        self.report['summary']={'retakes':1}
        _,html=self.desk()
        self.assertNotIn('private-id',html)
        self.assertNotIn('"scores"',html)
        row=listening_desk._display(self.report)['shots'][0]
        self.assertEqual(row['candidate_mood'],dict(label='平静', confidence=.53))
        self.assertEqual(row['candidate_findings'],[note])
        self.assertEqual(row['text'],self.row['text'])

    def test_reject_path_escape(self):
        self.wav(self.root/'elsewhere.wav')
        for path in ('../elsewhere.wav', '..\\elsewhere.wav', str(self.root/'elsewhere.wav'),
                     'https://invalid/1.wav', '//host/1.wav', 'file:///tmp/x.wav',
                     'data:audio/wav;base64,AAA', 'C:\\private.wav', 'bad\0.wav'):
            with self.subTest(path=path):
                self.row['candidate'] = path
                self.assertIsNone(self.desk()[0]['tracks'][0]['candidate'])

    def test_reject_external_symlink(self):
        self.wav(self.root/'elsewhere.wav')
        try:
            (self.out/'takes/out.wav').symlink_to(self.root/'elsewhere.wav')
        except OSError:
            self.skipTest('No symlink support')
        self.row['candidate']='takes/out.wav'
        self.assertIsNone(self.desk()[0]['tracks'][0]['candidate'])

    def test_missing_truncated_and_wrong_channels_keep_audit(self):
        file=self.out/'takes/01.wav'
        file.write_bytes(file.read_bytes()[:-8])
        self.wav(self.out/'takes/stereo.wav',2)
        self.row.update(candidate='takes/missing.wav',after='takes/stereo.wav')
        media, _ = self.desk()
        self.assertEqual(media['tracks'][0],dict(candidate=None,before=None,after=None))

    def test_invalid_numbers(self):
        self.row['start']=float('nan')
        with self.assertRaises(ValueError):
            listening_desk.write(self.out,self.report)
        self.assertFalse((self.out/'审听台.html').exists())
