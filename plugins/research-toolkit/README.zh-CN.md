# 研究工具箱插件

[English](README.md) | [简体中文](README.zh-CN.md)

插件包含研究 Skill、完整方法和提供九个动作的本地 CLI。Agent 使用已有能力检索、分析与写作。管理任务时，CLI 仅需 Python 3.10+ 标准库。

通过宿主的插件安装机制加载完整解压目录。[安装和更新](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/installation-versioning.zh-CN.md)

重开会话并选择 Research Toolkit。提供研究问题或已有报告、来源和用途。需要保留可续做的任务记录时使用 CLI。

## 包内命令

在解压后的插件根目录运行。第一条命令读取简报方法。第二条需要已有任务正在等待审计，输出的模板将判断和依据留给审计者填写。

```sh
python scripts/research_workflow.py guide --stage brief
python scripts/research_workflow.py review --scaffold-audit --workspace WORKSPACE --task TASK_ID
```

[审计与复查](docs/review-completion.zh-CN.md) · [离线研究方法](references/research-workflow.zh-CN.md) · [评审分工](references/subagents-and-review-loop.zh-CN.md) · [接续原任务](references/task-continuity.zh-CN.md)

**[完整安装与使用说明](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/usage-modes.zh-CN.md)** · [研究入口](SKILL.zh-CN.md) · [完整规范](references/research-standard.zh-CN.md)

新建工具管理任务通过独立 Agent 分组审阅、审计和判断就绪，按宿主可用名额执行。当前报告通过独立最终复查后，`finish` 记录完成，Agent 直接交付成稿。原生委派沿用宿主已有访问权限。


维护时先修改仓库共用源码，再运行 `python scripts/build_plugin.py` 更新包内副本；`--check` 可核对一致性。

生成归属保存在 `.generated-files.json`。`--check` 只读地检查内容与受管路径集合；构建仅删除仍与归属哈希匹配的过期副本。手写元数据与非受管内容保留，归属不明或已修改的过期副本须先核对。
