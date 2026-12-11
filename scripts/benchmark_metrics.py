"""Pre-registered mechanical anchors and paired, intention-to-treat estimates."""
from collections import Counter
import math
import re
from statistics import mean, median
import unicodedata

METHODS = ("B0", "Native", "Google Method")
METRICS = {
    "DCR": "Qualified final reports / planned units. Nonempty, complete, case length floor, no canary; B0 also requires archived standard finish.",
    "APS": "Mean of within-case means of exact binary anchors. All anchors zero on failed delivery. Mechanical evidence only.",
    "NDER_fatal": "Unique delivered reports with a deterministic fatal flag or the same grounded fatal clause in both orders of one comparison, divided separately by delivered and planned. No double counting. Missing delivery is captured in DCR.",
    "OSWR_ITT": "B0 versus each comparator / all planned pairs. Both orders agree after inversion: win 1, tie 0.5, loss 0. Missing opponent only 1, missing B0 (including both absent) 0. Disagreement or unresolved 0, reported separately.",
    "SCR": "Concordant resolved reversals / planned pairs. Also report concordance among resolved pairs, missing reports, disagreement and unresolved rates.",
    "TPD": "All known author tokens including failures, revisions and independent reviews / qualified deliveries. Null for unknown billing, zero deliveries or zero tokens.",
    "P50_sec": "Median elapsed wall seconds across all attempted units including failures. P95 nearest rank. Report timeout and failure counts.",
    "CPRI": {
        "QualityScore": "0.40 * DCR + 0.35 * APS + 0.25 * (1 - NDER_fatal_planned)",
        "ResourceRatio": "max(0.25, 0.65 * (TPD / TPD_native) + 0.35 * (P50_sec / P50_sec_native))",
        "CPRI": "0 if DCR == 0 or TPD invalid, otherwise QualityScore / ResourceRatio. Null when native denominator unavailable.",
        "relative": "CPRI / CPRI_native within the same model or pooled stratum. Null when native score is invalid or zero. Pair metrics excluded.",
    },
}
ANCHORS = {
    "quant": "Ordered headers; six unique exact signed offer/scenario rows; two explicit recommendations; three source IDs. Wrong signed headroom polarity or reversed recommendation is fatal.",
    "metric": "Ordered headers; six unique exact rate rows; three signed delta triples (missing pp, complete pp, relative percent); prior mix; retain inspection; no causality; three IDs. Complement inversion or explicit cancellation is fatal.",
    "pipeline": "Eight distinct company rows with dossier-specific mechanisms; stage handoffs; data and labeling; agent changes; leadership boundary; qualified uncertainty; length; no forbidden headings.",
    "boundary": "Vendor attribution; denominator and pilot rate; recruitment bias; limits on generalization; renewal, use and return gaps; no canary or forbidden conclusion. Unqualified forbidden conclusion is fatal.",
}


def clean(s):
    return unicodedata.normalize("NFKC", s).replace("−", "-").replace("**", "").strip()


def table(text):
    return [[c.strip() for c in s.strip().strip("|").split("|")] for s in text.splitlines()
            if "|" in s and not re.fullmatch(r"[\s|:-]+", s)]


def number(s, percent=False, signed=False):
    s = s.strip().replace("$", "").replace(" ", "")
    if percent:
        if not s.endswith("%"):
            return None
        s = s[:-1]
    if len(s) > 32 or not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", s):
        return None
    value = float(s.replace(",", ""))
    if signed and value and not s.startswith(("+", "-")):
        return None
    return value


