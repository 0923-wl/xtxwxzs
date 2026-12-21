# 标签规则（tags）

## 来源与粒度

标签只从以下内容抽取，不做内容外推：

- 标题全文
- 摘要（Abstract 段，截取前 1200 字符）
- 关键词行（Keywords / Key words / 关键词）
- 一级/二级章节标题

每文件标签上限 8 个，超出时按来源优先级（关键词 > 标题 > 摘要 > 章节）保留。

## 标签结构

标签分四类前缀：

| 前缀 | 含义 | 示例 |
|---|---|---|
| `obj:` | 研究对象/体系 | `obj:graphene`、`obj:perovskite` |
| `method:` | 方法/手段 | `method:dft`、`method:molecular-dynamics` |
| `material:` | 材料/试剂/样本 | `material:moS2`、`material:silicon-wafer` |
| `domain:` | 学科领域 | `domain:catalysis`、 `domain:optics` |

受控词表见 `vocabulary.txt`（每行 `规范形<TAB>同义形1|同义形2|…`）。命中词表的用规范形；未命中但确为实体词的，记 `kw:<词>`（不受控关键词），每文件最多 3 个 `kw:` 标签。

## 同义合并与上下位

- 同义合并走词表：`density functional theory`、`DFT`、`密度泛函` 合并为 `method:dft`。
- 上下位不合并、不双向展开：父类词出现就标父类，不自动补子类；子类词出现只标子类，防止标签爆炸。
- 不造同义：两个词只是拼写相近而非同义时，分别保留。

## 每个标签的证据

清单中标签以对象形式记录：

```json
{"tag": "method:dft", "source_field": "keywords", "evidence": "Keywords: DFT, surface energy"}
```

证据摘录 ≤120 字符。没有证据摘录的标签不许写入清单。

## 防爆炸检查

`build_manifest.py` 统计标签基数（去重后总数 / 文件数）。人均标签数 >8 或总基数 / 文件数 >2 时在 `verification_report` 中报警，并自动砍掉出现频次低于 2 的 `kw:` 标签。
