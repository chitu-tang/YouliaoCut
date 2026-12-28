"""Local, conservative matching of one visible object against saved vector assets.

Scores rank name evidence. They are not probabilities. No phonetic, edit-distance
or arbitrary substring search: a matching word in an unrelated object is unsafe.
"""
from __future__ import annotations

import re
import unicodedata


# Common forms found in illustration names. This is deliberately a small table.
_TRAD = str.maketrans(dict(x.split(':') for x in (
    '圖:图 畫:画 標:标 簡:简 寫:写 實:实 輪:轮 線:线 個:个 輛:辆 隻:只 兩:两 '
    '臺:台 車:车 腳:脚 鐵:铁 門:门 電:电 話:话 機:机 錶:表 時:时 鐘:钟 鬧:闹 '
    '腦:脑 書:书 畢:毕 筆:笔 紙:纸 夾:夹 頭:头 鏡:镜 視:视 螢:荧 '
    '綠:绿 藍:蓝 紅:红 黃:黄 銀:银 淺:浅 圓:圆 長:长 開:开 關:关 閉:闭 轉:转 '
    '貓:猫 鳥:鸟 魚:鱼 馬:马 龍:龙 龜:龟 雲:云 風:风 陽:阳 燈:灯 '
    '蘋:苹 葉:叶 樹:树 華:华 園:园 盤:盘 餅:饼 飯:饭 麵:面 '
    '飲:饮 鹽:盐 醬:酱 鋼:钢 傘:伞 劍:剑 蠟:蜡 燭:烛 貨:货 溫:温 '
    '噴:喷 針:针 彈:弹 飛:飞 輕:轻 場:场 傳:传 繪:绘 鎖:锁 箏:筝 對:对 側:侧 總:总 頂:顶 學:学 習:习 計:计 鉛:铅 雙:双 錢:钱 檯:台'
).split()))

# Only interchangeable object names. Other vocabulary comes from local aliases.
_GROUPS = (
    ('自行车','脚踏车','单车','bicycle'), ('汽车','小汽车','car'),
    ('公交车','公共汽车','公车','bus'), ('飞机','airplane'), ('火车','train'),
    ('手机','移动电话','mobile phone','cell phone'), ('笔记本电脑','笔电','laptop'),
    ('计算器','calculator'), ('电冰箱','冰箱','refrigerator'),
    ('电视机','电视','television'), ('照相机','相机','camera'),
    ('雨伞','umbrella'), ('双肩包','双肩背包','backpack'),
    ('闹钟','闹表','alarm clock'), ('灯泡','电灯泡','light bulb'),
    ('放大镜','magnifying glass'), ('铅笔','pencil'), ('苹果','apple'),
    ('猫咪','猫','cat'), ('狗狗','狗','dog'), ('鸟','鸟儿','bird'),
    ('太阳','sun'), ('月亮','月球','moon'), ('地球','earth'),
    ('信封','envelope'), ('水滴','水珠','water drop'),
)
_ALIAS = {key:group[0] for group in _GROUPS for key in group}
_GENERIC = set('物品 物体 东西 用品 道具 角色 人物 工具 物件 场景 图案 图形 插画 素材 组件 图标 动物 食品 水果 交通工具 背景 装饰'.split())
_COUNT = re.compile(r'^[一1](?:只|个|辆|台|枚|本|条|把|朵|棵|张|件|根|支|颗|艘|架|盏|座)(?=.)')
_STYLE = re.compile(r'^(?:卡通|原创|手绘|简笔画|扁平)(?:的)?(?=..)')
_TYPE = re.compile(r'(?<=.)(?:的)?(?:图标|插画|简笔画|示意图)$')
_COLOR = '红黄蓝绿白黑紫橙粉灰棕'
_FEATURE = re.compile(
    r'^(?:[深浅]?[红黄蓝绿白黑紫橙粉灰棕金银]色|木制|木质|金属|陶瓷|玻璃|塑料|'
    r'正面|背面|侧面|朝左|朝右|左向|右向|打开|合上|闭合|切开|完整|空的|装满|点燃|熄灭)'
    r'(?:的)?(?=.)')
