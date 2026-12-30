"""Smoke the release path using only synthetic clocks and PCM."""
import json
import unittest
import wave
from unittest.mock import patch

import numpy as np

import pause_edit
import pause_master
import studio
import test_continuous


class Polished(unittest.TestCase):
    def setUp(self):
        self.mock = test_continuous.Story()
        self.addCleanup(self.mock.doCleanups)
        self.mock.setUp()
        self.mock.args.remove('--continuous')
        self.mock.args.append('--polish')
        # Long intra-sentence pause and a long break before the closing shot.
        words = self.mock.events[0]['words']
        source = self.mock.pcm
        for at in (len(words)-17, 31):
            index = round(words[at]['startTime']*24000)
            source = np.concatenate([source[:index],np.zeros(48000,dtype='<i2'),source[index:]])
            for item in words[at:]:
                item['startTime'] += 2
                item['endTime'] += 2
        self.raw = source.tobytes()
        self.mock.pcm = source
        self.decode = patch('doubao_timing._decode',return_value=source)
        self.decode.start()
        self.addCleanup(self.decode.stop)

    def test_polish_requires_doubao_and_no_retakes(self):
        for flags in (['--polish'], ['--polish','--mode','doubao','--retakes','1']):
            with self.assertRaises(SystemExit):
                studio.arguments(['新稿']+flags)

    def test_whole_take_single_request_and_reversible(self):
        p = self.mock.run_preview()
        record = json.loads((p/'停连记录.json').read_bytes())
        self.assertTrue(record['verified'])
        self.assertTrue(record['cuts'])
        self.assertEqual(record['new_api'],1)
        self.assertTrue((p/'停连台.html').exists())
        self.assertIn('停连台.html',(p/'连读台.html').read_text(encoding='utf-8'))
        with wave.open(str(p/'原声.wav'),'rb') as w:
            self.assertEqual(w.readframes(w.getnframes()),self.raw)
        master = pause_master.replay(self.raw,record['cuts'])
        with wave.open(str(p/'build/narration.wav'),'rb') as w:
            self.assertEqual(w.readframes(len(master)//2),master)
            self.assertLess(w.getnframes()-len(master)//2,1000)
        proof=json.loads((p/'配音凭证.json').read_bytes())
        self.assertEqual(proof['cuts'],record['cuts'])
        self.assertEqual(len({r['request_id'] for r in proof['shots']}),1)
        self.assertEqual(proof['new_api'],1)
        self.assertTrue(proof['all_new_api'])
        data=json.loads((p/'连读记录.json').read_bytes())
        self.assertTrue(data['edits_verified'])
        self.assertEqual(data['alignments'],{'word':8})
        self.assertEqual(data['shots'][-1]['end_sample'],len(master)//2)
        self.assertTrue(all(r['alignment']=='word' for r in data['shots']))
        t=json.loads((p/'build/timeline.json').read_bytes())
        new_raw=bytearray((p/'原声.wav').read_bytes())
        new_raw[-1]^=1
        (p/'原声.wav').write_bytes(new_raw)
        with self.assertRaises(ValueError):
            pause_master.publish(p,t,True,data,master)
        # No second bill when only changing the local edit.
        q=self.mock.root/'again'
        base=[x for x in self.mock.args if x!='--polish']
        self.assertEqual(studio.main(['故事','--preview','--continuous']+base+
                                     ['--resume-batch','offline','-o',str(q)]),0)
        with wave.open(str(q/'build/narration.wav'),'rb') as w:
            self.assertEqual(w.readframes(len(self.raw)//2),self.raw)
        self.mock.post.assert_called_once()

    def test_discard_unexplained_sample_changes(self):
        optimize=pause_edit.optimize
        def altered(*args,**kwargs):
            pcm,events,r=optimize(*args,**kwargs)
            pcm[123]^=1
            return pcm,events,r
        with patch.object(pause_edit,'optimize',side_effect=altered):
            p=self.mock.run_preview()
        record=json.loads((p/'停连记录.json').read_bytes())
        self.assertTrue(record['warnings'])
        self.assertFalse(record['cuts'])
        self.assertEqual(record['edited_pcm_sha256'],record['original_pcm_sha256'])
        self.assertFalse(any(k['action']=='trim' for k in record['pauses']))

    def test_no_timestamps_never_cut(self):
        self.mock.post.return_value=(b'DUMMY',[])
        p=self.mock.run_preview()
        r=json.loads((p/'停连记录.json').read_bytes())
        self.assertTrue(r['warnings'])
        self.assertFalse(r['removed_samples'])
        self.assertEqual(r['original_pcm_sha256'],r['edited_pcm_sha256'])

    def test_edit_list_rejects_overlap_and_out_of_bounds(self):
        for cuts in ([[1,3],[2,4]],[[0,3]],[[4,1]],[[1,999999999]],[[True,2]]):
            with self.assertRaises(ValueError):
                pause_master.replay(self.raw,cuts)
