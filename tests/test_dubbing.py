"""Directed speech without installed voices, ONNX, network access or a sound device."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import wave

import numpy as np

import dubbing
import plan
import voice_model


def scene(**options):
    return dict(text='灯塔亮了。天黑了。', captions=['灯塔', '亮了', '天黑了'],
                delivery=dict(tone='clear'), **options)


def compile_one(shot, **options):
    return dubbing.compile_plan(dict(dubbing=options, scenes=[shot]))


class DirectionTest(unittest.TestCase):
    def test_legacy_opt_in_and_overrides(self):
        old = dict(scenes=[dict(text='旧镜头。')])
        original = deepcopy(old)
        self.assertIsNone(dubbing.compile_plan(dubbing.configure(old)))
        first = dubbing.configure(old, mode='auto', style='story', speaker=3)
        second = dubbing.configure(first, style='talk', speaker=102)
        self.assertEqual((first['dubbing']['style'], first['dubbing']['speaker']), ('story', 3))
        self.assertEqual(dubbing.compile_plan(second)['sid'], 102)
        self.assertIsNone(dubbing.compile_plan(dubbing.configure(second, mode='off')))
        self.assertEqual(old, original)

    def test_default_style_and_tone(self):
        for mode, style in [('research', 'explain'), ('math', 'explain'), ('story', 'story'), ('', 'talk')]:
            with self.subTest(mode=mode):
                data = dict(editorial=dict(mode=mode), dubbing={}, scenes=[
                    dict(text='灯塔呢？原来在这里。', captions=['灯塔呢', '原来在这里'])])
                config = dubbing.compile_plan(data)
                self.assertEqual((config['style'], config['sid']), (style, dubbing.DEFAULTS[style]))
                self.assertEqual([g['key'] for g in config['items'][0]['groups']], ['curious', 'surprise'])

    def test_source_audio_and_manual_timing_are_protected(self):
        for field in ('track', 'audio', 'video', 'marks', 'start', 'end', 'caption_start', 'caption_end'):
            data = dict(dubbing={}, scenes=[scene(), scene()])
            target = data if field == 'track' else data['scenes'][1]
            target[field] = 0
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, '录音|原声'):
                dubbing.compile_plan(data)
            self.assertIsNone(dubbing.compile_plan(dubbing.configure(data, mode='off')))

    def test_invalid_profile_and_reading_hints(self):
        for options in [None, dict(mode='local'), dict(style='shout'), dict(volume=2),
                        dict(speaker=True), dict(speaker=2), dict(speaker=103), dict(speaker='89'),
                        dict(speed=.84), dict(speed=1.19), dict(speed=True), dict(speed=float('nan')),
                        dict(readings=[]), dict(readings={'行':'háng'}), dict(readings={'行':'银行'}),
                        dict(readings={'行'*13:'航'*13}), dict(readings={chr(0x4e00+i):'行' for i in range(51)})]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                dubbing.configure(dict(dubbing=options))

    def test_invalid_direction_and_subtitles(self):
        for note in [dict(tone='loud'), dict(speed=.8), dict(reason='分\n行'), dict(focus=' '),
                     dict(cues={}), dict(pause_ms=0), dict(cues=[dict(cue=1),dict(cue=1)]),
                     *[dict(cues=[cue]) for cue in
                       [dict(cue=0), dict(cue=True), dict(cue=4), dict(cue=3, pause_ms=10),
                        dict(cue=1, speed=2), dict(cue=1, tone='bad'), dict(cue=1, gain=30),
                        *[dict(cue=2, pause_ms=t) for t in (-1, 1201, True, .5)]]]]:
            with self.subTest(note=note), self.assertRaises(ValueError):
                compile_one(dict(scene(), delivery=note))
        for shot in [dict(text='灯塔。', captions=['灯', '。', '塔']),
                     dict(text='灯塔亮了。', captions=['灯塔灭了']),
                     dict(text='1.2米。', captions=['1', '2米']),
                     dict(text='灯塔'*47, captions=['灯塔']*47)]:
            with self.subTest(shot=shot), self.assertRaises(ValueError):
                compile_one(shot)

    def test_caption_wrap_is_not_a_breath_and_override_is_local(self):
        shot = scene()
        item = compile_one(shot)['items'][0]
        self.assertEqual(item['starts'], [0, 2, 5])
        self.assertEqual([g['text'] for g in item['groups']], ['灯塔亮了。', '天黑了。'])
        shot['delivery'].update(focus='未采用', cues=[dict(cue=2, tone='warm', focus='亮', speed=.9)])
        item = compile_one(shot)['items'][0]
        self.assertEqual([g['key'] for g in item['groups']], ['clear', 'warm', 'clear'])
        self.assertEqual([g['focus'] for g in item['groups']], ['', '亮', ''])
        self.assertIn('未采用', ''.join(item['warnings']))
        self.assertEqual(''.join(g['text'] for g in item['groups']), shot['text'])

    def test_long_clause_breaks_preserve_every_character(self):
        text = '灯塔的光在海面上慢慢扫过，远处的船还在等着它。'
        item = compile_one(dict(text=text, captions=[text]))['items'][0]
        self.assertEqual([g['text'] for g in item['groups']], ['灯塔的光在海面上慢慢扫过，', '远处的船还在等着它。'])


def synthetic_voice():
    # A half-second take. A new subtitle starts at 300 ms inside the first phrase.
    raw = np.full(12000, .1, dtype=np.float32)
    raw[2400:3600] = 0  # preserve the internal 50 ms of quiet samples
    engine = Mock(names={'89': '测试音色'})
    engine.take.return_value = raw, {0:0, 1:1200, 2:7200}
    return engine


class TakeTest(unittest.TestCase):
    def test_focus_lifts_only_target_and_register_keeps_subtitles_aligned(self):
        def render(tone, focus=''):
            shot = dict(text='灯塔亮了。', captions=['灯塔', '亮了'],
                        delivery=dict(tone=tone, focus=focus))
            cfg = compile_one(shot, speaker=89)
            engine = synthetic_voice()
            # Isolate gain changes from content, and mark a polarity change at 300 ms.
            raw = np.full(12000, .1, dtype=np.float32)
            raw[7200:] *= -1
            engine.take.return_value = raw, {0:0, 1:2400, 2:7200, 3:9600}
            pcm, detail = dubbing.perform(engine, cfg, cfg['items'][0])
            onset = np.flatnonzero(pcm < 0)[0]
            self.assertAlmostEqual((detail['marks'][1] + .04)*24000, onset, delta=2)
            return pcm

        neutral, focused = render('clear'), render('clear', '塔')
        self.assertEqual(focused[500], neutral[500])
        self.assertGreater(focused[4500], neutral[4500])
        self.assertEqual(focused[-500], neutral[-500])
        self.assertLess(len(render('curious')), len(neutral))
        self.assertGreater(len(render('firm')), len(neutral))

    def test_sample_exact_gaps_and_original_script(self):
        for ms in (0, 237, 1200):
            with self.subTest(ms=ms):
                shot = scene()
                shot['delivery']['cues'] = [dict(cue=2, pause_ms=ms)]
                original = deepcopy(shot)
                readings = {'亮':'量'}
                cfg = compile_one(shot, speaker=89, readings=readings)
                engine = synthetic_voice()
                pcm, detail = dubbing.perform(engine, cfg, cfg['items'][0])
                self.assertEqual(shot, original)
                self.assertEqual([c.args[0] for c in engine.take.call_args_list], ['灯塔亮了。', '天黑了。'])
                self.assertEqual(engine.take.call_args.args[3], readings)
                rows = detail['phrases']
                self.assertEqual(''.join(r['text'] for r in rows), shot['text'])
                self.assertEqual([r['pause_ms'] for r in rows], [ms, 0])
                self.assertEqual(len(pcm), 24000 + ms*24)
                self.assertEqual(rows[1]['start'], (500 + ms)/1000)
                self.assertFalse(pcm[2400:3600].any())
                self.assertFalse(pcm[12000:12000 + ms*24].any())
                self.assertTrue(pcm[11500] and pcm[12500 + ms*24])
                self.assertEqual(detail['marks'], [0, .26, (460 + ms)/1000])

    def test_trimmed_leading_padding_shifts_token_starts(self):
        engine = synthetic_voice()
        raw, starts = engine.take.return_value
        engine.take.return_value = np.pad(raw, 2400), {k:v+2400 for k,v in starts.items()}
        cfg = compile_one(scene(), speaker=89)
        pcm, detail = dubbing.perform(engine, cfg, cfg['items'][0])
        # The trimmer retains 25 ms at the front, subtitles lead speech by 40 ms.
        self.assertEqual(detail['marks'][1], .285)
        self.assertEqual(pcm[0], 0)
        self.assertEqual(pcm[-1], 0)
        self.assertLess(np.abs(pcm.astype(int)).max(), 32767)

    def test_timeline_caption_and_report_use_shot_relative_onsets(self):
        shots = [scene(pause=.2), scene()]
        cfg = dubbing.compile_plan(dict(scenes=shots, dubbing=dict(speaker=89)))
        with TemporaryDirectory() as tmp, patch.object(voice_model, 'Engine', return_value=synthetic_voice()):
            base = Path(tmp)
            out = base/'build'
            out.mkdir()
            timeline, path = dubbing.prepare(shots, out, 24, cfg)
            previous, current = timeline
            self.assertEqual(previous['end_frame'], current['start_frame'])
            start = current['start_frame']/24
            cues = plan.captions(shots[1], current, [], 24)
            self.assertEqual(cues[1]['start'], round(start+.26, 3))
            with wave.open(str(path)) as wav:
                self.assertEqual(wav.getparams()[:3], (1,2,24000))
                self.assertEqual(wav.getnframes(), current['end_frame']*1000)
                pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2')
            self.assertFalse(pcm[round(previous['speech_end']*24000):current['start_frame']*1000].any())
            info = dict(title='灯塔', fps=24, frames=current['end_frame'],
                        scenes=[dict(s, timing=tm) for s,tm in zip(shots,timeline)])
            dubbing.report(base, info, preview=True)
            report = json.loads((base/'voice.json').read_text(encoding='utf-8'))
            self.assertEqual(report['summary'], dict(shots=2, phrases=4, sounds=0, breaks=2))
            self.assertAlmostEqual(report['shots'][1]['phrases'][0]['start'], start, places=6)
            self.assertEqual(current['delivery']['phrases'][0]['start'], 0)
            info['scenes'][1]['text'] = '换掉的稿件'
            with self.assertRaisesRegex(ValueError, '采用稿'):
                dubbing.report(base, info, preview=True)

    def test_unusable_audio_never_replaces_last_good_take(self):
        shots = [scene(), scene()]
        cfg = dubbing.compile_plan(dict(scenes=shots, dubbing=dict(speaker=89)))
        for bad in [(np.zeros(12000), {0:0}), (np.ones(1200), {0:0}),
                    (np.ones(12000), {0:0}), (np.ones(12000), {0:0, 2:10})]:
            engine = synthetic_voice()
            good = engine.take.return_value
            engine.take.side_effect = [good, good, bad, good]
            with self.subTest(samples=len(bad[0]), starts=bad[1]), TemporaryDirectory() as tmp, \
                    patch.object(voice_model, 'Engine', return_value=engine):
                base = Path(tmp)
                old = base/'narration.wav'
                old.write_bytes(b'last good take')
                with self.assertRaisesRegex(ValueError, '第 2 镜'):
                    dubbing.prepare(shots, base, 24, cfg)
                self.assertEqual(list(base.iterdir()), [old])
                self.assertEqual(old.read_bytes(), b'last good take')


class ModelTest(unittest.TestCase):
    def test_boundary_tokens_and_first_phone_onsets(self):
        engine = voice_model.Engine.__new__(voice_model.Engine)
        engine.frontend, engine.net, engine.bank = Mock(), Mock(), np.zeros((4,3,256))
        engine.frontend.encode.return_value = [11,12,13], [0,0,1]
        ticks = np.array([2,3,1,2,2])
        engine.net.run.return_value = np.zeros(6000), ticks
        _, starts = engine.take('灯塔', 3, 1., {})
        self.assertEqual(starts, {0:1200, 1:3600})
        inputs = engine.net.run.call_args.args[1]
        self.assertEqual(inputs['tokens'].tolist(), [[0,11,12,13,0]])
        self.assertEqual(inputs['style'].shape, (1,256))
        for bad in [(np.zeros(6001), ticks), (np.full(6000,np.nan), ticks),
                    (np.zeros(6000), np.array([2,3,0,3,2])), (np.zeros(6000), np.array([5,5]))]:
            engine.net.run.return_value = bad
            with self.subTest(ticks=bad[1]), self.assertRaises(RuntimeError):
                engine.take('灯塔', 3, 1., {})

    def test_offline_checks_never_install_or_replace_with_corrupt_files(self):
        files = {'model.int8.onnx':b'model', 'voices.bin':b'voices'}
        digests = {name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
        with TemporaryDirectory() as tmp, patch.object(voice_model, 'FILES', digests), \
                patch.object(voice_model.subprocess, 'run', side_effect=AssertionError('offline')):
            target = Path(tmp)/'model'
            archive = Path(tmp)/'tiny.tar.bz2'
            with self.assertRaises(RuntimeError):
                voice_model.checked(target)
            for valid in (True, False):
                with tarfile.open(archive, 'w:bz2') as tar:
                    payload = dict(files, unused=b'ignored')
                    if not valid:
                        payload['voices.bin'] = b'broken'
                    for name,data in payload.items():
                        entry = tarfile.TarInfo(voice_model.NAME+'/'+name)
                        entry.size = len(data)
                        tar.addfile(entry, io.BytesIO(data))
                with patch.multiple(voice_model, ARCHIVE_SIZE=archive.stat().st_size,
                                    ARCHIVE_SHA=hashlib.sha256(archive.read_bytes()).hexdigest()):
                    if valid:
                        voice_model.extract(archive,target)
                        self.assertFalse((target/'unused').exists())
                        archive.write_bytes(bytes(archive.stat().st_size))
                    with self.assertRaises(RuntimeError):
                        voice_model.extract(archive,target)
                    self.assertEqual(voice_model.checked(target), target)
            (target/'voices.bin').write_bytes(b'broken')
            with self.assertRaises(RuntimeError):
                voice_model.checked(target)
