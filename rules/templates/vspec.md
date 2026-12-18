# VSPEC（配置流程/驱动流程/比对节点）模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `vspec`（停点 V3：VSPEC：配置流程、比对节点与用例基线）。产物：`vplan_doc/{sys}_vspec.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `vspec` 条目为准；引用闭合判据（CFG→HC、FLOW→CFG/HC、CHECK→VP、case→CHECK）由 `vspec` 闸门 `VS1`/`VS3` 机械核对（方案 §6.3）。

## 2 配置流程

| CFG-ID | 关联 HC-ID | 步骤 | 前置条件 | 等待与超时 | driver/sequence API |
|--------|------------|------|----------|------------|---------------------|
| CFG-<MOD>-001 | HC-<MOD>-001 | 1.开时钟 2.写寄存器… | 复位释放 | status 位轮询，超时 1ms | `cfg_seq` |

写作要点：有序步骤与依赖；寄存器/字段/值或配置参数；合法配置时点；异常分支；每行引用的 HC 必须在 VPLAN 的 HC 清单里（`VS3`）。

## 3 DUT 工作与驱动流程

| FLOW-ID | 状态 | 事件顺序 | 驱动时点 | 采样点 |
|---------|------|----------|----------|--------|
| FLOW-<MOD>-001 | idle→busy→done | 门控→DMA→done | done 后 | mon @done |

写作要点：事件顺序、门控、复位与背压分支；driver 驱动时点与 monitor 采样点；引用的 CFG/HC 必须已登记。

## 4 比对节点

| CHECK-ID | 功能点 | 期望来源 | 采样事件 | 容差 | 配对键 |
|----------|--------|----------|----------|------|--------|
| CHECK-<MOD>-001 | VP-<MOD>-001 | scb:refm.compute() | mon_ap out 事务 | fx tol | txn_id |

写作要点：每个 CHECK 关联功能点（必须在 VPLAN，`VS3`）；期望来源（scb/SVA/golden/C 模型函数）与采样事件、比对窗口、事务配对键、首错格式；允许登记不比对节点及理由。CHECK 的实现落点在 V8（`VG8`）。基础用例目录（`case_catalog_base.yaml`）里的用例引用 CHECK-ID 必须在此登记。
