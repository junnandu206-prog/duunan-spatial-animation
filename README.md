# Duunan 空间叙事动画

一个把故事口播做成可逐帧检查的代码动画的 Codex Skill：**二维描边角色 + 有透视的三维布景 + 对到原声的真实动作**。适合「假如」故事、悬疑、情景演绎和有物件交互的机制解释。它负责指导制作，不是输入文字后自动生成完整视频的软件。

![示例：按下开关，门缝亮了](docs/demo.gif)

[下载带声音的 MP4](https://raw.githubusercontent.com/junnandu206-prog/duunan-spatial-animation/main/docs/demo.mp4)

## 在现有项目里用

1. 下载或克隆本仓库，把里面的 `.agents/skills/duunan-spatial-animation` 整个文件夹复制到你的项目根目录下的 `.agents/skills/`。不要只复制 `SKILL.md`，也要保留旁边的模板和脚本。
2. 用 Codex 打开那个项目，输入 `$duunan-spatial-animation`；也可以在本仓库根目录直接打开 Codex 试用。找不到技能时确认打开了正确的项目目录，然后重启 Codex。目录规则见 [Codex 官方文档](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)。
3. 把自己的故事、可用人物和音频提供给它。没有参考片也能用；没有锁定音频，先出草稿或动分镜。

第一次可以这样问：

> 用 $duunan-spatial-animation 做一个 30 秒竖屏故事：一个人按下开关，灯没亮，门后却亮了。先给我口播稿和镜头动作表，等我审稿；人物用简笔原创角色，不调外部音频服务。

已有项目可以这样问：

> 用 $duunan-spatial-animation 检查 15–24 秒角色按按钮的镜头。保留旁白、机位和场景，先定位手和按钮的接触偏差，再试渲修复片段。

## 先看一个能跑的例子

示例是 **9 秒、24 fps、9:16 的悬疑片段**：巡夜员走进走廊、按下开关，顶灯没亮，门缝却透出一道暖光。四个机位分别交代空间、手与按键的接触、等待反馈、结果；脚步、按键和门后的轻鸣都由代码生成，不使用外部录音。只需 Python 3.10+ 和 PATH 上的 FFmpeg（libx264、AAC），不需要 API 密钥、npm 或浏览器。Windows 可用 `py -3`，macOS/Linux 可用 `python3`。

从仓库根目录运行：

```bash
python .agents/skills/duunan-spatial-animation/scripts/check_plan.py examples/door-switch/plan.json
python examples/door-switch/render.py --output out/door-switch.mp4
```

只试渲伸手、接触、按下、松开的关键区间（第 60 帧起，第 102 帧不含）：

```bash
python examples/door-switch/render.py --range 60 102 --output out/contact.mp4
```

复查 [镜头计划](examples/door-switch/plan.json)：第 **78** 帧手到按键，第 **82** 帧键帽下沉并发声，第 **141** 帧开始出现门缝光。按键和手在接触时使用同一世界坐标；颜色和亮度由当前帧求值，回跳不会改变结果。用 `--mute` 可以验证画面单独能否讲清故事。这个示例没有旁白，不演示语音识别或字幕对齐。

运行 `python -m unittest discover -s tests` 可以检查时间轴拒绝非法区间、锁定旁白要求真实时点，以及随机跳帧不会改变画面。

## 制作流程

**审稿 → 锁音频 → 镜头表 → 低清全片 → 接触与揭晓短样 → 全片制作 → 逐镜验收 → 导出**

- [SKILL.md](.agents/skills/duunan-spatial-animation/SKILL.md)：给 Codex 的核心步骤和停止条件。
- [制作手册](.agents/skills/duunan-spatial-animation/references/production.md)：镜头怎么拆、手怎么对物件、改稿后怎么重对时间、成片怎么查。
- [镜头表模板](.agents/skills/duunan-spatial-animation/assets/shot-plan.template.json)：可复制进项目，时轴结构可以用脚本检查。

正式片建议交最终 MP4，另存镜头表、无字幕母版、字幕文件和质检记录。发布操作不由本 Skill 自动执行。封面和平台文案按项目要求另做，不强制复用某个账号的比例或风格。

## 关于此公开版

源文件不含内部工程、私人角色资产、音色、外部影视素材或凭据。示例的画面与声音由随仓库的原创程序生成。
