# 命名规则（naming）

## 主模板

```
{year}_{author}_{slug}.{ext}
```

| 段 | 取值 | 降级 |
|---|---|---|
| `year` | 内容元数据中的四位年份 | 文件名中的年份（置信度标 low）→ `0000` |
| `author` | 第一作者姓氏，ASCII 折叠后小写（如 `zhang`、`smith`） | 无作者信息 → `noauthor` |
| `slug` | 标题归一后取词，小写、连字符连接，最长 48 字符，截断在词边界 | 见下 |
| `ext` | 保持原扩展名，小写 | 无扩展名 → 按魔数判定补上；仍不明 → `.bin` |

## slug 生成

1. 标题做 NFKC 归一，去 LaTeX 命令与花括号，去标点，空白折叠为单空格。
2. ASCII 折叠（`café` → `cafe`）；丢弃非 ASCII 残段后的词序列小写并以 `-` 连接。
3. 长度上限 48 字符，在词边界截断，尾部不留 `-`。
4. **CJK 等折叠后为空或少于 3 字符时**：改用 `t` + 归一标题 MD5 前 8 位（如 `t3f2a1b9`）。完整标题保留在清单的 `metadata.title`，不依赖文件名传达信息。

## 示例（示意，非正式案例结果）

| 元数据 | 文件名 |
|---|---|
| 年 2023，作者 Smith，标题 Attention Is All You Need | `2023_smith_attention-is-all-you-need.pdf` |
| 年 2020，作者 Zhang，标题「二维材料界面研究」（CJK） | `2020_zhang_t3f2a1b9.pdf` |
| 缺年缺作者，标题 Self-Supervised Learning | `0000_noauthor_self-supervised-learning.pdf` |

## 冲突与非法字符

- 文件系统非法字符（`/ \ : * ? " < > |` 与控制字符）替换为 `-`。
- 生成名已存在：先比哈希，相同 → 视为已整理（不重复落盘）；不同 → 在扩展名前加 `__2`、`__3`… 递增，两者都保留，后到者在清单里记 `naming_collision` 并挂 `_review/conflicts/`。
- 原文件名永远记入清单 `original_name`，不做不可追溯的改名。

## 幂等

同一输入重复运行时，`organize.py` 对照 `(src_sha256, dst)` 记录跳过，不产生 `__2` 后缀膨胀。
