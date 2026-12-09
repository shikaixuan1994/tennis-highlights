# Tennis Highlights｜网球高光剪辑

给 Codex 和 WorkBuddy 使用的网球剪辑 Skill。提供比赛原片和赛果，可导出单打、双打或多盘合辑，保留从发球到死球的完整回合，以及球场原声。

## v1.3.0 更新

直接调用 Skill 剪比赛或高光时，默认保留球场原声，在同一条成片中叠加逐拍落点、技术动作和估算球速，发球也标估算均速。明确说「不要分析」或「只剪高光」时，交付纯剪辑版本。

## v1.2.0 更新

- **原声横屏成片**：比赛使用 16:9 原速画面。保留完整发球和死球，比分直接叠在画面角落。独立封面为 4:3，片头在横屏中居中展示完整封面。
- **逐拍动作和估算球速**：按原片触球帧更新。动作和速度分两行显示，速度统一用 `≈ km/h`。确认不了动作或测速锚点时显示相应缺项。
- **逐拍落点复核**：实心点表示确认，空心圈表示估算。未定位、未触地和下网分别显示。小图分别计拍数和已标点数。
- **时间和球路复查**：提供触球对齐、首次触地、遮挡估算及异常测速读数的复核方法。

## 安装和使用

1. 在 [Releases](https://github.com/shikaixuan1994/tennis-highlights/releases/latest) 的 **Assets** 下载 Skill ZIP。
2. **Codex** 解压后，把整个 `tennis-highlights` 文件夹放进用户目录的 `.agents/skills/`，然后用 `$tennis-highlights` 调用。**WorkBuddy** 从「添加技能 → 上传技能」导入本地包。已在本机用解压后的 ZIP 验证渲染。
3. 提供比赛原片、单打或双打、球员名字和衣服特征、各盘赛果。日期、场地和封面照片按需提供。
4. 可以直接说「用 `$tennis-highlights` 剪这场比赛」。

本机渲染需要 Python 3.9 或以上、Pillow 和 FFmpeg。也可使用 `imageio-ffmpeg` 提供 FFmpeg。安装包包含 Skill 和脚本。详细配置见 [本地制作](references/local-production.md) 和 [落点标注与渲染](references/landing-analysis.md)。 逐拍动作和速度清单见 [逐拍动作和球速](references/shot-analysis.md)。
