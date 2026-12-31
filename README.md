# 神人讯音

**VOICE STUPID** — 按住语音键就能用的 Windows 音效板 + 语音转盘 + 虚拟麦克风混音工具。

![platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D4)
![python](https://img.shields.io/badge/python-3.13-3776AB)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![release](https://img.shields.io/github/v/release/NONG23333/shenren-xunyin)](https://github.com/NONG23333/shenren-xunyin/releases)

![神人讯音主界面](docs/screenshots/main-window-live.png)

## 这是什么

神人讯音是一个本机运行的语音包播放器和语音转盘：

- 把常用的搞笑语音、台词、音效做成一张张卡片，点一下就播放；
- 按住语音键（比如鼠标侧键或 K）弹出转盘，移动鼠标选语音，松手即播、松手即停；
- 可以把音效送到虚拟声卡，让游戏 / 语音软件里的队友听到；
- 也可以把物理麦克风 + 音效混成一个虚拟麦克风，不用再额外开一个混音软件。

全部在本机运行，**不联网、不登录、没有遥测**。界面是中文的，只有 Windows 版。

> 需要自备语音素材。仓库和发行包里都不包含任何音频文件；请只导入你有权使用的声音内容。

## 功能

### 语音包库存

- 导入 mp3 / wav / flac / ogg 等音频；m4a、aac、wma、opus 需要系统里装有 ffmpeg；
- 点卡片播放，右上角铅笔可改名字、快捷键、单条音量、试听、裁剪音频；
- 「语音包快捷键」总开关：主要用转盘时可以关掉，避免误触；
- 「停止键」是全局可重绑定的停止热键。
- 窗口 / 全屏自适应：语音包卡片自动排成 3–6 列，转盘预览随可用空间放大；列表和外观栏可用滚轮、拖动滑块或箭头滚动。
- 播放进度：主界面底部播放栏显示当前时间 / 总时长，进度条可点击或拖动跳转；剪辑窗口的试听也有随动小进度条，拖动即可从该位置继续试听。
- 连续剪辑：保存为新语音包后剪辑窗口保持打开，原音频和选区不动，可继续裁剪下一个片段。
- 剪辑窗口加大并可自由调整大小；波形拖动只更新选区，不再整幅重绘；点击起点/终点手柄后可用滚轮微调（0.02 秒/格，Shift 为 0.1 秒/格）。
- 卡片快捷操作：双击卡片直接改名，右上角垃圾桶直接删除（会先确认）；底部播放栏左侧有独立的停止键，不用再移到上方工具栏。
- 库存搜索：支持按名称、备注、快捷键或文件名搜索，多个词用空格分隔；可按「全部 / 收藏 / 最近」筛选，卡片右上角星标可收藏。
- 排序与多选：搜索栏可切换排序（默认顺序 / 名称 A→Z / 名称 Z→A / 最近播放 / 最近添加）；「多选」模式下点卡片勾选，支持全选当前、清空选择和批量删除，删除只移除列表项、音频文件仍保留在 语音包/ 文件夹。
- 导入去重：添加音频 / 导入文件夹时按文件内容（大小 + SHA-1）比对，库存中已有的或同一批里重复的音频会自动跳过，并在状态栏提示跳过数量。
- 整理名称：搜索栏「整理」会自动识别多首语音包共享的重复前缀（例如「…P1 / …P2」）和完全同名的条目；可一键去除前缀、替换前缀、批量删除，或同名条目只保留第一个。名称上限为 80 字；如果旧版本的名称被截断（例如只剩 `P5`），「恢复截断名称」会从音频文件名补全完整歌曲名。检测在纯函数 `name_cleanup.py` 中完成。
- 只保留曲名/作者：整理窗口的「只保留曲名/作者」会去掉开头的 `P25` / `28.` 等编号、`【4K】` 等画质标签、末尾的 `MV` 和文件编号，例如 `P28 28. 本兮 -《无限速》MV` → `本兮 - 《无限速》`；普通名称不受影响。
- 列表滚动：窗口缩放 / 最大化改变卡片列数时，滚动区域会随内容重新收紧；滚到底部后再放大不会停在空白区域。大库存滚动时只更新视口内卡片的发光动画，滚动期间短暂暂停发光，减少卡顿和残影。
- 界面背景：左侧边栏是实时示波器——直接读取当前播放语音最近约 45ms 的真实左右声道采样并画出波形，随声音即时变化（静音时回到基线）；停止播放后显示柔和的待机波形。颜色沿主题色循环，底图只在窗口尺寸/主题变化时重建并缓存，开销很低。顶部标题区的声波框、柱状图和线已移除。
- 入盘高亮：语音包卡片边缘加发光环，只有纳入转盘（手动排布的格位，或自动跟随库存）的卡片才发光，颜色跟随该转盘的「高亮色」并沿边框循环流动；未纳入转盘的不发光。转盘编辑页左侧语音包库使用同样的规则。Tk 控件无法逐像素透明，因此玻璃质感是轻量视觉模拟，不是系统级透明窗口。

### 语音转盘

- 多套转盘预设，可新建 / 复制 / 重命名 / 删除；
- 转盘导出 / 导入：把一套转盘连同它用到的音频打包为 `.sxwheel` 分享给别人；对方导入后会新增为独立转盘和语音包，不覆盖已有内容。软件不附带音频素材，请只分享你有权使用的内容。
- 双键保险：可把「轮盘键」设为独立按键（如 Mouse5），轮盘键只负责选择，语音键只负责触发已预选语音；选盘方式支持悬停计时、松开选择、键盘数字键（不移动鼠标，适合全屏游戏避免带动视角）。
- 4–9 个扇区；**环切**：每个扇区最多切 2 次（3 个同心层），整盘最多 27 个音频；
- 扇区支持拖放、交换、备注、环切；备注优先显示在转盘上；
- 文字、扇区、注释全部由 Pillow 超采样抗锯齿渲染；
- 大小滑块全局同步所有转盘；拖动时屏幕会出现**真实尺寸预览**；
- 颜色、透明度按每套转盘独立保存。
- 宽屏时转盘编辑页左侧的「转盘列表」和「语音包库」并排两列，语音包库独占一列；窄屏时自动恢复上下堆叠。
- 转盘列表高度会随预设数量增长（最多约 6 行），预设较少时每张卡片都完整显示，不会在上沿/下沿露出半张卡片的边框；滚动步进按整行。
- 选中转盘格子后可点右侧「试听此格」本地试听（用试听音量，不发送给队友）；再次点击或按停止键停止。
- 语音包库卡片发光：已放入当前转盘的卡片边缘有与转盘高亮色一致的流动发光环，未入盘的不发光；自动（跟随库存）模式视为库存全部入盘。

![转盘编辑](docs/screenshots/wheel-editor-glow.png)

### 全屏游戏里的相对鼠标选盘

全屏游戏通常会锁住或隐藏系统光标。转盘打开时会出现一个白色瞄准点：

- 系统光标能正常移动时，瞄准点跟随光标；
- 当程序检测到「鼠标在动，但系统光标不动」时，自动改用 Raw Input 相对位移驱动瞄准点；
- 瞄准点限制在转盘区域内，不会因为甩鼠标飞出屏幕；
- 鼠标停在格子上等「选中等待」读条走完即选中；速度可在「相对灵敏度」调节；
- 也可用数字键 `1`–`9` 直接选转盘格子，`0.35` 秒冷静期内不会误选。

### 独立音源栏

转盘正上方有一条独立的音源栏：

- **物理麦固定在中间**，正在发声的程序对称分列左右；
- 程序 / 网页不再占用转盘扇区，转盘满了也不会挤掉语音包；
- 瞄准到某个程序并等待读条 = 按住期间把该程序声音转播给队友（物理麦暂停混入，松手恢复）；
- 瞄准到物理麦 = 停止转播，回到只用物理麦说话。

![独立音源栏](docs/screenshots/source-dock-clean.png)

### 虚拟麦克风与三路音量

- 勾选「虚拟麦克风」后，程序把「物理麦 + 音效」混到系统默认录音设备（VB-CABLE / Voicemeeter 的录音端）；
- 「输出音量 / 监听音量 / 试听音量」三路独立，分别控制送队友、本地耳机、编辑试听；
- 关闭程序或取消勾选会自动还原原来的默认麦克风。

### 其他

- 四套配色主题：午夜紫 / 海盐蓝 / 森夜绿 / 樱雾粉；
- 停止淡出、预选模式、重播上次、切换转盘热键；
- 首次启动有 4 步新用户引导，之后可随时从左下角「使用引导」重看；
- 把鼠标停在主要文字或按钮上，会显示一句功能说明；
- 程序图标和界面小图标由 `make_icons.py` 用 Pillow 以代码绘制，未嵌入外部图片。

![新用户引导](docs/screenshots/onboarding-clean.png)

## 下载与安装

1. 打开 [Releases](https://github.com/NONG23333/shenren-xunyin/releases)，下载最新的 `ShenrenXunyin-v*-win64.zip`；
2. **完整解压** zip 到一个可写目录（不要只复制 exe，`_internal` 目录必须和 exe 放在一起）；
3. 双击 `神人讯音.exe`。

首次启动会自动弹出新用户引导。

### 虚拟声卡

「送队友」和「虚拟麦克风」需要一块虚拟声卡。发行包里附带 VB-CABLE 的**官方安装包**（原样未修改），程序检测不到虚拟声卡时会提示安装：

- 安装需要管理员权限，完成后需要重启电脑；
- VB-CABLE 是 VB-Audio 的捐赠软件（donationware）；
- 也可以自行安装 Voicemeeter，程序会自动识别；
- 在游戏 / 语音软件里，把麦克风设为系统默认或 `VoiceMeeter Output` / `CABLE Output`。

## 快速上手

1. 打开「语音包库存」，点「添加音频」导入语音；
2. 在「声音输出」里按需勾选「本地监听」「送队友」「虚拟麦克风」，选择对应设备；
3. 打开「转盘编辑」，按住语音键打开转盘、把语音包拖进格子；设置「语音键」「停止键」等；
4. 在游戏里按住语音键呼出转盘，选中语音包或上方的程序 / 物理麦音源，松开即停。

详细文字说明见 [使用说明.txt](使用说明.txt)。

## 常见问题

**转盘在游戏里看不见 / 光标锁住**
把游戏改成「窗口化」或「无边框窗口」通常能解决；全屏下程序会用 Raw Input 相对鼠标 + 白色瞄准点来选盘，参见上文。若游戏独占全屏连后台 Raw Input 都拦截，请改用无边框窗口。

**队友听不到音效**
确认「送队友」已勾选并选择了虚拟声卡（VoiceMeeter Input / CABLE Input）；确认游戏里的麦克风是系统默认或虚拟声卡录音端；确认「输出音量」不是 0。

**关闭程序后麦克风没声音**
程序退出时会还原之前的默认录音设备；如果上次异常退出，重新打开再关闭一次，或在系统声音设置里切回物理麦克风。

**支持哪些音频格式**
内置解码支持 mp3 / wav / flac / ogg；m4a / aac / wma / opus 需要系统 PATH 中有 ffmpeg。

**数据和配置文件在哪**
都在程序所在目录：`语音包/`（音频副本）、`语音包_配置.json`、`语音包_日志.txt`。不会上传到网络。

## 从源码运行 / 构建

要求 Windows 10/11 64 位、Python 3.13（其他 3.10+ 未验证）。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
# 直接运行源码
python soundboard.py
# 可选：安装构建依赖并打包
pip install -r requirements-build.txt
python build_dist.py
```

- 打包脚本用 PyInstaller 生成 `dist/神人讯音/`，并打包到上层目录的 `分发/`；
- 打包需要 `third_party/VBCABLE_Driver_Pack46.zip`（已随仓库附带官方原包）；
- 首次构建前可以运行 `python make_icons.py` 重新生成图标（通常不需要）。

### 目录结构

```
soundboard.py            主程序 / 语音包库存 / 转盘控制 / 声音输出
app_constants.py         共享常量（采样率、音频扩展名、默认停止键等）
hotkey_utils.py          快捷键解析、规范化和显示
raw_mouse.py             后台 Raw Input 鼠标/滚轮监听
sound_library.py         语音包库存、配置、收藏和最近播放持久化
library_filter.py        库存搜索、收藏/最近筛选（纯函数）
fx.py                    程序化动态波形与玻璃背景（Pillow 缓存 + 轻量 Canvas 动画）
wheel_editor.py          转盘编辑页（预设、扇区、环切、大小、颜色）
wheel_model.py           转盘 / 环切 / 分页的数据模型（纯函数）
wheel_render.py          Pillow 超采样转盘与音源栏渲染
ui_kit.py                圆角卡片、按钮、开关、滚动条、悬停提示
audio_trim.py            音频波形裁剪
wheel_transfer.py        转盘 .sxwheel 导出/导入
virtual_audio.py         虚拟声卡检测与官方安装包引导
themes.py                四套配色
make_icons.py            程序化绘制应用图标和界面小图标
app_entry.py             PyInstaller 入口
build_dist.py            打包脚本
assets/                  图标资源
third_party/             VB-CABLE 官方安装包（原样）
docs/screenshots/        README 截图
使用说明.txt / 第三方组件说明.txt
```

## 第三方组件与许可

本程序使用了一些开源库，详见 [第三方组件说明.txt](第三方组件说明.txt)：

- VB-CABLE（VB-Audio，donationware，官方安装包原样附带）
- miniaudio、sounddevice / PortAudio、numpy、Pillow、winappaudiorouter
- comtypes、pycaw、cffi / pycparser、psutil、pywin32、PyYAML、charset-normalizer、Tcl/Tk
- 仅构建时使用：PyInstaller、Python

程序不集成、不调用、不修改任何其他音效或语音类应用；分发包内没有这些应用的代码、界面、图标或截图。音源栏里看到的程序名来自 Windows 当前会话，是运行时读取的进程名 / 窗口标题，不代表与本程序有关联。

本程序与任何游戏、语音软件或音乐平台均无关联。请遵守你所在平台和游戏对语音播放、麦克风使用的规则。

## License

[MIT](LICENSE) © 2026 NONG23333

## 宣传素材

- [宣传海报（QQ 群分发用）](promo/神人讯音_宣传海报.png)
- [QQ 群宣传文案](promo/QQ群宣传文案.txt)

---

## English overview

**Voice Stupid** is a local Windows soundboard with a hold-to-open radial PTT wheel. It supports per-sound hotkeys, a microphone + sound mixer into a virtual audio cable, an independent source dock for physical mic and currently playing apps, and a relative-mouse mode for fullscreen games where the system cursor is locked. UI is Chinese-only. No audio content, accounts, telemetry or network calls are included; bring your own audio clips. Build from source with Python 3.13, or download the latest Windows x64 release.
