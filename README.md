# 遗忘之外 / Beyond Forgetting

> 一名学生开始找工作，就能说他放弃考研了吗？用一组虚构记录，试着分清行动、猜测和已经确认的决定。

当前状态：AdventureX 2026 参赛方向与可运行本地原型。仓库只包含合成数据，不包含任何真实私人聊天、个人档案、Cookie、Token 或本地知识库内容。

## English summary

Beyond Forgetting is a local-first decision-memory calibrator for students facing major choices. It separates facts, inferences, and recommendations, keeps source and time evidence visible, surfaces conflicts, and asks the user to confirm what is still true. AI may propose candidates, but it cannot declare a personal fact as true on the user's behalf.

## 问题

同一个人会在不同时间把聊天、笔记和计划交给不同的 AI。旧材料可能仍写着“准备考研”，新记录却显示近期没有学习、正在考虑工作。模型很容易根据不同时间切片给出相反建议，而用户又可能把这些建议都当成对自己的客观描述。

“遗忘之外”不替用户做人生决定。它把来源、时间、事实、推断和建议放在一起，让用户看到冲突并亲自校准。

## 首批用户与场景

- 用户：正在面对重大选择的大学生。
- 合成场景：一名虚构学生在“考研还是先就业”之间犹豫。
- 核心结果：一份“当前决策档案”，列出已确认事实、开放问题、过期信息和下一步核验动作。

## 产品流程

```mermaid
flowchart LR
    A[粘贴文字或导入文件] --> B[保留来源与时间]
    B --> C[区分事实、推断、建议]
    C --> D[发现冲突或过期内容]
    D --> E[用户根据证据校准]
    E --> F[生成当前决策档案]
```

## 可运行原型

原型使用 Python 标准库提供本地网页与 SQLite 存储，PDF 文本提取使用 `pypdf`。当前分析器是可重复测试的本地规则实现，不调用外部模型；现场接入模型时仍必须遵守“用户确认事实”的边界。

```powershell
python -m pip install -r requirements.txt
python app\server.py
```

浏览器打开 `http://127.0.0.1:8765`，点击「载入合成案例」→「开始分析」。用内置样例可看到 10 条陈述和 3 处待校准内容。试着保留一处疑问，再看「当前决策档案」。当前判断规则围绕这一个案例编写，建议只用虚构文本。

已有其他资料时，程序会拒绝载入案例。重复载入同一案例会保留校准进度。已有校准后再次分析需要确认重置。若要单独试用，在新的 PowerShell 窗口中执行以下命令，让应用使用一个全新的测试库。先停止原有服务。

```powershell
$env:BEYOND_DB_PATH = Join-Path $env:TEMP ("beyond-" + [guid]::NewGuid() + ".db")
python app\server.py
```

临时目录里的数据库在停止服务后可能仍保留。应用不会自动删除测试库。

支持：

- 粘贴文字；
- 导入 Markdown、TXT、PDF；
- 来源和时间记录；
- 事实、推断、建议分类；
- 冲突与可能过期内容提示；
- 用户确认、标记过期、保留疑问或填写修正事实；
- 生成当前决策档案；
- 一键清空本地项目；
- 固定合成数据离线演示。

## 我的真实角色

这个方向来自我管理个人资料、比较不同 AI 建议时遇到的真实问题。我负责：

- 用户问题与 MVP 范围；
- 本地优先和最小披露的隐私边界；
- 数据结构、验收条件与测试场景；
- 合成案例、用户访谈和 Demo 叙事；
- 与 AI 编程代理协作实现，并逐项运行测试和核对结果。

我不是成熟的独立开发者，也不会把 AI 生成的代码包装成独立手写成果。

## 已有实践依据

我此前参与搭建了一套本地优先的知识沉淀系统，负责需求、隐私边界、风险检查和验收，代码实现有 AI 编程代理参与。提交本案例前重新核验的结果包括：

- 当前统一记录 19,716 条；
- 19,675 条旧记录完成双次幂等迁移，第二次新增 0 条；
- 19,675 条、512 维语义索引；
- B 站与知乎各 20 条双次导入试点；
- 78 项回归测试通过；
- 私人 Vault、运行配置、原始数据、模型与索引均不进入 Git。

这些数字只用于说明需求与验收经验；真实数据本身不在本仓库中。

## 隐私边界

1. 原始资料默认只存本机。
2. 公开 Demo 只使用合成数据。
3. 未来模型接口只接收用户主动选择的必要片段。
4. 模型只能建议候选分类和冲突，不能自动确认个人事实。
5. 用户可以删除整个本地项目和所有派生数据。

详见 [隐私边界](docs/privacy-boundary.md)。

## 72 小时范围

- 必做：导入、来源、冲突、用户校准、决策档案。
- 有余力再做：模型结构化提取、冲突解释、导出档案。
- 明确不做：平台账号直连、真实私人数据公开演示、心理诊断、替用户做升学或职业决定。

## 验收目标

- 文本、MD、TXT、PDF 各完成一次导入；
- 每条陈述可看到来源和时间；
- 用户能够修正或拒绝系统判断；
- 模型或网络不可用时仍能用合成数据演示；
- 至少 10 名现场测试者完成流程并留下问题记录。

## 文档

- [产品规格](docs/product-spec.md)
- [隐私边界](docs/privacy-boundary.md)
- [用户测试脚本](docs/user-test-script.md)
- [合成案例](examples/synthetic-student.md)

## 测试

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

## 许可

本项目代码采用 [MIT License](LICENSE)。仓库内的案例与测试材料均为虚构合成数据。

