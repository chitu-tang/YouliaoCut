"""Mandarin frontend tests use an original tiny lexicon, no TTS installation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mandarin import Frontend


class MandarinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        d=Path(cls.tmp.name)
        words={
            '一':'ㄧ1','第':'ㄉㄧ4','次':'ㄘㄭ4','颗':'ㄎㄜ1','星':'ㄒ应1',
            '不':'ㄅㄨ4','够':'ㄍㄡ4','吗':'ㄇㄚ5','听':'ㄊ应1','过':'ㄍ我4',
            '长':'ㄓㄤ3','掌':'ㄓㄤ3','大':'ㄉㄚ4','常':'ㄔㄤ2','路':'ㄌㄨ4',
            '长路':'ㄔㄤ2ㄌㄨ4','看':'ㄎㄢ4','花':'ㄏ穵1','儿':'ㄦ2',
            '花儿':'ㄏ穵R1','眨':'ㄓㄚ3','眼':'言3','球':'ㄑ又2','转':'ㄓ万3',
            '落':'ㄌ我4','下':'ㄒ压4','落下':'ㄌㄚ4ㄒ压4','水':'ㄕ为3',
            '照片':'ㄓㄠ4ㄆ言1','一切':'ㄧ2ㄑㄝ4','钟面':'ㄓ中1ㄇ言4',
            '电扇':'ㄉ言4ㄕㄢ4','自转':'ㄗㄭ4ㄓ万4','旋转':'ㄒ元2ㄓ万3',
            '一会儿':'ㄧ2ㄏ为R4','未知':'❓','会':'ㄏ为4','得':'ㄉㄜ5',
            '非':'ㄈㄟ1','也':'ㄝ3','好':'ㄏㄠ3','走':'ㄗㄡ3',
        }
        tokens=sorted(set('12345,.!? həlOㄟ'+''.join(words.values()))-{'❓'})
        cls.reverse={i:t for i,t in enumerate(tokens,1)}
        (d/'tokens.txt').write_text(''.join(f'{t} {i}\n' for i,t in cls.reverse.items()),encoding='utf-8')
        (d/'lexicon-zh.txt').write_text(''.join(k+' '+' '.join(v)+'\n' for k,v in words.items()),encoding='utf-8')
        (d/'lexicon-us-en.txt').write_text('hello h ə l O\n',encoding='utf-8')
        cls.f=Frontend(d)

    def sound(self,text,readings=None):
        ids,offsets=self.f.encode(text,readings)
        self.assertEqual(len(ids),len(offsets))
        self.assertEqual(sorted(offsets),offsets)
        self.assertTrue(0<=offsets[0]<=offsets[-1]<len(text))
        return ''.join(self.reverse[x] for x in ids)

    def test_context_and_offsets(self):
        self.assertEqual(self.sound('一颗星，不够吗？'),'ㄧ4ㄎㄜ1ㄒ应1,ㄅㄨ2ㄍㄡ4ㄇㄚ5?')
        ids,offsets=self.f.encode('第一颗星。')
        self.assertEqual(offsets,[0,0,0,1,1,2,2,2,3,3,3,4])

    def test_tone_changes_and_pause_boundary(self):
        self.assertEqual(self.sound('一次。听一听！'),'ㄧ2ㄘㄭ4.ㄊ应1ㄧ5ㄊ应1!')
        self.assertEqual(self.sound('一眨眼'),'ㄧ4ㄓㄚ2言3')
        self.assertEqual(self.sound('一，不。够！'),'ㄧ1,ㄅㄨ4.ㄍㄡ4!')
        self.assertEqual(self.sound('一切'),'ㄧ2ㄑㄝ4')

    def test_dictionary_and_context(self):
        self.assertEqual(self.sound('长路'),'ㄔㄤ2ㄌㄨ4')
        self.assertEqual(self.sound('落下。照片。钟面。'),'ㄌ我4ㄒ压4.ㄓㄠ4ㄆ言4.ㄓ中1ㄇ言4.')
        self.assertEqual(self.sound('电扇一转。'),'ㄉ言4ㄕㄢ4ㄧ2ㄓ万4.')
        self.assertEqual(self.sound('自转。旋转。'),'ㄗㄭ4ㄓ万4.ㄒ元2ㄓ万3.')
        self.assertEqual(self.sound('非得走'),'ㄈㄟ1ㄉㄟ2ㄗㄡ3')

    def test_reading_hints_affect_phonemes_only(self):
        self.assertEqual(self.sound('长大',{'长大':'掌大'}),'ㄓㄤ3ㄉㄚ4')
        self.assertEqual(self.sound('长路',{'长':'掌'}),'ㄓㄤ3ㄌㄨ4')
        self.assertEqual(self.sound('长路'),'ㄔㄤ2ㄌㄨ4')
        for bad in [{'长大':'常'},{'长':'水'},{'长':'A'},{'':'大'},['大'],{'大':5}]:
            with self.subTest(hint=bad),self.assertRaises(ValueError):
                self.f.encode('长大',bad)

    def test_rhotic_and_english(self):
        self.assertEqual(self.sound('一会儿'),'ㄧ2ㄏ为R4')
        self.assertEqual(self.f.encode('花儿')[1],[0,0,1,1])
        self.assertEqual(self.sound('Hello 星。'),'həlO ㄒ应1.')

    def test_no_silent_omissions(self):
        for text in ['未知','一颗🌟','一1','HELLO','+','wibble','   ','？','一颗星，6次']:
            with self.subTest(text=text),self.assertRaises(ValueError):
                self.f.encode(text)
