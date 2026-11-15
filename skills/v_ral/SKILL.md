---
name: "v_ral"
description: "从寄存器表生成 RAL 并嵌入平台，连接 adapter/predictor。"
---

# 寄存器模型

> 作者：vick · 邮箱：ykun@yk9811.com

输入：env_doc/{sys}_env_arch.md、input/handoff/extracts/registers.json

输出：env_doc/{sys}_ral_spec.md、regmodel/

必读：`rules/roles/v_ral.md`、`rules/ral.md`、`rules/templates/ral_spec.md`、`rules/decision.md`

禁止：不手改生成物、不跳过未映射地址检查、不改被测 RTL

返回格式：返回小结，列出寄存器数、生成物路径、adapter/predictor 连接与缺口。

规则正文只读 `rules/roles/v_ral.md`。
