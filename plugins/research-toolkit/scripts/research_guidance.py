"""Problem-selected methods from named blocks in the existing references."""
from __future__ import annotations
from pathlib import Path
import re

TOOLKIT = Path(__file__).resolve().parents[1]
# Agent-facing guidance for unresolved fields, not a questionnaire to forward.
BRIEF_FIELDS = {
    "question": "Use the stated topic; ask what the user wants to understand or decide only if unclear.",
    "audience": "Infer the report's target readers and intended use from context; ask only if different uses would change the report.",
    "scope": "Propose specific subjects, places and dates to cover; explain consequential alternatives before asking the user to choose.",
    "output": "Propose a concrete deliverable in the requested format and language; clarify only constraints that cannot be inferred.",
    "depth": "Describe the questions to answer and the comparisons, explanations or evidence the result will contain; clarify consequential trade-offs with concrete examples.",
    "evidence_standard": "Apply suitable source standards and supplied materials; ask only about required materials, access or evidence constraints needing a user decision.",
}
BRIEF_FIELDS_ZH = {
    "question": "沿用已给出的题目；只有目标不明时，才询问用户想理解什么或据此决定什么。",
    "audience": "从上下文判断报告目标读者与用途；只有不同用途会改变报告时才询问。",
    "scope": "先提出具体覆盖哪些对象、地区和时段；需要用户取舍时，说明实际备选及其影响。",
    "output": "依据已知形式和语言提出具体交付物；仅澄清无法推断的必要限制。",
    "depth": "先说明要回答哪些问题、完成哪些比较和解释、提供什么证据；需要取舍时用具体成果差别提问。",
    "evidence_standard": "采用适当的来源标准并沿用已提供材料；仅询问需要用户决定的必读材料、访问条件或证据限制。",
}
STAGE_FILES = {
    "brief": ["references/research-workflow.md"],
    "collect": ["references/research-workflow.md", "references/research-standard.md"],
    "analyze": ["references/research-standard.md"],
    "draft": ["references/writing-style.md"],
    "review": ["references/subagents-and-review-loop.md"],
    "revise": ["references/writing-style.md", "references/subagents-and-review-loop.md"],
    "final": ["references/quality-gates.md", "docs/delivery-verification.md"],
}
def normalize_language(language: str) -> str:
    if language in ("zh", "zh-CN"):
        return "zh"
    if language == "en":
        return "en"
    raise ValueError('language must be "en" (English), "zh" or "zh-CN" (Chinese).')



# Named blocks survive heading renumbering and keep one maintained method original.
METHODS = {
    'brief': ('references/research-workflow.md', ['brief', 'spec', 'units', 'depth']),
    'collect': ('references/research-workflow.md', ['sources', 'claims']),
    'evidence': ('references/research-standard.md', ['evidence', 'source-safety']),
    'analyze': ('references/research-standard.md', ['research-loop', 'lenses']),
    'write': ('references/writing-style.md', ['writing', 'language-style']),
    'writing-examples': ('references/writing-style.md', ['writing-examples']),
    'review': ('references/subagents-and-review-loop.md', ['review']),
    'audit': ('references/subagents-and-review-loop.md', ['audit']),
    'acceptance': ('references/subagents-and-review-loop.md', ['acceptance']),
    'deliver': ('references/quality-gates.md', None),
    'delivery-records': ('docs/delivery-verification.md', None),
    'compare': ('references/optional-analysis-lenses.md', ['compare']),
    'explain': ('references/optional-analysis-lenses.md', ['explain']),
    'synthesize': ('references/optional-analysis-lenses.md', ['synthesize']),
    'recommend': ('references/optional-analysis-lenses.md', ['recommend']),
    'depth': ('references/research-workflow.md', ['depth']),
    'assemble': ('references/research-workflow.md', ['assembly']),
    'delegate': ('references/subagents-and-review-loop.md', ['delegate']),
    'resume': ('references/task-continuity.md', None),
}
STAGE_METHODS = {
    'brief': ['brief'], 'collect': ['collect', 'evidence'],
    'analyze': ['analyze', 'evidence'], 'draft': ['write'],
    'review': ['review'], 'revise': ['write', 'review'],
    'final': ['deliver'],
}


def method_index(stage: str) -> dict:
    if stage not in STAGE_METHODS:
        raise ValueError('stage must be brief/collect/analyze/draft/review/revise/final.')
    return {'stage': stage, 'guidance': [], 'available_methods': list(METHODS)}


