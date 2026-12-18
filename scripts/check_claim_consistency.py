"""Compare public statements about new reviews with the implemented contract."""
import argparse
import json
from pathlib import Path
import re

from cli_spec import ACTIONS
from host_review import CONTRACT4_GROUPS, DIMENSIONS, REVIEW_GROUPS
from research_routes import ROUTES
from research_workflow import CURRENT_REVIEW_CONTRACT

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = ('README', 'SKILL', 'agents/README')
MARKER = re.compile(r'(<!-- current-review -->).*?(<!-- /current-review -->)')
STALE = re.compile(r'\bseven (?:distinct )?independent (?:agents?|contexts?|reviewers?)\b|七位独立(?:的)?(?:\s*Agent|评审)|七个独立(?:的)?(?:上下文|审阅者)|Show the finished report for my acceptance|把成稿交给我验收|等待(?:人工|用户)验收', re.I)


def check(write=False):
    claims = json.loads((ROOT/'docs/claims.json').read_text(encoding='utf-8'))
    flattened = [name for group in REVIEW_GROUPS.values() for name in group]
    actual = (CURRENT_REVIEW_CONTRACT, len(REVIEW_GROUPS), len(DIMENSIONS), len(ACTIONS))
    if CURRENT_REVIEW_CONTRACT != 3 or sorted(sum(CONTRACT4_GROUPS.values(), [])) != sorted(DIMENSIONS):
        raise ValueError('Layered review must remain opt-in and cover all seven perspectives')
    if tuple(claims[k] for k in ('review_contract','review_groups','perspectives','cli_actions')) != actual or sorted(flattened) != sorted(DIMENSIONS):
        raise ValueError('Published figures differ from the runtime review groups or CLI actions')
    if claims['entries'] != ['Skill','Plugin','CLI']:
        raise ValueError('Entry inventory differs from the documented interfaces')
    if tuple(claims['task_routes']) != ROUTES:
        raise ValueError('Published routes differ from the managed workflow')
    for workflow in (ROOT/'.github/workflows').glob('*.yml'):
        for action in re.findall(r'(?m)^\s*(?:-\s+)?uses:\s*([^#\s]+)', workflow.read_text(encoding='utf-8')):
            if not action.startswith('./') and not re.fullmatch(r'[^@]+@[a-f0-9]{40}', action):
                raise ValueError('Unpinned workflow action: '+action)
    for lang, suffix in [('en',''),('zh','.zh-CN')]:
        for stem in (*ENTRIES, 'docs/research-guide') if lang == 'en' else ENTRIES:
            path = ROOT/(stem+suffix+'.md')
            old = path.read_text(encoding='utf-8')
            if stem == 'SKILL':
                required = ('python3 scripts/research_workflow.py', 'python3 scripts/material_calculation.py',
                            'python3 scripts/check_delivery.py', 'status --workspace ../research-work --task TASK --view summary', 'check-draft --enforce',
                            'start', 'save --enforce-draft', 'review', 'finish', '--task-root',
                            'host_task', 'evidence_paths', 'host_results', 'delivery_message', '#fragment', 'next_command',
                            '`claims`', 'PDF', 'completed: true', 'scripts/check_delivery.py DIR --require-complete')
                guardrails = (('Self-checks cannot replace independent review', 'Never silently downgrade',
                               'explicit user decision', 'self-selected', 'another entity')
                              if lang == 'en' else ('作者自检不能代替独立审阅', '不得静默降级', '用户明确决定',
                                                    '自招样本', '乙主体'))
                missing = [part for part in required + guardrails if part not in old]
                if missing:
                    raise ValueError(f'{path}: missing workflow safeguards {missing}')
            new, count = MARKER.subn(lambda m: m[1]+claims[lang]+m[2], old)
            if count != 1: raise ValueError('Expected one current review rule in '+str(path))
            if old != new:
                if not write: raise ValueError('Stale current review rule in '+str(path))
                path.write_text(new, encoding='utf-8', newline='\n')
    paths = [*ROOT.glob('README*.md'), *ROOT.glob('SKILL*.md'), ROOT/'AGENTS.md', ROOT/'REVIEW.md',
             *(ROOT/'agents').rglob('*.md'), *(ROOT/'references').rglob('*.md'),
             *(ROOT/'examples').rglob('*.md'), *(ROOT/'plugins/research-toolkit').rglob('*.md')]
    docs = ROOT/'docs'
    # Dated releases retain their original task contract.
    paths.extend(path for path in docs.rglob('*') if path.suffix == '.md'
                 and 'releases' not in path.relative_to(docs).parts)
    errors = []
    for path in paths:
        for i, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if STALE.search(line):
                errors.append(f'{path.relative_to(ROOT)}:{i}: obsolete public instruction')
            # Only claims about newly created tasks have the current contract. Saved v2 plans remain valid evidence.
            for match in re.finditer(r'(?:new (?:full.report )?tasks?|current tasks?|当前任务|新建全稿|新全稿任务)[^.;。\n]{0,70}?(?:progress\.)?review_contract\s*:\s*(\d+)', line, re.I):
                if int(match[1]) != CURRENT_REVIEW_CONTRACT: errors.append(f'{path.relative_to(ROOT)}:{i}: wrong new-task contract')
    if errors: raise ValueError('\n'.join(errors))
    print(f'Current publication rules match contract {actual[0]}, {actual[1]} groups, {actual[2]} perspectives and {actual[3]} CLI actions.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    check(parser.parse_args().write)
