# faithful-rewrite · 科研写作保真改写 Skill

对 Word 原稿中已编号、黄色高亮的段落做去 AI 味改写，逐段交付可直接替换的文本与保真核对表。

## 加载

把本目录安装到 `/skills/weekly-skill`，入口为 `SKILL.md`（含合法 YAML frontmatter）。
无第三方依赖，Python 3 标准库即可。

## 目录

```
SKILL.md                     入口：用途、触发、流程、调用、输入输出、异常处理
README.md                    本文件
SUBMISSION.md                提交说明（好任务 / 好作品 / 好效果）
GITHUB_URL.txt               公开作品链接
config/rewrite_policy.yaml   编号格式、严格模式、路径与完成标准
config/case_profiles.yaml    公开题面给出的体裁/状态提示
references/01..05            范围、AI 特征、台账、输出契约、语言提示
scripts/docx_read.py         标准库 docx 解析（正文/表格/高亮/批注）
scripts/inspect_inputs.py    发现案例并抽取目标，输出 work/inputs.json
scripts/build_result.py      组装 result.json；--template 生成填写模板
scripts/validate_result.py   确定性校验（编号、字段、数字、引文、锁定文字）
tests/make_fixture.py        合成 docx 自检样例生成器（非比赛材料）
runs/M02_public_case_run.md  实际运行记录与限制
```

## 使用

```bash
python3 /skills/weekly-skill/scripts/inspect_inputs.py --root /app --out /app/work/inputs.json
python3 /skills/weekly-skill/scripts/build_result.py --inputs /app/work/inputs.json \
  --template /app/work/rewrites.json
# 按 SKILL.md 步骤 1-4 填写台账、替换稿、核对表
python3 /skills/weekly-skill/scripts/build_result.py --inputs /app/work/inputs.json \
  --rewrites /app/work/rewrites.json --out /app/output/result.json
python3 /skills/weekly-skill/scripts/validate_result.py --result /app/output/result.json \
  --inputs /app/work/inputs.json
```

## 限制

- 只处理编号段落；未编号段落不改。
- 不补造事实、数据、引文；不改写研究状态与论断力度。
- 校验脚本不判断语义，仅报告可定位事实；语义保真必须由台账与逐项核对完成。
- Word 必须是 `.docx`；旧版 `.doc` 不支持。
- 无网络请求；不需要任何账号或密钥。

## 失败处理

Word 缺失、批注为空、编号不全或材料冲突时，按 `SKILL.md` 第 7 节在 `status` 与
`uncertainties` 中如实记录，不要臆造编辑委托或补齐编号。

## 自检

```bash
python3 tests/make_fixture.py --out /tmp/P00.docx --case-dir /tmp/cases/P00
python3 scripts/inspect_inputs.py --root /tmp --out /tmp/work/inputs.json
python3 scripts/validate_result.py --result /tmp/work/result.json --inputs /tmp/work/inputs.json
```

自检样例是合成材料，不含任何比赛答案。