WRITER_BOUNDARY = {
    "en": (
        "Write one complete report for the stated reader. For every key conclusion identify the supporting "
        "original and location, the strength and limits of the inference, and what evidence or condition would "
        "change the recommendation. Separate a source's claims from measured results. Convenience, self-selected "
        "or local inspection samples cannot establish population rates or causation. Preserve counterevidence. "
        "Check figures, units, signs, denominators and thresholds across tables and prose. Meet every explicit "
        "length, depth and format requirement. Plan briefly, then give the decisive evidence and calculations "
        "once. Leave room for independent verification within the shared allowance. Omit process narration. "
        "When subgroup weights or mix change, separate within-group changes from composition/mix effects."
    ),
    "zh": (
        "按题面为指定读者一次交付完整报告。每项关键结论都交代哪条原件的何处支持、证据允许多强的判断、"
        "什么新证据或条件会改变建议。区分来源自述与实测结果，保留反证。便利样本、自招样本、局部抽检"
        "不能单独证明总体比例或因果关系。逐项核对表格与正文的数值、单位、方向、分母和等号边界。"
        "满足题面全部篇幅、深度与格式要求。简短规划，关键论据与计算讲透一次，删去重复背景和过程叙述，"
        "让同一预算足以完成独立核查。分项权重或构成变化时，分别说明组内变化与结构权重效应。"
    ),
}


def writer_guidance(language: str = "en") -> dict:
    """Keep both maintained writing blocks, excluding navigation and operator checks."""
    lang = normalize_language(language)
    guide, = guidance("draft", lang, ["write"])["guidance"]
    sections = re.split(r"(?m)^## ", guide["content"])[1:]
    skip = {"Before Independent Review", "独立审阅前核对"}
    if sum(section.splitlines()[0] in skip for section in sections) != 1:
        raise ValueError("Missing or ambiguous independent review section in writing guidance.")
    writing = "\n\n".join("## " + s.strip() for s in sections if s.splitlines()[0] not in skip)
    writing = re.sub(r" For cross-topic synthesis see \[assembly\].*|跨主题综合可参考\[组稿\].*", "", writing)
    prompt = WRITER_BOUNDARY[lang] + "\n\n" + writing
    size = len(prompt.encode("utf-8"))
    if size > {"en": 3600, "zh": 3200}[lang]:
        raise ValueError("Writer guidance exceeds its UTF-8 budget.")
    return dict(stage="draft", role="writer", language=lang, boundary=WRITER_BOUNDARY[lang],
                writing=writing, prompt=prompt, bytes=size)


def guidance(stage: str, language: str = 'en', methods: list[str] | None = None, role: str | None = None) -> dict:
    if role is not None:
        if role != "writer" or stage not in ("draft", "revise") or methods is not None:
            raise ValueError("Use role writer only for draft or revise without explicit methods.")
        writer = writer_guidance(language)
        path = METHODS["write"][0]
        if writer["language"] == "zh":
            path = path.replace(".md", ".zh-CN.md")
        return dict(stage=stage, role=role, language=writer["language"], prompt=writer["prompt"],
                    bytes=writer["bytes"], guidance=[dict(path=path, methods=["write"], content=writer["writing"])])
    language = normalize_language(language)
    result = method_index(stage)
    selected = STAGE_METHODS[stage] if methods is None else methods
    if not isinstance(selected, list) or not selected or any(not isinstance(m, str) or m not in METHODS for m in selected):
        raise ValueError('methods: use a nonempty list from ' + ', '.join(METHODS) + '.')
    files = {}
    for method in dict.fromkeys(selected):
        name, blocks = METHODS[method]
        if language == 'zh':
            name = name.replace('.md', '.zh-CN.md')
        text = (TOOLKIT / name).read_text(encoding='utf-8')
        entry = files.setdefault(name, {'path': name, 'content': '', 'methods': []})
        entry['methods'].append(method)
        if blocks is None:
            entry['content'] = text
            continue
        if not entry['content']:
            entry['content'] = text.split('<!-- method:', 1)[0].split('\n## ', 1)[0].strip() + '\n\n'
            if method in {"review", "audit", "acceptance"}:
                # Keep the bilingual navigation in the document, outside v2 role instructions.
                entry['content'] = entry['content'].replace(
                    '[English](subagents-and-review-loop.md) | [简体中文](subagents-and-review-loop.zh-CN.md)\n\n', '')
        for block in blocks:
            begin, end = f'<!-- method:{block} -->', f'<!-- /method:{block} -->'
            if text.count(begin) != 1 or text.count(end) != 1:
                raise ValueError(f'Method {block} is missing or duplicated in {name}.')
            section = text.split(begin, 1)[1].split(end, 1)[0].strip()
            if section not in entry['content']:
                entry['content'] += section + '\n\n'
    result['guidance'] = list(files.values())
    return result
