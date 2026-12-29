"""Offline Mandarin text frontend for the Kokoro v1.1-zh lexicons.

Map every emitted token back to a character in the original narration. No
phonemizer, transcription service or external dictionary is required.
"""
from __future__ import annotations

from pathlib import Path
import re


_PUNCT = dict(zip('，、。．！？”“；：…（）《》「」【】—', ',,..!?”“;:…()“”“”()—'))
_PUNCT.update({s:s for s in ',.!?;:()"'})
_ENGLISH = re.compile(r"[a-zA-Z]+(?:'[a-zA-Z]+)?")
_HAN = re.compile(r'[\u3400-\u9fff]+')
_TONES = frozenset('12345')
_DIGITS = '〇零一二三四五六七八九'
_NUMBERS = _DIGITS + '十百千万亿两'
_SPIN = re.compile(r'球|盘|轮|轴|陀螺|齿轮|风车|风扇|电扇|马达|钟表|指针|地球仪|身子|绕着|顺时针|逆时针|绕圈|自转|公转|旋转')
_SPIN_END = re.compile(r'转(?:了|的|着|个圈|得快|得慢|起来|下去|一圈|两圈|半圈|$)')
_ORDINAL = re.compile(r'第['+_NUMBERS+r']*$')
# "当" as a stand-in for an object should not swallow the first character
# of a noun (e.g. 当+地图 instead of 当地+图). The time conjunction is dāng.
_LOCAL = re.compile('当地(?:图|球|铁|毯|板|基|标|平线|砖|面|垫|形|点|名)')


# Common lexical readings. Entries give only the syllables that need an
# override. Keep phoneme spelling tied to the model's supplied alphabet.
_RULES = {
    '落下': {0:'ㄌ我4'}, '落地':{0:'ㄌ我4'}, '落到':{0:'ㄌ我4'},
    '照片':{1:'ㄆ言4'}, '爪子':{0:'ㄓ穵3',1:'ㄗㄭ5'},
    '当作':{0:'ㄉㄤ4'}, '当成':{0:'ㄉㄤ4'}, '相片':{1:'ㄆ言4'},
    '得到':{0:'ㄉㄜ2'}, '也得':{1:'ㄉㄟ3'}, '还得':{1:'ㄉㄟ3'},
    '就得':{1:'ㄉㄟ3'}, '总得':{1:'ㄉㄟ3'}, '非得':{1:'ㄉㄟ3'},
    '空着':{0:'ㄎ中4'}, '空出':{0:'ㄎ中4'}, '空位':{0:'ㄎ中4'},
    '地面':{0:'ㄉㄧ4'}, '地球':{0:'ㄉㄧ4'}, '地方':{0:'ㄉㄧ4'},
    '自转':{1:'ㄓ万4'}, '公转':{1:'ㄓ万4'}, '旋转':{1:'ㄓ万3'},
    '转圈':{0:'ㄓ万4'}, '转动':{0:'ㄓ万4'}, '转向':{0:'ㄓ万3'},
    '转身':{0:'ㄓ万3'}, '转弯':{0:'ㄓ万3'}, '转过身':{0:'ㄓ万3'},
    '背面':{0:'ㄅㄟ4'}, '背后':{0:'ㄅㄟ4'}, '背过去':{0:'ㄅㄟ4'},
    '背书包':{0:'ㄅㄟ1'}, '背上书包':{0:'ㄅㄟ1'},
    '朋友':{1:'又5'}, '时候':{1:'ㄏㄡ5'}, '月亮':{1:'ㄌ阳5'},
    '眼睛':{1:'ㄐ应5'}, '星星':{1:'ㄒ应5'}, '试试':{1:'ㄕ十5'},
    '读过':{1:'ㄍ我5'}, '试过':{1:'ㄍ我5'}, '去过':{1:'ㄍ我5'},
    '看过':{1:'ㄍ我5'}, '听过':{1:'ㄍ我5'}, '一个':{0:'ㄧ2',1:'ㄍㄜ5'},
    '一只':{1:'ㄓ十1'}, '只有':{0:'ㄓ十3'}, '还给':{0:'ㄏ万2'},
    '长大':{0:'ㄓㄤ3'}, '长得':{0:'ㄓㄤ3'}, '长短':{0:'ㄔㄤ2'},
    '银行':{1:'ㄏㄤ2'}, '行走':{0:'ㄒ应2'}, '音乐':{1:'月4'},
    '快乐':{1:'ㄌㄜ4'}, '重庆':{0:'ㄔ中2'}, '重新':{0:'ㄔ中2'},
}


def _load(file):
    with file.open(encoding='utf-8-sig') as handle:
        for line in handle:
            row=line.split()
            if len(row)>1:
                yield row[0],row[1:]


def _syllables(word,tokens):
    # Most words have exactly one ending tone per character. In rhotic
    # syllables, map R and the tone to 儿, keeping the source index monotone.
    result=[]
    first=0
    for i,phone in enumerate(tokens):
        if phone not in _TONES:continue
        unit=''.join(tokens[first:i+1])
        if unit.endswith('R'+phone) and word[len(result)+1:len(result)+2]=='儿':
            result.append(unit[:-2])
            unit=unit[-2:]
        result.append(unit)
        first=i+1
    if first==len(tokens) and len(result)==len(word):
        return tuple(result)


