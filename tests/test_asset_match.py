"""Use invented metadata only. No saved objects, network or installed services."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from asset_match import match


def item(name, *tags, n=1):
    return dict(id=f'{n:064x}', name=name, tags=list(tags), nodes=[], origin='f'*64)


class Matcher(unittest.TestCase):
    def test_local_alias_metadata(self):
        obj = item('摇柄卷线器', '收线盘', '手绕卷盘')
        selected, rows = match('收线盘', [obj])
        self.assertIs(selected, obj)
        self.assertEqual(set(rows[0]), {'id','name','score','reason'})
        self.assertEqual(rows[0]['id'], obj['id'])
        self.assertEqual(rows[0]['score'], 99)
        self.assertIn('同义', rows[0]['reason'])

    def test_writing_and_visible_name(self):
        for q, source in [
            ('一輛腳踏車', '自行车'), ('ＡＬＡＲＭ 　Clock', '鬧鐘'),
            ('一把手绘雨伞图标', '雨傘'), ('彩 色 風 箏', '彩色风筝'),
            ('一颗绿色的苹果', '绿苹果'), ('手繪電腦', '电脑'),
            ('一只猫', '猫咪'), ('花', '花'),
        ]:
            with self.subTest(q=q):
                obj = item(source)
                self.assertIs(match(q, [obj])[0], obj)

    def test_no_partial_or_lookalike_hit(self):
        for q, source in [('花','花瓶'),('果','苹果'),('两只猫','猫'),('梨','犁'),('太阳','太阳镜'),
                          ('电池','电池盒'),('雨伞','打开的雨伞'),('山','火山'),
                          ('果汁','一杯果汁'),('red','redwood'),('茶','茶叶包'),
                          ('苹果','苹果汁'),('猫','猫头鹰'),('耳朵','耳机')]:
            with self.subTest(q=q):
                self.assertIsNone(match(q,[item(source)])[0])

    def test_incorrect_tags(self):
        for q, obj in [
            ('苹果', item('苹果酱','苹果')), ('水杯', item('水杯里的冰块','水杯')),
            ('玻璃瓶', item('玻璃瓶盖','玻璃瓶')), ('盘子', item('盘子中的点心','盘子')),
            ('伞', item('伞架','伞')), ('动物', item('狐狸','动物')),
            ('手机', item('手机壳','手机')), ('红色雨伞', item('蓝色雨伞','雨伞')),
        ]:
            with self.subTest(q=q):
                self.assertIsNone(match(q,[obj])[0])

    def test_modifiers_and_variants(self):
        for q,n in [('熄灭的灯泡', '点燃的灯泡'),('朝左的汽车','朝右的汽车'),
                    ('正面闹钟','背面闹钟'),('木质盒子','金属盒子'),
                    ('绿色苹果','苹果'),('空的玻璃瓶','装满的玻璃瓶')]:
            with self.subTest(q=q):
                picked, rows = match(q,[item(n)])
                self.assertIsNone(picked)
                self.assertLess(rows[0]['score'],85)
        obj = item('红苹果',n=1)
        alt = item('绿苹果',n=2)
        self.assertIs(match('苹果', [obj])[0], obj)
        self.assertIsNone(match('苹果', [obj,alt])[0])
        self.assertIs(match('绿色的苹果', [obj,alt])[0], alt)

    def test_ambiguous_stable_bounded_dedup(self):
        records=[item('风车',n=n) for n in [4,1,9,3,6]]
        selected, rows=match('风车',records)
        self.assertIsNone(selected)
        self.assertIn('暂不',rows[0]['reason'])
        self.assertEqual(len(rows),3)
        self.assertEqual(rows,match('风车',list(reversed(records)))[1])
        self.assertTrue(all(0<=row['score']<=100 and type(row['score']) is int for row in rows))
        self.assertEqual(rows[0]['id'],records[1]['id'])
        self.assertIs(match('风车',[records[0]]*2)[0],records[0])
        self.assertIsNone(match('单车',[item('单车'),item('自行车',n=2)])[0])

    def test_empty_invalid_unknown(self):
        self.assertEqual(match('树苗',[]),(None,[]))
        self.assertEqual(match('树苗',[item('斑马')]),(None,[]))
        for bad in [None,42,'','  ','很'*121]:
            with self.assertRaises(ValueError):
                match(bad,[])
