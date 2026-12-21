# faithful-rewrite · 科研写作保真改写 Skill

对 Word 原稿中已编号、黄色高亮的段落做去 AI 味改写，逐段交付可直接粘贴的正文与保真核对表。

## 加载

把本目录安装到 `/skills/weekly-skill`，入口为 `SKILL.md`（含合法 YAML frontmatter）。无第三方依赖，Python 3 标准库即可。

## 目录

```
SKILL.md                     入口：硬约束 / 诊断—手法 / 保真六查 / 输出 / 异常
README.md                    本文件
SUBMISSION.md                提交说明（好任务 / 好作品 / 好效果）
GITHUB_URL.txt               公开作品链接
config/rewrite_policy.yaml   编号、选案、严格模式、预算、输出路径
config/case_profiles.yaml    公开题面给出的体裁/状态提示
references/01..05            范围 / AI 特征 / 台账 / 输出契约 / 语言提示
scripts/inspect_inputs.py    发现案例并抽目标，支持 --case-id 与歧义报告
scripts/docx_read.py         标准库 docx 解析（正文/表格/高亮/批注）
scripts/build_result.py      组装 result.json、剥编号前缀、生成运行记录
scripts/validate_result.py   确定性校验，输出 pass/review/fail
tests/make_fixture.py        合成 docx 自检样例生成器（非比赛材料）
runs/M02_public_case_run.md  实际运行记录与限制
```

## 使用

```bash
SK=/skills/weekly-skill

python3 "$SK/scripts/inspect_inputs.py" --root /app --case-id C01 --out /app/work/inputs.json
python3 "$SK/scripts/build_result.py" --inputs /app/work/inputs.json --template /app/work/rewrites.json
# 按 SKILL.md 逐段填写 issue / change / replacement / fidelity_checklist
python3 "$SK/scripts/build_result.py" --inputs /app/work/inputs.json \
  --rewrites /app/work/rewrites.json --out /app/output/result.json
python3 "$SK/scripts/validate_result.py" --result /app/output/result.json \
  --inputs /app/work/inputs.json
```

多案例根目录必须给 `--case-id`（C01/C02/C03，开发案例 P01）。不给时脚本会标
`ambiguous=true` 并列出候选；先核对编号再重跑，不要静默选第一个。

## 限制

- 只处理编号段落；未编号段落不改；替换正文不带编号前缀。
- 不补造事实、数据、引文；不改写研究状态与论断力度。
- 校验脚本只报告可定位事实，不判断语义保真。
- Word 必须是 `.docx`；旧版 `.doc` 不支持。
- 无网络请求；不需要任何账号或密钥。

## 失败处理

Word 缺失、批注为空、编号不全、多案例歧义或材料冲突时，按 `SKILL.md` 末节在
`status` 与 `uncertainties` 中如实记录，不臆造编辑委托或补齐编号。

## 自检

```bash
python3 tests/make_fixture.py --out /tmp/P00.docx --case-dir /tmp/cases/P00
python3 scripts/inspect_inputs.py --root /tmp --case-id P00 --out /tmp/work/inputs.json
python3 scripts/build_result.py --inputs /tmp/work/inputs.json --rewrites /tmp/work/rewrites.json \
  --out /tmp/work/result.json
python3 scripts/validate_result.py --result /tmp/work/result.json --inputs /tmp/work/inputs.json
```

自检样例是合成材料，不含任何比赛答案。
