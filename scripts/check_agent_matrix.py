"""Render both language views of the maintained host inventory."""
import argparse
from pathlib import Path
import re
import json

from agent_session import HOSTS

ROOT = Path(__file__).resolve().parents[1]
WORDS = {'documented': ('Documented', '有接入说明'), 'exercised': ('Run recorded', '有运行记录'),
         'packaged': ('Packaged', '有插件包'),
         'unverified': ('—', '—'), 'released': ('Released', '已发布'),
         'preview': ('Preview', '预览'), 'experimental': ('Experimental', '实验')}


def cards(hosts, zh):
    lang, suffix = ('zh', '.zh-CN') if zh else ('en', '')
    setup = ['| 客户端 | 首次任务入口 | 指南 |' if zh else '| Client | First-task route | Guide |', '| --- | --- | --- |']
    title = '宿主能力' if zh else 'Host capabilities'
    intro = ('这张表列出本项目有依据的接入方式。横线表示此项未在 Toolkit 登记。宿主可以自行派原生子 Agent。内置执行器还可以按空位排队，处理审计、改稿和最终复查。'
             if zh else 'The table lists routes with evidence for this project. A dash means this combination has no Toolkit evidence recorded. Hosts can dispatch their own subagents. A bundled driver can also queue work, revise and complete final checks.')
    matrix = ['<a id="capabilities"></a>', '', '### '+title, '', intro, '',
              '| 客户端 | 指南状态 | 插件 | 宿主子 Agent | Toolkit 自动派工 | 依据 |' if zh else
              '| Client | Guide status | Plugin | Host subagents | Toolkit driver | Evidence |', '| --- | --- | --- | --- | --- | --- |']
    edits = {}
    for key, host in hosts.items():
        name = host['name_'+lang]
        route = host['install_'+lang]
        label = host['guide_'+lang]
        guide = host.get('guide_slug', key)
        setup.append(f'| {name} | {route} | [{label}]({guide}.md) |')
        evidence = '../'+host['evidence']
        values = {k: WORDS[host[k]][int(zh)] for k in ('plugin','native_subagents')}
        if host['plugin'] == 'exercised':
            values['plugin'] = 'CLI 生命周期已验证' if zh else 'CLI lifecycle tested'
        elif host['plugin'] == 'packaged':
            values['plugin'] = 'ZIP 结构已验证' if zh else 'ZIP layout checked'
        driver = host['driver'] or '—'
        proof = '记录' if zh else 'Record'
        matrix.append(f"| {name} | {WORDS[host['status']][int(zh)]} | {values['plugin']} | {values['native_subagents']} | {driver} | [{proof}]({evidence}) |")
        if not zh:
            card = f"**Entry**　{route}. "
            if host["driver"]:
                card += f" Bundled dispatch driver: `{driver}`. "
            if guide != key:
                edits[f"{key}.md"] = f"See the [{name} installation guide]({guide}.md)."
            edits[f"{guide}.md"] = card + " [Host capabilities](README.md#capabilities)"
    edits[f'README{suffix}.md'] = '\n'.join(setup+['']+matrix)
    return edits


def check(write=False):
    data = json.loads((ROOT/'integrations/capabilities.json').read_text(encoding='utf-8'))
    hosts = data['hosts']
    if data['schema_version'] != 2 or {v['driver'] for v in hosts.values() if v['driver']} != set(HOSTS):
        raise ValueError('Host inventory does not match the bundled drivers')
    for zh in (False, True):
        wanted = {p.name for p in (ROOT/'agents').glob('*.md') if ('.zh-CN.' in p.name) == zh}
        entries = cards(hosts, zh)
        if set(entries) != wanted:
            raise ValueError('Host guide inventory differs: '+str(set(entries)^wanted))
        for name, body in entries.items():
            path = ROOT/'agents'/name
            source = path.read_text(encoding='utf-8')
            new, count = re.subn(r'<!-- hosts:start -->.*?<!-- hosts:end -->',
                                 lambda _: '<!-- hosts:start -->\n'+body+'\n<!-- hosts:end -->', source, flags=re.S)
            if count != 1: raise ValueError('Expected one host view in '+name)
            if new != source:
                if not write: raise ValueError('Stale host view in '+name+'; use --write')
                path.write_text(new, encoding='utf-8', newline='\n')
    for name, host in hosts.items():
        if host['status'] not in ('released', 'experimental', 'preview') or not host['evidence'] or not (ROOT/host['evidence']).is_file():
            raise ValueError('Missing status or evidence for '+name)
    print(f'Verified {len(hosts)} English host guides, both language matrices and {len(HOSTS)} bundled drivers.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    check(parser.parse_args().write)
