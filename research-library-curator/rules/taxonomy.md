# 目录分类规则（taxonomy）

组织后的资料库根目录为 `/app/output/library/`。所有路径片段只用 ASCII 字母、数字、`-`、`_`。

## 目标结构

```
library/
  00_catalog/          # 清单、日志、索引、问答、自查报告（机器可读）
  reference/           # 目录、索引、别名说明等管理性文件（不按文献元数据挖掘）
  literature/
    journal/<year>/
    preprint/<year>/
    conference/<year>/
    thesis/<year>/
    report/<year>/
    book/<year>/
    other/<year>/
  supplements/<family_id>/      # 某篇文献的补充材料
  datasets/<slug>/               # 数据集本体
  scans/<year>/                  # 图像型扫描件
  _archive/
    duplicates/                  # 同哈希副本（各留一份指针记录）
    superseded/                  # 被取代版本（仍保留）
  _review/
    conflicts/                   # 同名不同内容、证据冲突
    unclassified/                # 类型判不出或文件损坏不可解析
    no_text_layer/               # 需 OCR 而无 OCR 工具
```

`<year>` 为四位年份；内容与文件名都取不到时用 `0000`。`<family_id>` 为版本族 ID（见 versions.md，取族内 canonical 文件的短哈希前 8 位）。`<slug>` 见 naming.md。

## 判定顺序（先命中先生效）

0. **管理性文件**：文件名含 catalog/index/inventory/清单/别名/README/alias/note，或是 CSV/XLSX 目录表 → `reference/`。这些文件是整理的输入证据，不参与文献元数据挖掘。
0.1 **不可解析**：PDF 结构损坏、无法读出任何页面 → `_review/unclassified/`，记 `unparseable`。
1. **补充材料**：文件名或首页含 `supplementary` / `supporting information` / `suppl` / `SI_` / `-SI.` / `附录材料` / `补充材料` → `supplements/<family_id>/`。先按 versions.md 找到其主文献；找不到主文献的补充材料归 `supplements/orphan/`。
2. **数据集**：扩展名属于 `csv tsv xls xlsx h5 hdf5 npy npz mat zip tar gz 7z` 且内容非文献正文，或首页含 `dataset` / `数据集` 且主要为数据说明 → `datasets/<slug>/`。纯数据说明文档仍按文献类型走。
3. **扫描件**：PDF 无文本层且每页以图像为主，或为图片格式（png jpg tiff）→ `scans/<year>/`。
4. **预印本**：含 `arXiv:`、`preprint`、`under review`、`biorxiv`、`medrxiv`、`ssrn`、`chemrxiv`，或 DOI 前缀属预印本平台 → `literature/preprint/<year>/`。
5. **学位论文**：含 `thesis` / `dissertation` / `学位论文` / `硕士` / `博士` / `PhD` / `Master` → `literature/thesis/<year>/`。
6. **会议论文**：含 `Proceedings of` / `Conference` / `会议` / `Symposium` / `Workshop`，或版式为 IEEE/ACM/AAAS 会议录 → `literature/conference/<year>/`。
7. **图书**：含 `Publisher` 书系特征（ISBN、`Springer`/`Elsevier`/`Wiley` 专著版式、`第 X 版`）且无期刊卷期 → `literature/book/<year>/`。
8. **报告**：含 `report` / `technical report` / `技术报告` / `白皮书` / `white paper` → `literature/report/<year>/`。
9. **期刊论文**：有期刊名 + 卷/期/页 或期刊类 DOI → `literature/journal/<year>/`。
10. 其余 → `literature/other/<year>/`，并在清单 `notes` 中写明判不出哪一项。

## 跨主题多标签

目录只放单一主类型（稳定可预期）；跨主题信息用标签表达（tags.md）。一篇文件属于多个类型时按上述顺序取最先命中者，其余类型记入清单的 `secondary_types` 字段。

## 目录层级交代

`final_manifest.json` 的 `coverage.directory_levels` 必须逐级列出实际生成的目录树（相对 `library/`），并注明每级的归属规则编号（上表序号）。
