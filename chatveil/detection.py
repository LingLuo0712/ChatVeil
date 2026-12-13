"""High-recall candidates. Model spans may add coverage, never erase rule hits."""

import re

from .spans import ReviewRequired, Span, rule_spans, validate_spans

KINDS = ("姓名", "电话", "身份证", "邮箱", "地址", "日期", "秘密", "账号", "链接", "自定义", "敏感")
SURNAMES = (
    "甘常邰仝岳盖靳滕屠甄岑季冉易申韦谌蒲樊柯佘宁栾祝单郁欧牛焦尚葛文邬齐殷傅侯穆左夏吕石汪"
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐"
    "费廉岑薛雷贺倪汤滕殷罗毕郝安常傅齐康伍余顾孟黄穆萧尹姚邵汪祁毛"
    "禹狄米贝明臧计伏成戴宋茅熊纪舒屈项祝董梁杜阮蓝闵季贾路江童郭梅"
    "盛林钟徐邱骆高夏蔡田樊胡凌霍虞万柯卢莫房解应丁邓单洪包左石崔吉"
    "龚程邢陆荣翁段武焦侯班仇宁白怀蒲赖桂卓谭温庄晏柴瞿阎连叶肖曾刘"
    "覃龙廖易黎向廖景颜聂岳付樊涂詹文池乔席庞于尉曲屠滕邝翟谷游巫辛"
)
SUR = rf"(?:欧阳|司马|上官|诸葛|慕容|夏侯|[{SURNAMES}])"
HAN = r"[\u3400-\u9fff]"
SEP = r"[ \t:：]*(?:是|为)?[ \t:：]*"
DATE = r"[0-9〇零一二三四五六七八九]{4}[年./-][0-9一二三四五六七八九十]{1,2}(?:[月./-][0-9一二三四五六七八九十]{1,3}[日号]?)?"
# Each expression captures the exact substring, including interior separators.
PATTERNS = [
    (
        "姓名",
        rf"(?:备注(?:的)?是|备注为|昵称叫|群名片是|网名是){SEP}({HAN}{{2,6}})(?=[，。！？、\s]|$)",
    ),
    (
        "姓名",
        rf"(?:谁有|有没有|求|发我|要|问下|找|^|[，、 ])({SUR}{HAN}{{1,2}}?)(?=的(?:联系(?:方式|电话)|号码|手机号|邮箱地址|微信号))",
    ),
    ("电话", r"(?:手机|电话|号码|尾号|卡号)?(?:末|后)(?:四|4)位[为是:： ]*([0-9０-９]{4})(?!\d)"),
    (
        "地址",
        r"(?:去|在|到|放|过来|位于|^)([\u4e00-\u9fff]{2,14}(?:路|街|巷|道|弄|花园|村)[\u4e00-\u9fff0-9-]{0,10}?\d+(?:号楼|号|栋|幢|室)(?:[0-9-]+(?:室|单元|楼))*)",
    ),
    (
        "姓名",
        rf"(?:明天是|后天是|换成|轮到|下一个是|今天是|写了|写着|署名|签字|报名的|负责的是|负责人|对接人|还有|名单里有){SEP}({SUR}{HAN}{{1,2}})(?=[^\u3400-\u9fff]|$)",
    ),
    ("账号", rf"(?:wx|vx|wechat){SEP}([A-Za-z0-9_-]{{5,}})"),
    ("链接", r"(https?://[a-zA-Z0-9./?=%_~&+#:-]+)"),
    ("账号", r"(?<![\d])((?:[0-9]{4}[ -]){3}[0-9]{4}|[0-9]{16,19})(?![\dXx])"),
    (
        "秘密",
        rf"(?:提取码|门禁码|一次性代码|短信码|校验号码|登录码|安全码|激活码){SEP}([^\s，。；、,;]{{2,64}})",
    ),
    (
        "账号",
        rf"(?:钉钉|支付宝|QQ|工号|学号|用户ID|护照号|车牌号|社保号|病历号|订单号|快递单号){SEP}([A-Za-z0-9_\-]{{4,48}})",
    ),
    (
        "姓名",
        rf"(?:名字是|本人叫|同事|客户|朋友|同学|找|通知|问下|发给|约|给|叫上|我是|叫){SEP}({SUR}{HAN}{{1,2}})(?=今晚|下午|早上|去|来|了|吧|和|的|说|有|确认|要|一起|一下|明天|[^\u3400-\u9fff]|$)",
    ),
    ("姓名", rf"({SUR}(?:工|导|护士|校长|同学|同事|教练|大夫|主任|警官|会计|师姐|师兄|学长|学姐))"),
    ("邮箱", r"([A-Za-z0-9_+.%~-]{1,128}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,63})"),
    ("秘密", rf"(?:密码|验证码|动态码|校验码|取件码|口令|PIN){SEP}([^\s，。；、,;]{{2,80}})"),
    (
        "账号",
        rf"(?:微信号?|微信搜|账号|帐号|QQ号?|QQ群号?|会员卡号|银行卡号?|卡号){SEP}([0-9]{{4}}(?:[ -][0-9]{{4}}){{2,4}}|[A-Za-z0-9_.-]{{4,}})",
    ),
    ("日期", rf"(?:生日|出生日期|出生时间|出生年月|出生于){SEP}({DATE})"),
    ("日期", rf"({DATE})(?=出生)"),
    ("地址", rf"(?:收货地址|地址|家住|住址|送到|寄到|住在){SEP}([^，。；,;\s]{{3,100}})"),
    ("地址", r"([\u4e00-\u9fff]{2,8}(?:小区|公寓|大厦)[\u4e00-\u9fff0-9-]{1,15}?)(?=门口|楼下)"),
    ("姓名", rf"({SUR}(?:老师|经理|师傅|医生|主任|阿姨|叔叔|教授|律师|总|姐|哥|叔|姨|女士|先生))"),
    ("姓名", rf"([小老]{SUR}|阿{HAN})"),
    ("姓名", rf"(?:我姓|姓氏|单名一个){SEP}({HAN})"),
    (
        "姓名",
        rf"(?:我叫|姓名|收件人|联系人|请问您是|转告|联系一下|麻烦|交给|写|请|喊|接一下|约了|快递给|和|让){SEP}({SUR}{HAN}{{1,2}})(?=一下|帮|了|去|的|和|带|吧|吗|来|确认|明天|发|到|拿|今天|值班|有|[^\u3400-\u9fff]|$)",
    ),
    (
        "姓名",
        rf"(?:^|[、， ])({SUR}{HAN}{{1,2}}?)(?=已经|刚|可以|的|和|带|要|明天|确认|来|说|发|今天|值班|[，、：]|$)",
    ),
]
PATTERNS = [(kind, re.compile(expr, re.IGNORECASE)) for kind, expr in PATTERNS]


