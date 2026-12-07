# Tennis Highlights｜网球高光剪辑

给 Codex 和 WorkBuddy 使用的网球剪辑 Skill。提供比赛原片和赛果，可导出单打、双打或多盘合辑，保留从发球到死球的完整回合，以及球场原声。

## v1.1.0 更新

- **逐拍落点图**：两队分色，换边后颜色跟着球员。实心点表示确认落点，空心圈表示估算落点。下网球计入拍数，小图显示「下网」。
- **发球均速**：回合开头短暂显示 `≈ … km/h`。按球场平面距离和经过的时间估算，遮挡时可根据前后球路推定落点与时间。完全无法估算时显示横线。
- **原声高光**：支持镜头校正、比分牌、4:3 成片和独立封面。落点和发球均速都可以按需开启。

## 安装和使用

1. 在 [Releases](https://github.com/shikaixuan1994/tennis-highlights/releases/latest) 的 **Assets** 下载 Skill ZIP。
2. **Codex** 解压后，把整个 `tennis-highlights` 文件夹放进用户目录的 `.agents/skills/`，然后用 `$tennis-highlights` 调用。**WorkBuddy** 从「添加技能 → 上传技能」导入本地包。v1.1.0 已在 Codex 的本机环境验证两种导出模式。
3. 提供比赛原片、单打或双打、球员名字和衣服特征、各盘赛果。日期、场地和封面照片按需提供。
4. 可以直接说「按最新版剪这场，保留完整发球到死球，加上逐拍落点和估算发球均速」。

本机渲染需要 Python 3.9 或以上、Pillow 和 FFmpeg。也可使用 `imageio-ffmpeg` 提供 FFmpeg。安装包包含 Skill 和脚本。详细配置见 [本地制作](references/local-production.md) 和 [落点标注与渲染](references/landing-analysis.md)。
