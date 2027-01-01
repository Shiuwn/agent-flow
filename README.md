# Agent Flow

把一个明确的 Git 项目需求交给多个独立角色，保留每轮报告、证据、补丁和审批记录。可单独使用 CLI 或 stdio MCP。MC 适配器按需安装，普通 MC 任务不进入流程。

## 开始使用

需要 macOS 或 Linux、Python 3.11+、PyYAML 6、Git 和一个可用的执行器。默认配置调用 Codex CLI，使用本机登录和额度。选择下方通用执行器时无需安装 Codex。仅在自己信任的仓库运行。

```sh
git clone https://github.com/Shiuwn/agent-flow.git
cd agent-flow
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHON="$PWD/.venv/bin/python" ./install.sh
export PATH="$HOME/.local/bin:$PATH"
agent-flow workflows
agent-flow status
```

安装器只创建本地启动脚本，保留源码目录和 Python 环境。更换位置后重跑安装器。执行时从指定仓库当前 HEAD 分出 claude/agent-flow-af-… 分支及独立工作树，不包含原目录未提交文件、依赖或 .env。source_dirty 表示原目录当时有未提交内容。工作流不会自动配备项目依赖或密钥。

```sh
agent-flow run "新增导出按钮并支持键盘操作" --cwd "$HOME/projects/demo"
agent-flow run plan "查明保存失败原因，增加回归测试。先只出方案" --cwd "$HOME/projects/demo"
agent-flow review
# 使用上一步返回的 af- 编号
agent-flow report "$ID"
agent-flow show "$ID"
agent-flow approve "$ID" "$VERSION"
# 完成开发、独立审查和验证后，查看新版本，再选择退回或验收
agent-flow revise "$ID" "$NEW_VERSION" "补充超时后重试和重复提交场景"
```

省略名称或填写 auto 时，引擎先启动一次只读分诊，在下表的七种流程中选择，状态和报告会显示依据。明确只查原因时可直接进入 research。只有明确要求修复且分诊判定低风险时才允许自动选择 bugfix。其他写入流程先审批方案，常见计费和高风险词另有规则保护。分诊结果无效会停止。选择器依赖模型和文字匹配，不能保证识别所有风险。手动指定名称仍沿用原流程。

默认异步执行。run --wait 等待下一个暂停点，终端关闭后可查询 status。review 列出跨项目的决策和验收项。report 是可读交付材料，可重定向到本地文本文件。show 返回 JSON、全部历史和补丁路径。版本号使用当前 approval 字段。审批前检查实际工作树、基线与证据，结果可能包含不可信文字。不要执行报告中不明指令。

| 流程 | 阶段 |
| --- | --- |
| research | 只读调研 → 独立审查 → 本人确认 |
| bugfix | 架构师 → 开发 → 并行审查与 QA → 本人验收 |
| plan | PM → 架构师 → 本人批方案 → 开发 → 并行审查与 QA → 产品验收 → 本人验收 |
| feature | PM → 架构师与设计师并行 → 本人批方案 → 开发 → 并行审查与 QA → 产品验收 → 本人验收 |
| ui | PM → 设计师 → 本人批方案 → 开发 → 并行审查与 QA → 产品验收 → 本人验收 |
| billing | plan 流程，增加并行成本审计 |
| optimization | 架构师 → 本人批方案 → 开发 → 并行代码审查、QA 和性能验收 → 本人验收 |

## 查看进度和任务拆解

运行 `agent-flow board` 打开本机网页，或 `agent-flow board --no-open` 只在终端显示带访问令牌的链接。服务仅监听 127.0.0.1，默认随机端口，每 3 秒读取工作流状态。请勿分享链接。按 Ctrl+C 停止看板，不影响后台工作流。启用 MC 插件后，也可用 `mc flow board`。

- `agent-flow tree "$ID"` 和 `mc flow tree "$ID"` 显示阶段、并行角色和实际报告中的编号条目。`show` 同时返回 pipeline 和 items。选择阶段可读该角色的交付、证据和未验证项。执行记录保留返工前的历史。旧运行仅有阶段级记录时不会补造每个角色的耗时。
- PM 和架构师的报告用 T01 标记拟实施的子任务，AC01 标记验收用例，B01 标记待决策问题。按编号归并，优先保留前序定义。没有交付的条目不会凭空生成。子任务清单不表示已启动独立开发进程，验收用例也不是已通过的测试。
- 网页无写入接口。核对报告与当前版本后，复制操作命令，在终端检查并执行。退回和重试要先填理由，批准只对所见版本有效。MC 启动的流程使用 MC 命令，独立启动的流程使用 agent-flow 命令。

