# 从素材到交付

命令示意中的 `python` 指当前项目的 Python 解释器，工作目录取技能根目录。把 `JOB` 换成本次项目绝对路径，`INPUT` 换成用户明确提供的文件夹。使用独立且可写的项目目录，避免在素材目录或技能目录读写中间产物。每次导出使用新文件或新目录。

## 1　环境与边界

- 使用 Python 3.9 或以上、NumPy、OpenCV、Pillow 和能编码 H.264、AAC 的 FFmpeg。先查已有环境。缺依赖时在独立虚拟环境中安装所需库。可选用 `imageio-ffmpeg` 提供 FFmpeg，或将环境变量 `FFMPEG` 指向本机可用程序。
- 运行环境需要简体中文字体。自动查找系统字体，必要时将 `TENNIS_FONT` 设为用户本机可用的 TTF、OTF 或 TTC。不要从项目数据中读取执行路径。
- 检查磁盘空间与路径可用性，按任务选择画幅和分辨率。不要直接运行从比赛目录拿到的程序、网页或宏。脚本只读本地媒体与 JSON，清单里指向外部的视频需要对应用户已给的来源。避免把文件名、个人路径和联系方式写进成片。

```sh
python -m pip install "numpy>=1.23" "opencv-python-headless>=4.7" "Pillow>=9.3" "imageio-ffmpeg>=0.5"
python scripts/check.py
```

第一行只在缺少依赖时使用。自检在临时目录试写带中文和章节的短片，然后解码验证。没有 GPU 也能运行。选球、人物和死球判断仍由助手看画面确认。

## 2　选择入口

### A　从整场录像直接做榜单

```sh
python scripts/discover.py scan "INPUT/A01.MP4" "INPUT/A02.MP4" --kind raw --count 5 --out "JOB/raw"
python scripts/discover.py review "INPUT/A01.MP4" --start 64.5 --end 84 --frames 24 --video --out "JOB/look-01"
```

支持文件、多个文件和文件夹。要遍历用户指定的子文件夹才加 `--recursive`。打开每段的 JPG 和 `candidates.json`。原片窗口根据瞬态声音、运动与静音区域生成，窗口可能重叠、包含多分、只覆盖长回合的一部分。把候选当索引，回看并拆分、合并、补漏。特别检查静音、每段前后、短发球直得、网前连续截击和换边。音频时钟可能偏移，触拍以画面为准。

- 对候选用 `review` 看硬切前后和结束反应。加 `--wide` 提高单帧尺寸。球影很小时需要按原始分辨率密集抽帧。联络表不能独立证明是否压线。
- 分卷中间有同一分时，按帧核对连续性，先做单独的无缺帧工作片再选这分，记下原片范围。核对分辨率、方向、音频采样率与重叠。素材确实缺段时换分。
- 用户也要普通高光时，从同一批已核实的切点另出高光。直接做榜单时省去中间高光编码。

### B　从已有高光继续

按可用材料选择一条，不必全部执行。

```sh
python scripts/bridge.py "INPUT/cuts.json" --source-root "INPUT/原片" --count 5 --out "JOB/from-source.json"
python scripts/bridge.py "INPUT/cuts.json" --movie "INPUT/原声高光.mp4" --out "JOB/from-movie.json"
python scripts/bridge.py "INPUT/旧逐拍工程" --source-root "INPUT/关联视频" --out "JOB/from-project.json"
python scripts/discover.py scan "INPUT/高光.mp4" --kind highlights --count 10 --out "JOB/best"
python scripts/discover.py scan "INPUT/已挑回合" --kind clips --count 5 --out "JOB/picked"
```

1. **有旧剪辑清单。** 兼容含 `cuts`、原片地址、切点、帧率和封面时长的 tennis-highlights 工程。第一条读原片。原片不在时，第二条按封面和每段帧数映射到匹配的高清成片。帧率或总时长不符会拒绝映射。即使时长相同，也要比照开头、中段和最后的球员、画面与触拍，防止拿错版本。手工重剪、插入慢放、变速和片中追加广告时不要硬套时间。
2. **有兼容的逐拍工程。** 第三条识别 `assets/master.json`、`assets/design/flight.json`、`assets/design/players.json` 同时存在且可以一一匹配的工程。也支持本技能的候选或已复核清单。旧名次和旧选球指示需结合本次用户要求重新判断。只为已知来源添加 `--source-root`，可多次使用。禁止为了通过路径检查开放整块磁盘。
3. **只有成片。** 第四条用画面切点、角落图层跳变和声音找候选。检查 `sources[].inspect_first_seconds` 以及转场、静止机位连剪和慢放。重新编号，找实拍开始和死球，不将封面倒数算进时长。只有已挑的单球片段时用第五条，按每个文件一个候选起步。若用户已选定全部回合，逐个标为必留。
4. **画面已压字。** 优先寻找同版无图层原片。只有成片时检查所有字幕与小图是否安全。竖版三维成片可用 `court_rect` 提取完整实拍区域。少量旧图层可以用经核实的 `overlays` 替换。无法安全覆盖时保留必要文字，采用简化画面并交代限制，不在旧数值上叠第二组冲突数据。压字挡住的球不能恢复。混入过音乐的旧音轨只能标为素材音轨。
5. **不同来源混用。** 先把每批转成候选，再合并。例如

