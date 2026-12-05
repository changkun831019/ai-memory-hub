# -*- coding: utf-8 -*-
"""敏感信息拦截：手机号、身份证号、银行卡号、密钥、密码、验证码。

只用 Python 自带的库。拦下的东西不进记忆库：
- 整条记忆里有，就整条不导入（scan）；
- 收件箱里的一行有，就把那一段换成 [已拦下:类型]（redact）。
"""
import re

_ID_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
_ID_C = "10X98765432"


def _cn_id_ok(s):
    s = s.upper()
    if not re.fullmatch(r"\d{17}[\dX]", s):
        return False
    y, m, d = int(s[6:10]), int(s[10:12]), int(s[12:14])
    if not (1900 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31):
        return False
    total = sum(int(a) * w for a, w in zip(s[:17], _ID_W))
    return _ID_C[total % 11] == s[17]


def _luhn_ok(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _bank_ok(text):
    digits = re.sub(r"\D", "", text)
    if not 15 <= len(digits) <= 19:
        return False
    # 银联 62、Visa 4、万事达 51-55 / 22-27、美国运通 34/37
    if not re.match(r"(62|4|5[1-5]|2[2-7]|3[47])", digits):
        return False
    return _luhn_ok(digits)


def _secret_value_ok(value):
    """`key: xxx` 这种写法，值要像密钥：字母数字混排、不是路径。"""
    if value.startswith(("/", "~", ".", "$", "%")) or "/" in value or "\\" in value:
        return False
    return bool(re.search(r"[A-Za-z]", value)) and bool(re.search(r"\d", value))


# (类型, 中文名, 正则, 校验函数或 None, 取第几组当"值")
RULES = [
    ("phone", "手机号",
     re.compile(r"(?<![\d.])(?:\+?86[ -]?)?1[3-9]\d(?:-?\d{4}){2}(?![\d.])"), None, 0),
    # 用空格隔开的（138 0013 8000）容易和尺寸串撞（130 2160 2880），前面要有"电话/手机"这类字才算
    ("phone", "手机号",
     re.compile(r"(?i)(?:电话|手机|联系方式|tel|phone|mobile)[^\d\n]{0,6}(1[3-9]\d(?: \d{4}){2})(?!\d)"), None, 1),
    ("id", "身份证号",
     re.compile(r"(?<![\dA-Za-z])\d{17}[\dXx](?![\dA-Za-z])"), _cn_id_ok, 0),
    # 连着写的 15–19 位，或者四位一组用空格/横线隔开；挨着字母的（会话 id、哈希）不算
    ("bank", "银行卡号",
     re.compile(r"(?<![\dA-Za-z_\-])(?:\d{15,19}|\d{4}(?:[ -]\d{4}){2,3}(?:[ -]\d{1,3})?)(?![\dA-Za-z_\-])"),
     _bank_ok, 0),
    ("key", "密钥",
     re.compile(
         r"(?<![A-Za-z0-9])(?:"
         r"sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}"
         r"|AKIA[0-9A-Z]{16}"
         r"|gh[pousr]_[A-Za-z0-9]{30,}"
         r"|github_pat_[A-Za-z0-9_]{30,}"
         r"|xox[baprs]-[A-Za-z0-9\-]{10,}"
         r"|AIza[0-9A-Za-z_\-]{35}"
         r"|hf_[A-Za-z0-9]{30,}"
         r"|glpat-[A-Za-z0-9_\-]{20,}"
         r"|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
         r")"), None, 0),
    ("key", "私钥",
     re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), None, 0),
    ("key", "密钥",
     re.compile(r"(?i)(?:api[_\- ]?key|secret|access[_\- ]?token|auth[_\- ]?token|token|密钥|秘钥)"
                r"\s*[:：=]\s*[\"']?([A-Za-z0-9_\-.+/]{16,})"), _secret_value_ok, 1),
    ("password", "密码",
     re.compile(r"(?i)(?:password|passwd|pwd|密码|口令)\s*(?:[:：=]|是|为)\s*[\"']?([!#-&(-~]{4,})"), None, 1),
    ("otp", "验证码",
     re.compile(r"验证码\s*(?:[:：=]|是|为)?\s*(\d{4,8})(?!\d)"), None, 1),
]


def _mask(s):
    s = s.strip()
    if len(s) <= 4:
        return "*" * len(s)
    return s[:2] + "*" * (len(s) - 4) + s[-2:]


def scan(text):
    """返回 [(类型, 中文名, 行号, 打码后的片段, 起, 止)]。"""
    hits = []
    for kind, label, rx, check, group in RULES:
        for m in rx.finditer(text):
            value = m.group(group) if group else m.group(0)
            if check and not check(value):
                continue
            start, end = (m.start(group), m.end(group)) if group else (m.start(), m.end())
            line = text.count("\n", 0, start) + 1
            hits.append((kind, label, line, _mask(value), start, end))
    # 去掉重叠的（同一段被两条规则命中，留先出现的那条）
    hits.sort(key=lambda h: (h[4], -h[5]))
    out, last_end = [], -1
    for h in hits:
        if h[4] < last_end:
            continue
        out.append(h)
        last_end = h[5]
    return out


def redact(text):
    """把命中的片段换成 [已拦下:类型]，返回 (新文本, 命中列表)。"""
    hits = scan(text)
    for h in sorted(hits, key=lambda h: h[4], reverse=True):
        text = text[:h[4]] + "[已拦下:%s]" % h[1] + text[h[5]:]
    return text, hits


if __name__ == "__main__":
    import sys
    data = sys.stdin.read() if len(sys.argv) < 2 else open(sys.argv[1], encoding="utf-8").read()
    for kind, label, line, masked, _, _ in scan(data):
        print("第 %d 行  %s  %s" % (line, label, masked))