def detect(text, model_spans, keywords=()):
    """Resolve overlaps by retaining the union; mixed ownership needs review."""
    spans = []
    for span in rule_spans(text, keywords):
        spans.append(Span(span.start, span.end, "电话" if span.kind == "尾号" else span.kind))
    for kind, pattern in PATTERNS:
        spans.extend(Span(*m.span(1), kind) for m in pattern.finditer(text))
    # Resolve overlapping rule anchors first. A model covering more than
    # one anchor must not turn them into a single release capability.
    anchors = []
    for span in sorted(set(spans)):
        if anchors and anchors[-1].end > span.start:
            old = anchors.pop()
            kind = old.kind
            if old.kind != span.kind:
                if (
                    {old.kind, span.kind} == {"身份证", "账号"}
                    and old.start == span.start
                    and old.end == span.end
                ):
                    kind = "身份证"
                else:
                    kind = "敏感"
            span = Span(old.start, max(span.end, old.end), kind)
        anchors.append(span)
    # Preserve every additional character marked by the model. A fragment
    # crossing a rule boundary is uncertain and gets its own identifier.
    extra = []
    for hit in model_spans:
        validate_spans(text, [hit])
        if hit.kind not in KINDS:
            raise ReviewRequired("unknown category")
        cursor = hit.start
        touched = False
        for anchor in anchors:
            if anchor.end <= cursor:
                continue
            if anchor.start >= hit.end:
                break
            touched = True
            if cursor < anchor.start:
                extra.append(Span(cursor, anchor.start, "敏感"))
            cursor = max(cursor, anchor.end)
            if cursor >= hit.end:
                break
        if cursor < hit.end:
            extra.append(Span(cursor, hit.end, "敏感" if touched else hit.kind))
    merged = []
    for span in sorted(set(extra)):
        if merged and span.start < merged[-1].end:
            old = merged.pop()
            span = Span(old.start, max(old.end, span.end), "敏感")
        merged.append(span)
    return validate_spans(text, anchors + merged)