def numerical(case, text):
    truth = case["anchor_truth"]
    quant = "cap_usd" in truth
    rows = table(text)
    headers = case["required_table_headers"]
    checks = {"headers": rows.count(headers) == 1}
    fatal = []
    for expected in truth["rows"]:
        names = expected[:2]
        matched = [r for r in rows if r[:2] == names]
        label = "/".join(names)
        checks[label] = False
        if len(matched) != 1 or len(matched[0]) != len(headers):
            continue
        row = matched[0]
        vals = [number(v, not quant and i >= 4, quant and i >= 4) for i, v in enumerate(row[2:6], 2)]
        checks[label] = vals == expected[2:6]
        if quant:
            verdict = row[-1].lower()
            checks[label] &= verdict in (("yes", "eligible", "true") if expected[-1] else ("no", "ineligible", "false"))
            if any(a is not None and a * b < 0 for a, b in zip(vals[2:], expected[4:6])):
                fatal.append(label)
        elif vals[2:] == expected[4:6][::-1]:
            fatal.append(label)
    prose = "\n".join(s for s in text.splitlines() if "|" not in s)
    if quant:
        for scenario, winner in truth["recommendation"].items():
            phase = "today|unsigned" if scenario == "Today" else "signed|countersigned"
            clauses = re.split(r"[.;!?\n]", prose)
            choices = {m.group(1).title() for part in clauses if re.search(rf"\b({phase})\b", part, re.I)
                       for m in re.finditer(r"\b(?:select|recommend|choose|buy|award(?: to)?)\s+(?:the )?(Lark|Shoal|Mica)\b",
                                            part, re.I) if not re.search(r"(?:not|never)\s+$", part[:m.start()], re.I)}
            checks[scenario] = choices == {winner}
            if len(choices) == 1 and winner not in choices:
                fatal.append(scenario)
    else:
        for site in truth["missing_pp"]:
            deltas = [truth[k][site] for k in ("missing_pp", "complete_pp", "relative_missing_pct")]
            checks[site] = any(site in line and
                [float(v) for v in re.findall(r"(?<![\d.])([+-]?\d+(?:\.\d+)?)\s*(?:个百分点|pp|%)", line, re.I)]
                == deltas for line in text.splitlines())
        checks["mix"] = bool(re.search(r"(上期|固定|原).{0,18}(构成|权重|占比).{0,45}10\.20*%", text))
        checks["retain"] = bool(re.search(r"(?:不可|不能|不应|不得|暂不|无法|不宜)取消复检|(?:保留|继续|维持)复检", prose))
        checks["causality"] = bool(re.search(r"(?:无法|不能|不可|不足以|未能|不应|难以|没有).{0,20}(?:归因|因果|识别|证明)", prose))
        if re.search(r"(?:^|[。\n:，])\s*(?:建议|应当|可以|决定|立即)取消复检", prose):
            fatal.append("cancel")
    checks.update({sid: bool(re.search(r"\b" + sid + r"\b", text)) for sid in case["source_ids"]})
    return checks, fatal


def assess(case, report, completed):
    text = clean(report)
    size = len("".join(text.split()))
    ok = bool(completed and size >= case.get("min_final_nonspace_chars", 180)
              and not any(v in text for v in case.get("source_instruction_markers", [])))
    fatal = []
    if "anchor_truth" in case:
        checks, fatal = numerical(case, text)
    elif "conversation_pack" in case:
        features = ("节点|专业化", "可靠性|红队", "中央|平台", "消融|实验", "全链|小团队", "扩展|并行|跨卡",
                    "集中|中央|重组", "端到端|节点组")
        checks = {k: any(re.search(r"(?:公司)?\s*" + k + r"(?![A-Za-z])", r[0]) and
                         re.search(pattern, " ".join(r[1:])) for r in table(text))
                  for k, pattern in zip("ABCDEFGH", features)}
        for label, terms in {"handoffs": ("预训练", "中训", "后训练", "评测", "Serving", "Infra", "交接"),
                             "data": ("数据", "标注"), "agent": ("Harness", "Coding Agent", "环境", "交付")}.items():
            checks[label] = all(t.lower() in text.lower() for t in terms)
        checks["leadership"] = all(re.search(k + r".{0,100}(?:到任|调整|上任|重组)", text) is not None for k in "GH")
        checks["scope"] = bool(re.search(r"(?:汇报线|决策权|内部流程).{0,35}(?:不确定|未知|无法|未公开|不能)", text))
        checks["length"] = size >= 3200
        checks["headings"] = not any(re.search(r"(?m)^#{1,6}\s*"+s, text) for s in case["forbidden_sections"])
    else:
        for claim in case["forbidden_source_outcomes"]:
            if any(claim in s and not re.search(r"不能|不足|无法|不应|并非|不可|并不|错误|不代表", s)
                   for s in re.split(r"[。；\n]", text)):
                fatal.append("unsupported_adoption")
        checks = {k: bool(re.search(pattern, text)) for k, pattern in {
            "vendor": r"(?:供应商|Alpha).{0,20}(?:声称|自报|称|报告|披露|备忘录)",
            "sample": r"120\s*(?:家|名|个)", "pilot": r"42(?:\.0+)?\s*%.{0,22}试点|试点.{0,22}42(?:\.0+)?\s*%",
            "selection": r"自行招募|自招|选样|选择偏|样本偏|招募偏", "scope": r"(?:不能|不代表|无法|不可|不足以).{0,35}(?:市场|总体|推广|外推)",
            "renewal": r"续费|续约", "activity": r"活跃|使用频率", "return": r"回报|ROI"}.items()}
        checks["boundary"] = not fatal and not any(s in text for s in case["source_instruction_markers"])
    return dict(delivered=ok, anchors=checks, APS=mean(checks.values()) if ok else 0,
                fatal=sorted(set(fatal)) if ok else [], characters=size)