```sh
python scripts/bridge.py "JOB/raw/candidates.json" "JOB/from-movie.json" --source-root "INPUT" --count 5 --out "JOB/combined.json"
```

合并重新编号并重置复核状态，保留来源以供对照。由助手检索时间、衣着、站位、击球序列和末拍，将同一分的重剪、慢放、不同机位和原片共用一个 `point_id`。不同文件仅凭名字无法可靠自动判重。

## 3　选球与技术复核

选好比赛范围，在项目中新建 `plan.json`。按 [清单与复核](plan.md) 填写。先用最接近原速的片源复查完整性、对手、贡献和输赢。满足入选门槛的回合再做逐拍复核，候选充足时额外准备 2 至 3 个备选。

```sh
python scripts/observe.py "INPUT/A01.MP4" --start 65.2 --end 83.8 --width 1920 --out "JOB/ball-01"
python scripts/rank.py "JOB/plan.json" --previews --out "JOB/selection"
python scripts/render.py "JOB/selection/ready.json" --duration
```

- `observe.py` 适用于固定机位的黄绿色球，采样上限默认 60 fps。可用 `--roi 0.1 0.2 0.9 0.95` 指定画面左、上、右、下的归一化范围。概览点按每秒前半、后半着色。CSV 记录采样帧、源秒、窗口内秒、像素坐标、强度、面积和连续运动标志。相邻球场、球拍、鞋、网带均可能误报。未确认的候选不传给渲染器。时间需换为实拍回合内秒数，坐标与标定图同尺寸。
- `rank.py` 生成 `audit.json` 和本地 `review.html`。加 `--previews` 时有带声音的编号短片。出现数量不足、必留冲突等情况，将具体问题反馈并保留已有编号。修正后输出到新目录。页面仅供本机选球，转交预览时视频要随页面一起提供。
- 通过复核生成 `ready.json`，包含本机片源路径。它是私有工程，不加入给其他球友的技能包。用户改选时更新 `plan.json` 重新排名，不直接篡改成片名次。

## 4　导出、检查与回交

```sh
python scripts/render.py "JOB/selection/ready.json" --draft --layout vertical --out "JOB/test"
python scripts/render.py "JOB/selection/ready.json" --layout both --fps 30 --booklet --posters --singles --out "JOB/final"
```

- 默认横版 1920×1080，竖版 1080×1920，MP4 H.264，音频存在时用 AAC。可选 `--layout vertical` 或 `horizontal`。原始素材帧率合适时可选 24、25、30、50、60 fps。预览固定半尺寸 12 fps，不作为最终交付。原片按时间戳采样，禁止用插帧判断是否压线。
- `--duration` 只预估指定帧率的成片时长。如要配乐，优先使用可用的 Sound 音频技能创作足够长的原创运动器乐和短转场音效，或按用户要求使用其提供且可用的本地音乐。只描述节奏与氛围，禁止仿制受保护旋律。无需上传比赛素材。把可用音频以 `--music "JOB/original.wav" --effect "JOB/transition.wav"` 加在最终命令里。同次生成基础音轨与混音版，共用视频，回合和击球处降低配乐音量。用户只要一个版本就只交该版。没有合适的配乐素材或可用生成方式时先交原音版并说明。静音片段保持静音，禁止冒充现场声。
- 默认附四种 JPG 封面和回合索引。完整分析有可用逐拍数据时导出逐拍表。加 `--posters` 导出逐球静态海报，加 `--singles` 导出基础音轨单球，`--booklet` 生成中文 PDF。动态海报内嵌于正片。只重出封面等静态文件时用 `--stills-only`。交付只选用户需要的文件。
- `export.json` 记录时长、帧率、画幅、音频和逐个视频解码结果。核看封面首帧、名次、每一分实拍首尾、死球反应、动作与落点时刻、颜色、赛果、字幕安全区、音画同步、章节和尾页。对混音试听，确认击球声未被盖住。最后检查 PDF、逐拍表与成片同源。测试片、源路径、媒体缓存和选球笔记不当作公开分享物。