# Block a tag naming the contents, vessel or one part of a different picture.
_RELATION = re.compile(r'里面|里装|装着|装有|中的|里的|上的|盛有|^.+中.+|^.+里.+')
_PART = re.compile(r'(?:汁|酱|皮|芯|盖|壳|包装|盒|袋|罐|瓶|手柄|把手|杯|托盘|盘|碗|树|花|叶|模型|架|笼|线|座|屏幕)$')


def _normal(s):
    text = unicodedata.normalize('NFKC', s).casefold().translate(_TRAD)
    text = re.sub(r'\s+', ' ', text).strip()
    return re.sub(r'(?<=[一-鿿]) (?=[一-鿿])', '', text)


def _parts(value):
    """Retain shape/state requirements while discarding purely stylistic labels."""
    core = _COUNT.sub('', _STYLE.sub('', value))
    core = _TYPE.sub('', _STYLE.sub('', core))
    attrs = set()
    while (m := _FEATURE.match(core)):
        attrs.add(m.group(0).removesuffix('的').removesuffix('色'))
        core = core[m.end():]
    if len(core)>1 and core[0] in _COLOR and core[1:] in _ALIAS:
        attrs.add(core[0])
        core = core[1:]
    return _ALIAS.get(core,core), attrs


def _score(term, desired, record):
    raw = _normal(record['name'])
    obj,attrs = _parts(raw)
    key,needs = desired
    if key in _GENERIC or not key:
        return 0,''
    if raw == term:
        return 100,'名称相同'
    if obj==key and attrs==needs:
        return 95,'对象及限定条件一致'
    # Short aliases such as a single initial or the first character of a word
    # cannot justify substitution. A literal one-character name is still valid.
    via = None
    if len(term)>1:
        for tag in record.get('tags',()):
            alias = _normal(tag)
            if len(alias)<2 or alias in _GENERIC:
                continue
            other,extra = _parts(alias)
            if other!=key or (attrs | extra)!=needs:
                continue
            if obj!=key and (_RELATION.search(raw) or
                              (obj.startswith(key) and _PART.search(obj[len(key):]))):
                continue
            via = 99 if alias==term else max(via or 0,94)
    if via:
        return via,'同义称呼与对象限定相符'
    if obj==key:
        if not needs and attrs and all(a in _COLOR for a in attrs):
            return 89,'对象一致，沿用已有配色'
        return 48,'对象相近，颜色、材质、状态或视角未能对齐'
    return 0,''


def match(query, records):
    """Return (unique original record or None, up to three scored candidates).

    Query a single object, not a sentence. A tied or near-tied pair of distinct
    graphics is for review only. On a miss, callers should draw a fresh symbol.
    """
    if not isinstance(query,str) or not query.strip() or len(query)>120 or not query.replace('　',' ').isprintable():
        raise ValueError('请用 1 到 120 字说明一个要画的物件')
    term = _normal(query)
    desired = _parts(term)
    options = {}
    for record in records:
        score,reason = _score(term,desired,record)
        uid = record['id']
        if score and (uid not in options or score > options[uid][0]):
            options[uid] = score,reason,record
    ranked = sorted(options.values(), key=lambda row:(-row[0], row[2]['id']))[:3]
    shortlist = [dict(id=r['id'], name=r['name'], score=s, reason=why) for s,why,r in ranked]
    if not ranked or ranked[0][0]<85:
        return None,shortlist
    if len(ranked)>1 and ranked[0][0]-ranked[1][0] < 8:
        for row in shortlist:
            if ranked[0][0]-row['score']<8:
                row['reason'] += '，多个图形接近，暂不自动选用'
        return None,shortlist
    return ranked[0][2],shortlist
