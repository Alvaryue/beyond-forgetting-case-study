# 产品规格

## 一句话定义

“遗忘之外”帮助用户把不同时期的个人材料整理成可追溯陈述，发现冲突，并由用户根据证据完成校准。

## 核心实体

### SourceRecord

- `id`
- `source_type`
- `title`
- `captured_at`
- `text_hash`
- `raw_local_path`

### Claim

- `id`
- `source_id`
- `statement`
- `category`: `fact | inference | recommendation`
- `event_time`
- `status`: `pending | confirmed | outdated | uncertain`

### Conflict

- `id`
- `claim_ids`
- `reason`
- `calibration_question`
- `resolution`

### DecisionBrief

- `decision`
- `confirmed_facts`
- `open_questions`
- `outdated_items`
- `next_verification_actions`

## 本地接口

- `POST /api/import`：导入粘贴文本或 Base64 文件。
- `POST /api/demo/load`：载入固定合成案例。
- `GET /api/sources`：列出来源。
- `POST /api/analyze`：生成候选陈述与冲突。
- `GET /api/conflicts`：列出待校准冲突。
- `POST /api/conflicts/{id}/resolve`：保存用户处理结果。
- `GET /api/brief`：生成当前决策档案。
- `DELETE /api/project/default`：删除所有本地数据。

## 完成定义

- 用户能在 90 秒内走完合成案例。
- 系统不自动确认任何个人事实。
- 事实、推断和建议有明显视觉差异。
- 冲突页面始终显示来源与时间。
- 删除后来源、陈述和冲突数量均为 0。

