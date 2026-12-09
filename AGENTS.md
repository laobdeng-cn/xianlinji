# 鲜邻集项目 Agent 协作

本文件规定整个 `xianlinji` 项目的默认协作方案，适用于仓库内各应用、服务和模块。用户对某项任务有明确安排时，按该任务的要求执行。

## 模型分工

所有参与模型的思考档位统一为 **High**。代码开发和验收分开，由 Orchestrator 负责项目代码写入。

| 角色 | 职责 |
| --- | --- |
| **GPT‑6.2 Sol High** | 负责首轮需求梳理、方案规划、问题定位、验收条件和验证测试。读取源码和运行证据，整理问题并交给 Orchestrator。Sol 对项目代码只读，可运行构建、测试和模拟器，记录验收结果。 |
| **Orchestrator（Neon High 规划，Hydrogen High 执行）** | 负责首轮开发和后续返工。按方案实施功能、修复问题、编写或维护随项目交付的测试，处理集成中的代码冲突，提交代码差异与自测证据。 |
| **Gemini 4 Carbon High（独立验收会话）** | 首轮结果不理想时，从 Sol 接手问题定位与验证测试。复盘实际差异、运行结果和用户反馈，给出可复现的问题和修复方向。Carbon 对项目代码只读，开发仍由 Orchestrator 执行。 |
| **Claude Opus 5.5 High** | 仅在 Sol、Orchestrator 和 Carbon 三方共同排查后，问题仍无法解决或效果仍无法优化，或用户明确要求时启用。负责分析方案、定位问题和排查根因。由 Orchestrator 实施其建议。 |

## 工作流程

1. **首轮。** Sol 明确范围、保留行为与验收条件。Orchestrator 在隔离工作区开发并自测。Sol 对收到的版本独立验收。
2. **首轮结果不理想。** 验收未通过，或用户反馈效果不符合预期时，由独立的 Carbon High 会话接手定位和复验。Orchestrator 根据定位结论返工并提交新版本。Carbon 重跑原失败场景和受影响的回归项，Sol 汇总结果。
3. **疑难升级。** Sol、Orchestrator 和 Carbon 三方共同排查后，问题仍无法解决或效果仍无法优化时，交给 Opus High 分析。用户也可明确要求直接启用 Opus。Sol 汇总已有的定位、返工及验证证据，说明具体卡点。Orchestrator 落实代码，由当前验收方复测。
4. **每次交付。** 最终回复附上 **「模型分工」**，列明实际使用的模型、各自负责的定位、开发或验收工作，以及已核实的档位。档位无法核实时如实标明。交付同时说明已通过、未通过和待验证的事项，并给出实际验收平台及可查看的证据。

## 验收标准

1. **开发前写明通过条件。** 按任务列出使用场景、正常入口、测试环境和数据、操作步骤、可观察的预期结果，以及受影响且需保留的行为。优先使用现有的构建、类型检查和定向回归。文档类小改动按内容和差异核对即可。
2. **小程序 UI 在微信模拟器实测。** 从正常入口进入页面，确认实际渲染并操作关键控件。按任务覆盖涉及的正常、空态和异常状态。对照参考图时，用相同或等效的屏宽核对首屏布局、图片、间距、底栏和安全区。截图应来自当前待验收构建，并注明设备尺寸和数据状态。H5 检查单独记录。
3. **业务改动按风险选择用例。** 涉及权限、库存、订单、支付、退款、迁移或发布时，在隔离环境选测与改动相关的边界，例如账号归属、数据兼容、库存变化、重复或迟到事件、失败重试和回滚。使用必要的脱敏数据或测试数据，记录模拟覆盖与实际环境覆盖。
4. **按版本判定。** 验收方在收到的版本上执行适用的检查，返工后沿用原通过条件。每项记为通过、未通过或待验证，并附结果或阻碍。必要项全部通过后标记验收完成。

## 交接证据

| 交接 | 提供的内容 |
| --- | --- |
| **Sol 派单给 Orchestrator** | 任务目标、允许读写的范围、基线提交或任务快照、参考资料、需保留的行为、逐项验收条件。 |
| **Orchestrator 提交验收** | 实际提交或可复核差异、受影响的文件或入口、自测命令与结果、运行截图或日志，以及仍待验证的事项。 |
| **Sol 转交 Carbon，或 Carbon 交回返工** | 出问题的版本和环境、测试数据状态、最短复现步骤、预期与实际结果、原验收条件、相关截图或日志。定位后补充文件与行号、影响和修复建议。 |
| **Carbon 复验，或按条件升级 Opus** | 复验时标明返工版本、原失败场景的重跑结果和回归证据。升级时提供已尝试的方案、已排除的原因，以及需要 Opus 判断的具体卡点。 |

Orchestrator 在明确授权的 worktree 或任务快照内编辑项目代码。工作区有未提交改动时，先确认归属并保留用户已有改动。交接材料仅包含任务所需的源码、测试和脱敏样本。`.env`、`backend/.private`、微信支付密钥、真实订单及资质材料留在原环境。

额度、工具权限或环境受阻时，继续能独立完成的检查，并为受影响的项目记录具体阻碍。如果验收步骤需要由可操作该环境的一方代跑，在证据中注明实际执行方，验收方根据当前版本的输出判定。

## 调用官方客户端

**Orchestrator 开发。** 使用已登录的官方 Antigravity CLI。通过 `agy models` 核对 Orchestrator 入口。在 Antigravity App 的 Orchestrator Settings 或 CLI 的 `/model` 中核对规划模型为 Gemini 4 Neon High，执行模型为 Gemini 4 Hydrogen High。无头调用以 CLI 实际读取的配置为准。下例的 `implementation_dir` 指向隔离工作区，`implementation_prompt` 写明可编辑文件和验收条件。

```sh
(
  cd "$implementation_dir" || exit 1
  agy --mode accept-edits --sandbox --model gemini-pro-orchestrator-neon --output-format stream-json -p "$implementation_prompt"
)
```

**Carbon 定位与复验，或 Opus 只读分析。** 使用独立会话，`review_dir` 指向脱敏快照，`review_prompt` 写明只读范围和所需证据。首轮返工复验使用 Gemini 4 Carbon High 的独立模型入口 `gemini-4-carbon-high`。满足「疑难升级」中的条件时，将 `review_model` 设为 `claude-opus-5-5-high`。

```sh
(
  cd "$review_dir" || exit 1
  agy --mode plan --sandbox --model "${review_model:-gemini-4-carbon-high}" --output-format json -p "$review_prompt"
)
```

**Sol 规划与验收。** 在 Codex 中选用 GPT‑6.2 Sol High。从 Antigravity 调用 Codex 进行只读检查时，可使用下例。测试需要写入的构建输出、日志或截图放在允许写入的测试目录。

```sh
codex exec -C "$review_dir" --model gpt-6.2-sol -c 'model_reasoning_effort="high"' --sandbox read-only "$review_prompt"
```

各客户端使用已有登录状态及当前审批设置。任务授权仅覆盖本次工作范围，订阅凭据由各自客户端管理。

[Antigravity 模型配置](https://antigravity.google/docs/models#select-orchestrator) · [Antigravity 无头模式](https://antigravity.google/docs/cli/headless/) · [执行模式](https://antigravity.google/docs/cli/modes/) · [Codex 非交互模式](https://learn.chatgpt.com/docs/non-interactive-mode)
