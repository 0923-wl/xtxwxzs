# 版本关系与去重（versions）

原则：**版本全保留，重复不进正册，决策带证据。**

## 族聚类（谁和谁是同一工作）

按强度依次聚类，命中即停：

1. **DOI 相同**（归一后：小写、去 `https://doi.org/` 前缀、去尾部空白）→ 同族。
2. **arXiv ID 相同**（去版本号 `v1/v2`）→ 同族。
3. **归一标题相同 且 第一作者相同 且 年份相差 ≤1** → 同族。
4. **归一标题相似度 ≥0.92（difflib）且 第一作者相同** → 同族，但置信度标 medium，族节点记 `fuzzy_cluster`。

跨族不合并；两族都保留，宁可分错族也不并错族。

## 角色判定

按内容证据与目录说明判定节点角色，证据记入节点 `role_evidence`：

| 角色 | 证据 |
|---|---|
| `preprint` | `arXiv:`、`Preprint`、`under review`、biorxiv/medrxiv/ssrn/chemrxiv 标识 |
| `published` | 期刊名 + 卷期页，或出版商版权行（© + IEEE/Elsevier/Springer/Wiley/ACS/RSC…） |
| `accepted_manuscript` | `Accepted manuscript`、`Author's copy`、`postprint` |
| `supplementary` | `Supplementary`、`Supporting Information`、文件名含 SI |
| `revision` | `Revised version`、`v2/v3` 且带同场所标识、`修订` |
| `erratum` | `Erratum`、`Corrigendum`、`更正`、`勘误` |
| `unknown` | 证据不足时如实标注，不猜 |

case 提供的管理性版本说明（目录/索引/README 中的“已被 X 取代”“supersedes”“修订自 Y”等）是**一等证据**：记入边 `supersedes_note` / `superseded_by_note`，并注明来源文件与原句。管理说明与内容证据冲突时，两者都保留，写入族的 `conflicts`，canonical 决策标注“待人工裁决”。

## canonical 决策（哪份进正册）

`published` > `accepted_manuscript` > `revision`（若是对正式版的修订）> `preprint` > `unknown`。

- canonical 文件按 taxonomy 入 `literature/<type>/<year>/`。
- 同族其余角色各保留一份：`preprint`/`accepted_manuscript` 等按其自身类型目录入库，并在清单标注 `role` 与 `family_id`；被取代的入 `_archive/superseded/`，仍算“保留”。
- 族内角色相同、内容不同的多个文件（如两个不同修订版）都保留，旧的进 `_archive/superseded/`。

## 重复下载（同内容多副本）

- sha256 相同 → 只让 canonical（先入库/路径较短者）进正册，其余副本留档 `_archive/duplicates/`，清单记 `duplicate_of`。
- sha256 不同但提取文本指纹相同（PDF 装饰差异）→ `near_duplicate`，canonical 进正册，另一份进 `_archive/duplicates/` 并记 `near_duplicate_of` 与文本指纹。
- **绝不删除任何文件。** `_archive/` 下的都在清单里有条目。

## 版本差异的交代

`final_manifest.json` 的 `coverage.version_differences` 逐族列出：family_id、成员、角色、哈希、canonical、决策依据、关联边。空集也要显式写 `"version_differences": []` 与 `note: "本批次未发现版本差异"`。
