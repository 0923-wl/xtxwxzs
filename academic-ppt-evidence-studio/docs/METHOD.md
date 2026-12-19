# 方法与文件说明

## 目录

```text
submission/
├── SKILL.md                    # Agent 加载入口
├── SUBMISSION.md               # 参赛说明（好任务/好作品/好效果）
├── GITHUB_URL.txt              # 公开仓库链接（第一行）与作品相对路径（第二行）
├── requirements.txt            # 可选依赖
├── scripts/
│   ├── run_skill.py            # 一键编排
│   ├── parse_inputs.py         # 解析 case/task/材料
│   ├── slide_planner.py        # 证据优先页序规划
│   ├── build_deck.py           # 模板/编辑/新建 PPTX
│   ├── render_preview.py       # PDF/PNG 预览
│   ├── validate_outputs.py     # 校验与 evidence_map
│   ├── rollback.py             # 版本回退
│   └── common.py               # 解析与核对工具
└── examples/                   # 最小调用示例（示意，不是正式案例）
```

## 页级证据映射格式

`evidence_map.json` 是数组，每项对应一页：

```json
{
  "page": 1,
  "role": "result",
  "title": "校正方法将识别准确率提升至 94.7%",
  "claims": [{"text": "...", "verbatim_numeric": true}],
  "evidence": [{
    "type": "text",
    "source": "paper.pdf#p3",
    "page": 3,
    "locator": "p3",
    "excerpt": "准确率从 82.4% 提升到 94.7%",
    "verbatim": true
  }],
  "notes": "讲解顺序：...",
  "figure": null,
  "checks": {"numeric_ok": true, "estimated_lines": 5}
}
```

## 异常处理矩阵

| 情况 | 处理 |
|---|---|
| 扫描 PDF 无文本 | 标记 `possible_scanned_pdf`；有 OCR 则调用，无则只保留图片与页码 |
| 位图无法取数 | 只引用原图，不重绘曲线 |
| 模板槽位不足 | 新增文本框，沿用模板字体层级/配色，记录到 `changes` |
| 字体缺失 | 预览器回退到系统 CJK 字体或 Helvetica，并写入 `uncertainties` |
| 页数超限 | 以任务要求为准，最多 20 页；超出部分合并或写入不确定性 |
| 导出失败 | 自绘 PDF/PNG 作为检查预览；`status` 降级为 `partial` |
| 数字无法溯源 | 替换为 `[数值待核对]` 并写入 `uncertainties` |
| 管道异常 | 仍写 `result.json`，`status=failed`，附带错误与 traceback 摘要 |

## 设计取舍

- 不把示例当正式答案：示例文件均标注为示意。
- 不生成假基准分数：评分由平台对照产生，本作品只提供可复跑证据。
- 不覆盖模板：有模板时优先基于原 deck 添加/编辑页，保留母版与主题。
- 不堆砌文字：每页一主张，正文最多 4 条要点，超出记为溢出风险。
