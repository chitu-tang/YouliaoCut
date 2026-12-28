"""Recompute declared arithmetic and check the corresponding spoken integers.

Expressions are data, never Python. This checks arithmetic and narration only.
It cannot judge whether the chosen formula models the original question.
"""
from fractions import Fraction
import re


def _integer(expression):
    """Evaluate a small arithmetic grammar with exact rational intermediates."""
    if not isinstance(expression, str) or not 1 <= len(expression) <= 180:
        raise ValueError('expression 必须是 1 至 180 字的四则算式')
    expr = expression.translate(str.maketrans('×÷−', '*/-'))
    tokens = re.findall(r'[0-9]+(?:\.[0-9]+)?|\S', expr)
    if not tokens or len(tokens) > 96:
        raise ValueError('请提供非空的短算式，最多 96 个数字、运算符和括号')
    cursor = 0
    operations = 0

    def take(*allowed):
        nonlocal cursor
        if cursor < len(tokens) and tokens[cursor] in allowed:
            cursor += 1
            return tokens[cursor - 1]
        return None

    def atom(depth):
        nonlocal cursor
        if depth > 12:
            raise ValueError('括号或正负号嵌套超过 12 层')
        sign = take('+', '-')
        if sign:
            value = atom(depth + 1)
            return -value if sign == '-' else value
        if take('('):
            value = calculate(depth + 1)
            if not take(')'):
                raise ValueError('算式缺少右括号')
            return value
        if cursor == len(tokens) or not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,6})?', tokens[cursor]):
            raise ValueError('算式应填数字，最多 12 位整数和 6 位小数')
        cursor += 1
        return Fraction(tokens[cursor - 1])

    def calculate(depth, product=False):
        nonlocal operations
        def operand():
            return atom(depth) if product else calculate(depth, True)

        value = operand()
        allowed = ('*', '/') if product else ('+', '-')
        while (op := take(*allowed)):
            operations += 1
            right = operand()
            if op == '+':
                value += right
            elif op == '-':
                value -= right
            elif op == '*':
                value *= right
            elif right:
                value /= right
            else:
                raise ValueError('算式不能除以零')
            if max(value.numerator.bit_length(), value.denominator.bit_length()) > 128:
                raise ValueError('算式中间结果过大')
        return value

    result = calculate(0)
    if cursor != len(tokens) or not operations:
        raise ValueError('仅支持带运算的四则算式，请检查括号、数字和运算符')
    if result.denominator != 1 or abs(result) >= 10**12:
        raise ValueError('待验答案应为最多 12 位的整数')
    return result.numerator


def _spoken(number):
    """Canonical Mandarin cardinal for integers of up to twelve digits."""
    if number < 0:
        return '负' + _spoken(-number)
    out = ''
    gap = False
    for divisor, group in ((10**8, '亿'), (10**4, '万'), (1, '')):
        part = number // divisor % 10000
        if not part:
            gap = True
            continue
        if out and (gap or part < 1000):
            out += '零'
        gap = False
        digits = ''
        for place, unit in ((1000, '千'), (100, '百'), (10, '十'), (1, '')):
            digit = part // place % 10
            if digit:
                if digits and gap:
                    digits += '零'
                digits += '零一二三四五六七八九'[digit] + unit
                gap = False
            elif digits:
                gap = True
        out += digits + group
        gap = False
    if out.startswith('一十'):
        out = out[1:]
    return out or '零'


def _validate(item, scenes):
    if not isinstance(item, dict) or set(item) != {'scene', 'template', 'expression'}:
        raise ValueError('每条只能包含 scene、template、expression 三项')
    index = item['scene']
    if type(index) is not int or not 1 <= index <= len(scenes):
        raise ValueError('scene 应为从 1 开始的有效镜号')
    scene = scenes[index - 1]
    text = scene.get('text') if isinstance(scene, dict) else None
    pattern = item['template']
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f'第 {index} 镜缺少旁白 text')
    if not isinstance(pattern, str) or not re.fullmatch(r'[^{}]*\{n\}[^{}]*', pattern):
        raise ValueError('template 须包含唯一的 {n} 答案位置')
    before, after = pattern.split('{n}')
    if not (text.startswith(before) and text.endswith(after) and len(text) > len(before) + len(after)):
        raise ValueError(f'第 {index} 镜 template 应复制整段旁白，仅把答案替换为 {{n}}')
    answer = text[len(before):len(text) - len(after)]
    expected = _integer(item['expression'])
    normalized = re.sub(r'两(?=[百千万亿])', '二', answer)
    if normalized in ('两', '负两'):
        normalized = normalized.replace('两', '二')
    if normalized not in (_spoken(expected), str(expected)):
        raise ValueError(f'第 {index} 镜复算结果为 {_spoken(expected)}，与旁白的「{answer}」不符')
    return f"第 {index} 镜复算 {item['expression']} = {expected}，与旁白「{answer}」一致。"


def check(data):
    """Check each declared whole-scene template without changing the project."""
    if not isinstance(data, dict):
        raise ValueError('工程应为 JSON 对象')
    if 'math_checks' not in data:
        return []
    checks = data['math_checks']
    if not isinstance(checks, list) or not 1 <= len(checks) <= 50:
        raise ValueError('math_checks 需要 1 至 50 条算式核对记录')
    scenes = data.get('scenes')
    if not isinstance(scenes, list):
        raise ValueError('算式核对需要 scenes 分镜数组')
    messages = []
    for i, item in enumerate(checks, 1):
        try:
            messages.append(_validate(item, scenes))
        except ValueError as exc:
            raise ValueError(f'math_checks 第 {i} 条错误。{exc}') from exc
    return messages