## 审批、返工和恢复

- plan 和 owner 是两个独立的人工关口。版本绑定需求、配置、历史报告、修改意见和 Git 工作树快照。快照包含 HEAD、暂存和未暂存差异及 Git 可见的新文件，不覆盖 ignored 文件、外部服务和运行环境。工作树变动后旧版本会被拒绝。恢复到审查版本再操作；需要改变范围时开启新流程。
- 每个角色单独启动执行器，只有 developer 请求 workspace-write，其他角色请求 read-only。检查到只读阶段改动 Git 内容会停止。所有角色都需要证据。方案审批之前的 PM、架构师和设计师若明确通过且没有编号待决策问题，可以把后续验证事项保留在 unverified 中交接。当前阶段缺条件时必须明确返回 blocked。其他阶段仍会拦截未验证项，开发空补丁也不能通过。执行失败为 failed，缺少条件为 blocked，审核退回为 rework。开发后退回自动回到开发，独立复验。默认第 3 次失败转 decision，等待你处理。通过只代表该角色报告通过，无法证明报告本身完全真实。
- `agent-flow pause "$ID"` 在当前阶段结束后暂停。`agent-flow resume "$ID"` 手动继续。进程异常退出后如状态仍是 running，resume 会检查锁，确认无运行者后转 failed。先检查工作树和仍在运行的子进程，避免重复执行。`agent-flow retry "$ID" "依赖已备齐，重新验证"` 只用于 failed、blocked 或 decision。不会自动重试超时调用。验收 accepted 仅记入记录，不自动合并、推送、部署、支付或清除工作树。
- 数据默认保存在 ~/.agent-flow，使用 AGENT_FLOW_HOME 可切换实例。runs.sqlite 是本地明文状态库，artifacts/ 保存每轮结果、日志和补丁，worktrees/ 是交付工作区。敏感信息不要放入任务。验收后自行保留改动并按项目规则合并；确认已合并且无未提交改动时才用 git worktree remove 移除。
- 运行环境继承本机权限与可见凭据。只读、写入限制取决于执行器的沙箱和工具配置。本机所有者 CLI 是操作约定，不提供多用户身份认证。角色和自定义程序不可视为强隔离的安全边界。

## 在没有 Codex 的环境运行

将以下配置保存到 `~/.agent-flow/config.yaml`，把路径换成平台提供的可执行适配器。一次配置覆盖自动分诊和全部角色。已有项目的角色级覆盖优先，已有运行沿用启动时的配置。运行命令不变。

```yaml
executor: host
parallelism: 3
max_failures: 3
timeout_seconds: 1800
executors:
  host:
    type: json-stdio
    command: [/absolute/path/to/platform-adapter]
```

每个角色在独立进程中运行，当前目录为本轮 Git 工作树。适配器从 stdin 读取一个 UTF-8 JSON 对象。

- `version` 固定为 1，`model` 为可选模型名或 null。
- `mode` 为 `read-only` 或 `workspace-write`。适配器负责落实权限，无法保证时应停止并返回非零退出码。
- `instructions` 是阶段说明，`context` 包含 role、task、output_schema 和当前阶段的交接数据。模型需要同时得到说明和上下文。
- stdout 只写符合 `context.output_schema` 的一个 JSON 对象。自动分诊输出 workflow、reason 和 low_risk_fix，其余角色输出 status、report、evidence 和 unverified。日志写 stderr。失败不会回退到 Codex。

可参考 `tests/test_engine.py` 中的 `test_platform_without_codex` 查看模拟接入。普通聊天 CLI 需要适配输入输出和权限才能用于执行。仅让平台调用 MCP 时，无需实现执行器。

## 扩展

默认文件位于本仓库。同路径用户文件优先，例如 ~/.agent-flow/roles/qa.md、~/.agent-flow/projects/demo.yaml。用户配置仅影响新运行。项目名取 Git 根目录名。自定义 config.yaml 会完整替换默认文件。