class Frontend:
    def __init__(self,folder):
        self.folder=Path(folder)
        self.tokens={}
        for line in (self.folder/'tokens.txt').read_text(encoding='utf-8-sig').splitlines():
            if not line.strip():continue
            phone,index=line.rsplit(' ',1)
            self.tokens[phone]=int(index)
        self.zh={}
        for key,seq in _load(self.folder/'lexicon-zh.txt'):
            syllables=_syllables(key,seq)
            if syllables and all(t in self.tokens for t in seq):
                self.zh[key]=syllables
        if not self.zh:raise ValueError('中文词典中没有可用读音')
        self.longest=max(map(len,self.zh))
        self.en=None
        self._variants=None

    def _english(self,word):
        if self.en is None:
            path=self.folder/'lexicon-us-en.txt'
            self.en=dict(_load(path)) if path.is_file() else {}
        phones=self.en.get(word.lower())
        if (not phones or not all(p in self.tokens for p in phones) or
                (word.isupper() and len(word)>1)):
            raise ValueError(f'不确定 {word} 的英文读法，请改成希望听到的中文读法')
        return phones

    def _readings(self,readings):
        if readings is None or readings=={}:return {}
        if not isinstance(readings,dict) or len(readings)>64:
            raise ValueError('readings 需要不超过 64 组中文词和同音参考字')
        if self._variants is None:
            variants={}
            for word,units in self.zh.items():
                for char,unit in zip(word,units):
                    variants.setdefault(char,set()).add(unit.rstrip('12345'))
            for word,fixes in _RULES.items():
                for j,unit in fixes.items():
                    variants.setdefault(word[j],set()).add(unit[:-1])
            self._variants=variants
        checked={}
        for source,ref in readings.items():
            if (not isinstance(source,str) or not isinstance(ref,str)
                    or not 1<=len(source)<=24 or len(source)!=len(ref)
                    or not _HAN.fullmatch(source) or not _HAN.fullmatch(ref)):
                raise ValueError('读音提示须为等长的中文词和参考字，每项最多 24 字')
            changes={}
            for j,(a,b) in enumerate(zip(source,ref)):
                if a==b:continue
                phone=self.zh.get(b,('',))[0]
                if not phone or phone[:-1] not in self._variants.get(a,()):
                    raise ValueError(f'读音提示「{a}」与「{b}」的声母或韵母不匹配')
                changes[j]=phone
            checked[source]=changes
        return checked

    def _han(self,word,checked):
        i=0
        units=[]
        while i<len(word):
            for size in range(min(len(word)-i,self.longest),0,-1):
                key=word[i:i+size]
                if key in self.zh:
                    units.extend(self.zh[key])
                    i+=size
                    break
            else:
                raise ValueError(f'中文词典缺少「{word[i]}」的读音，请将生僻字改写为读法')
        for match in _LOCAL.finditer(word):
            units[match.start()+1]='ㄉㄧ4'
        for match in _SPIN_END.finditer(word):
            j=match.start()
            if _SPIN.search(word[max(0,j-14):j]) and word[max(0,j-1):j] not in ('旋','反','扭','逆','翻','好'):
                units[j]='ㄓ万4'
        fixed=set()
        for rules in (_RULES,checked):
            for key in sorted(rules,key=len):
                pos=word.find(key)
                while pos!=-1:
                    for j,phone in rules[key].items():
                        units[pos+j]=phone
                        if rules is checked:fixed.add(pos+j)
                    pos=word.find(key,pos+1)
        # Context at the end of a phrase must never leak through punctuation.
        for j,ch in enumerate(word[:-1]):
            if j in fixed:continue
            prev=word[j-1] if j else ''
            nxt=word[j+1]
            tone=units[j+1][-1]
            if ch=='一':
                if (_ORDINAL.search(word[max(0,j-10):j]) or nxt in _DIGITS
                        or (prev and prev in _DIGITS+'唯') or word[max(0,j-1):j+1]=='万一'):
                    units[j]='ㄧ1'
                elif prev==nxt and prev in '看听读走想问试算瞧找数比量停等摸猜':
                    units[j]='ㄧ5'
                elif tone in _TONES and tone!='5':
                    units[j]='ㄧ2' if tone=='4' else 'ㄧ4'
            if ch=='不' and units[j][-1]!='5':
                units[j]='ㄅㄨ2' if tone=='4' else 'ㄅㄨ4'
        for j in range(len(units)-1):
            if j not in fixed and units[j].endswith('3') and units[j+1].endswith('3'):
                units[j]=units[j][:-1]+'2'
        return units

    def encode(self,text,readings=None,*,natural=False):
        if not isinstance(text,str) or not text.strip():
            raise ValueError('配音文字不能为空')
        checked=self._readings(readings)
        if natural:
            # Colloquial shéi, and dī as in 一滴雨 (before 一 sandhi).
            # Keep user-specified readings authoritative.
            checked={'谁':{0:'ㄕㄟ2'},'滴':{0:'ㄉㄧ1'},**checked}
        ids,offsets=[],[]
        spoken=False
        def emit(seq,index):
            for phone in seq:
                if phone not in self.tokens:raise ValueError(f'词典中缺少发音标记 {phone}')
                ids.append(self.tokens[phone])
                offsets.append(index)
        i=0
        while i<len(text):
            ch=text[i]
            han=_HAN.match(text,i)
            if han:
                for j,unit in enumerate(self._han(han.group(),checked)):
                    emit(unit,i+j)
                spoken=True
                i=han.end()
                continue
            en=_ENGLISH.match(text,i)
            if en:
                phones=self._english(en.group())
                for j,p in enumerate(phones):emit([p],i+j*len(en.group())//len(phones))
                spoken=True
                i=en.end()
                continue
            if ch in _PUNCT:emit([_PUNCT[ch]],i)
            elif ch.isspace():
                if ids and ids[-1]!=self.tokens.get(' '):emit([' '],i)
            elif ch.isnumeric():
                raise ValueError(f'请先将数字「{ch}」按实际含义写成中文读法')
            else:raise ValueError(f'无法确定「{ch}」的读音，请改成中文读法')
            i+=1
        if not spoken:raise ValueError('需要有可朗读的文字')
        return ids,offsets