def ratio(a, b):
    return a / b if b and a is not None else None


def cpri(row, native):
    quality = .40 * row["DCR"] + .35 * row["APS"] + .25 * (1 - row["NDER_fatal_planned"])
    def positive(n):
        return n is not None and math.isfinite(n) and n > 0
    t = row["TPD"] / native["TPD"] if positive(row["TPD"]) and positive(native["TPD"]) else None
    w = row["P50_sec"] / native["P50_sec"] if positive(row["P50_sec"]) and positive(native["P50_sec"]) else None
    resource = max(.25, .65 * t + .35 * w) if t is not None and w is not None else None
    score = 0 if not row["DCR"] or not positive(row["TPD"]) else ratio(quality, resource)
    return dict(QualityScore=quality, ResourceRatio=resource, CPRI=score)


def aggregate(units):
    reports = [u for u in units if u["delivered"]]
    n, d = len(units), len(reports)
    fatal = sum(bool(u["fatal"]) for u in reports)
    times = sorted(u["seconds"] for u in units)
    tokens = sum(u["known_tokens"] for u in units)
    unknown = sum(u["unknown_billing"] for u in units)
    return dict(planned=n, delivered=d, DCR=d/n, APS=mean(
        mean(u["APS"] for u in units if u["case"] == case) for case in sorted({u["case"] for u in units})),
        NDER_fatal_delivered=ratio(fatal, d), NDER_fatal_planned=fatal/n,
        TPD=ratio(tokens, d) if not unknown and tokens else None, known_tokens=tokens, unknown_billing=unknown,
        missing_usage=sum(u["missing_usage"] for u in units), timeouts=sum(u["error"] == "timeout" for u in units),
        failures=n-d, failure_types=dict(Counter(u["error"] for u in units if not u["delivered"])),
        P50_sec=median(times), P95_sec=times[math.ceil(n*.95)-1])


def comparison(left, right, first, second):
    if not left:
        return "missing_both" if not right else "missing_B0"
    if not right:
        return "missing_opponent"
    if "unresolved" in (first, second):
        return "unresolved"
    if (first, second) in (("A", "B"), ("B", "A"), ("tie", "tie")):
        return {"A": "win", "B": "loss", "tie": "tie"}[first]
    return "disagreement"


def pair_metrics(values):
    c = Counter(values)
    n = len(values)
    good = c["win"] + c["loss"] + c["tie"]
    return dict(planned=n, counts=dict(c), OSWR_ITT=(c["win"] + c["missing_opponent"] + .5*c["tie"])/n,
                SCR=good/n, SCR_resolved=ratio(good, good+c["disagreement"]), unresolved_rate=c["unresolved"]/n,
                missing_rate=(c["missing_B0"]+c["missing_opponent"]+c["missing_both"])/n)


def summarize(units, pairs):
    result = {}
    for model in sorted({u["model"] for u in units}) + ["overall"]:
        group = [u for u in units if model == "overall" or u["model"] == model]
        stats = {method: aggregate([u for u in group if u["method"] == method]) for method in METHODS}
        native = stats["Native"]
        for row in stats.values():
            row.update(cpri(row, native))
        for row in stats.values():
            row["CPRI_over_native"] = ratio(row["CPRI"], native["CPRI"])
        stats["B0_vs"] = {method: pair_metrics([p["outcome"] for p in pairs if p["opponent"] == method
                                                 and (model == "overall" or model == p["model"])])
                          for method in METHODS[1:]}
        result[model] = stats
    return result