- roles/ 放角色职责 Markdown。projects/ 放项目约束、角色追加指令和可选的 models、executors 映射，键为角色名。示例见 projects/demo.yaml。
- workflows/ 每一步可为角色名、parallel 角色列表或 approval 关口。写入流程必须包含开发前规格、单独开发阶段及后续 reviewer 和 qa，结尾必须为 owner。parallelism 限制单次运行的并行度，默认 3。不同运行之间不设全局上限。
- 默认 codex 适配器使用 exec、--ephemeral、--no-subagents、--sandbox、--output-schema 和 --output-last-message。也可注册受信任的本机程序，不经过 shell。command 类型自行负责隔离、权限及计费。

```yaml
# ~/.agent-flow/config.yaml
executor: codex
parallelism: 3
max_failures: 3
timeout_seconds: 1800
executors:
  codex: {type: codex, command: [codex]}
  local: {type: command, command: [/absolute/path/to/adapter]}
```

为项目配置 `executors: {reviewer: local}` 即可替换审查员。程序从 stdin 读取说明及最后一行 JSON，上下文包括原需求、相关交接和验收标准。环境变量 AGENT_FLOW_ROLE、AGENT_FLOW_MODE 指定角色和权限，stdout 只输出一个 JSON 对象。

```json
{"status":"pass","report":"核验结果","evidence":["验证命令与实际结果"],"unverified":[]}
```

## MC 与 MCP

在已支持插件的个人版 MC 使用以下命令。独立 MC 版本把 mc 改成 codex-mc。

```sh
mc plugin install agent-flow
mc plugin enable agent-flow
mc plugin status agent-flow
mc flow run --cwd "$HOME/projects/demo" feature "增加新手引导"
mc flow review
mc plugin disable agent-flow
mc plugin uninstall agent-flow
```

MC 通过版本化 JSON 子进程接口传递任务。MC 可只读查看同一数据目录内的全部运行，独立启动的流程仍需通过 agent-flow 自行重试、批准或退回。禁用或卸载会移除激活标记，当前阶段可完成，下一阶段暂停。重新启用后明确 resume，不会自动恢复或重放。卸载后可改用独立 agent-flow 继续，接管执行后该运行归独立端。旧对话需要重新加载工具。

不依赖 MC 时可将 `agent-flow mcp` 注册为项目级 stdio 服务，启动目录必须是目标 Git 仓库。只允许当前项目的独立运行。API 提供 flow_run、flow_status、flow_show、flow_pause、flow_resume、flow_retry、flow_revise，没有批准工具；本人用终端 approve。无需同时启用两个入口。

## 从 Pi 或 Antigravity CLI 调用

在目标 Git 项目根目录运行对应命令。下例假设已安装 Agent Flow，客户端支持 stdio MCP。Pi 使用项目配置，agy 命令会修改客户端的 MCP 配置。

```sh
pi mcp add agent-flow --local --cwd "$PWD" -- "$HOME/.local/bin/agent-flow" mcp
agy mcp add --type stdio agent-flow "$HOME/.local/bin/agent-flow" mcp
```

重新加载客户端，先调用 `flow_status` 检查连接。服务以启动目录识别项目，若客户端不继承项目目录，请用固定到目标仓库的启动脚本。仅在信任的项目启用。

MCP 客户端负责发起和查询流程，默认各角色仍由 Codex 执行。若希望 Pi 或 agy 担任某个角色，需要按上文的 command 接口自行适配非交互调用、权限和 JSON 输出。不要直接把命令名当成适配器，也不要自动跳过工具授权。

## 验证

```sh
python3 -m unittest discover -s tests
python3 tests/verify_codex.py
```

单元测试使用临时仓库和模拟执行器。可选集成测试需要已安装 launcher、Codex CLI 和本地端口，在空 HOME 中使用仅监听回环的模拟 Responses 服务。测试不需要真实项目、云凭据或付费模型。

### 通过 MC Inbox 确认

启用对应版本的 MC 插件后，可在本机 tmux Inbox 的流程详情里操作。按 V 读报告，R 在阻塞时补充决定并重试，在审批阶段退回修改；A 仅用于方案批准或最终验收。多行输入用 Enter 换行、Tab 预览，Ctrl+G 才提交，Esc 取消。独立运行仍归独立端。终端通过 owner-decision 从标准输入接收一次性决策快照，事务内核对来源、阶段、轮次、更新时间和工作树版本。MCP 没有批准工具，网页仍为只读。
