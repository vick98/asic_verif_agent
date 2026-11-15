# handoff/ —— 交付包输出目录

由设计侧导出的**版本化交付包**放在这里（`tools/handoff_export.py --out handoff`
的默认输出位置）。本目录默认为空：交付包由你自己的设计仓库生成。

```bash
# 在设计侧导出（plan/rtl/signoff 三级；--dut 可只抽单个模块）
python3 tools/handoff_export.py --dev-root /path/to/your_design_sys --level plan --out handoff
python3 tools/handoff_check.py handoff/H-*/

# 在验证实例侧导入并校验
python3 script/framework.py package <sys> import --package handoff/H-* --scope module --dut <dut>
python3 script/framework.py package <sys> check
```

包内结构（`MANIFEST.yaml` + `docs/` + `extracts/` + `rtl|netlist/`）与校验口径见
`framework/gates/handoff.py`（HD1–HD7）与 `tools/handoff_check.py`。
导入后整包落在验证实例的 `input/handoff/<pkg-id>/`；换包会触发停点指纹级联。
