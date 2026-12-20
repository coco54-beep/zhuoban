# 桌伴（Zhuoban）

桌伴是一个**本地优先的 AI 伙伴**：Windows 桌面宠物（Python + PyQt5）与 Android 手机应用（Capacitor + 原生插件），可以陪聊、陪你读 TXT 书并逐句朗读，语音由本机 ZipVoice（sherpa-onnx）零样本克隆合成，离线可用。

> **这是「不带素材」的代码版仓库：**
> - 默认只有一个角色——原创吉祥物「书芽」，名字就叫 **桌伴**（`meta.json` 为通用人设与简短记忆）。
> - **不包含任何图片与音频**：不提交 PNG/JPG/WebP/GIF/ICO 等位图，也不提交 SVG / Android Vector XML 等图形产物（全部由 `mobile/tools/gen_zhuoban_icons.py` 与 `render_zhuoban_icons.py` 从代码生成）；没有 wav/mp3 等声线音频。
> - 不包含语音模型、原生库、可执行文件、安装包、用户数据、API 密钥；`worlds/` 与 `voices/` 数据也不包含。详见[不包含的资源](#不包含的资源重要)。

当前版本：PC 桌面版 **1.7.11**，Android 版 **1.1.14**（versionCode 27，debug）。

## 功能概览

- **聊天**：OpenAI 兼容接口（流式 / 非流式），支持图片输入、联网天气与必应搜索。
- **角色系统**：默认角色「桌伴」（书芽）；支持自建角色、编辑角色（改名、人设、记忆、换图、换声线）。仓库不内置其他角色、声线与世界数据。
- **朗读**：本机 ZipVoice 零样本克隆（sherpa-onnx），快速朗读使用 2 步 Flow 解码，完整模式 4 步；朗读文本规范化（百分比、温度、年份等）；LRU 缓存与后台预取。音频与模型需自备（不随仓库分发）。
- **读书（TXT）**：逐句朗读、自动续读、书架、书签、全文搜索、进度条拖动。
- **悬浮桌宠（Android）**：系统悬浮窗 + 前台服务，12 帧动作定时切换，可拖动，点击返回 App。
- **其他**：主题与自定义背景、导出单条回答的语音 WAV、独立记忆与自定义人设、聊天记录本地保存。
- **原创矢量图标**：桌宠吉祥物「书芽」——自适应 App 图标、通知栏小图标、启动页与默认角色 12 帧头像，全部由生成脚本从代码绘制，仓库只保存脚本。

## 仓库结构

```text
.
├─ pc/                          Windows 桌面版源码（Python + PyQt5）
│  ├─ appdata.py                数据目录（%LOCALAPPDATA%\Zhuoban 或便携 exe 同目录 data\）
│  ├─ start.pyw                 双击入口（源码运行）
│  ├─ launcher.py               PyInstaller 打包入口（支持 --verify-runtime 自检）
│  ├─ pet.py / brain.py / online.py / speech.py / reader.py / companion.py ...
│  ├─ appearance.py / appearance_editor.py / portrait.py / model_settings.py ...
│  └─ 使用说明.txt              桌面版使用说明
└─ mobile/                      Android 手机版
   ├─ README.md                 Android 端详细说明
   ├─ www/                      网页界面与逻辑（app.js / index.html / styles.css）
   │  ├─ avatars/index.json     仅 default 一个角色（name=桌伴）
   │  ├─ avatars/default/meta.json   默认角色「桌伴」的定义（人设 + 3 条通用记忆）
   │  └─ voices/index.json      空列表（不含任何声线音频）
   ├─ design/                   图标设计源 SVG 的输出目录（仓库不提交，由 gen 脚本生成）
   ├─ tools/                    图标生成与渲染脚本、mock LLM、CDP 调试、adb 安装脚本
   └─ android/                  Capacitor Android 工程（Java / Kotlin / 资源 XML / Gradle 配置）
      └─ app/src/main/
         ├─ java/               原生插件：ZipVoice、悬浮桌宠、自建角色、音频转码、NetFetch 等
         ├─ res/                布局、values、xml 等文本资源（矢量图标与位图由脚本生成）
         └─ assets/public/      WebView 资源（与 www/ 同步；app.js 同内容）
```

## 不包含的资源（重要）

为保护个人数据与版权，下列内容**没有**也不会提交到本仓库：

| 类别 | 说明 |
| --- | --- |
| 图片 / 图形产物 | 位图（PNG/JPG/WebP/GIF/ICO）与矢量图形（SVG 头像、`design/*.svg`、Android 矢量图标 XML）都不提交。默认角色「桌伴」的头像 SVG 与 Android 矢量图标（自适应图标、通知栏图标）由 `mobile/tools/gen_zhuoban_icons.py` 生成；悬浮桌宠/旧系统所需的 WebP、mipmap PNG 与 11 张启动页 PNG 由 `mobile/tools/render_zhuoban_icons.py` 渲染。其他角色素材需自备。 |
| 音频 | `www/voices/*.wav|*.txt`（参考音与文本）全部不包含，`voices/index.json` 为空；没有内置声线。 |
| 语音模型 | `mobile/android/app/src/main/assets/zhuoban_tts/model.zip`（ZipVoice 模型，约 159 MB）不包含。 |
| 原生库 | `mobile/android/app/src/main/jniLibs/{arm64-v8a,x86_64}/libonnxruntime.so`、`libsherpa-onnx-jni.so`（sherpa-onnx v2.0.4）不包含。 |
| 数据文件 | `worlds/`（结构化世界数据）与 `voices/` 全部不包含。 |
| Capacitor 依赖 | `mobile/node_modules/`（`@capacitor/android`、`@capacitor/core` 5.7.8）不包含。 |
| 构建产物 | `build/`、`.gradle/`、`dist/`、`*.apk`、`*.exe`、`*.zip`、日志、截图、备份目录不包含。 |
| 密钥与用户数据 | 没有任何 API Key、Token、聊天记录、偏好设置、`model.private.json`、`preferences.json`、导出文件。 |
| 个人配置 | 默认接口地址已替换为占位地址 `https://api.example.com/v1`，真实服务器地址请在使用时于应用内设置。 |

## PC 桌面版（pc/）

### 环境

- Windows 10/11，64 位 Python 3.10（推荐 `python` / `pythonw`）
- 依赖：

```bash
pip install PyQt5 numpy pywin32 sherpa-onnx
```

`sherpa_onnx` 仅语音朗读需要；缺少本地模型/语音数据时语音相关功能不可用，其余功能可正常运行。

### 运行

```bash
python pc/start.pyw
```

- 默认角色名为「桌伴」，人设为通用桌伴人设（不含原著角色/记忆）；可在「角色编辑」里修改或新建角色。
- 源码运行时数据目录为 `%LOCALAPPDATA%\Zhuoban\`（`preferences.json`、`model.private.json`、`chats.json`、`avatars/`、`memory.json` 等）；用 PyInstaller 打包且 exe 同目录存在 `data\` 时为便携模式，数据全部写到 `data\`。
- 仓库不带图片素材，桌面宠物的界面图（头像动作图、图标等）需要你自备并通过「上传新形象…」或放入 `avatars/` 后使用。

### 配置 API

首次启动会打开设置（或右键托盘 → 设置），在「模型接口」里选择服务商或自定义接口，填入自己的 Base URL、模型 ID 与 API Key：

- Key 通过 Windows DPAPI（`win32crypt`）加密后存入数据目录的 `model.private.json`，不落明文、不随仓库分发。
- 支持 Ollama / LM Studio 等本地 OpenAI 兼容接口（默认 `http://127.0.0.1:11434/v1`）。

### 打包（可选）

使用 PyInstaller 以 `pc/launcher.py` 为入口（`--windowed` 单文件），将自备的界面素材、图标、`worlds/` 与 `sherpa_onnx` 的二进制/数据一并打入；原打包版本为 1.7.11。`pc/launcher.py --verify-runtime` 可在无界面下做启动自检并输出 `runtime-test.json`（部分检查项需要内置素材）。

## Android 手机版（mobile/）

### 目录说明

- `mobile/www/`：网页界面与业务逻辑（`app.js` 约 1.9 MB 单文件、`index.html`、`styles.css`、`avatars/default/meta.json`、`avatars/index.json`）。
- `mobile/android/`：Capacitor Android 工程（`com.zhuoban.pet`），Java/Kotlin 原生插件：
  - `ZipVoicePlugin.kt`：sherpa-onnx ZipVoice 合成与 AudioTrack 播放、分段播放、缓存与预取。
  - `LocalAvatarPlugin.java`：自建角色存储、选图/换帧、选 TXT、录音导入导出等。
  - `AudioWav.java`：录音解码并重采样为 24 kHz 单声道 WAV。
  - `OverlayPetPlugin.java` / `OverlayPetService.java`：悬浮桌宠前台服务与通知。
  - `NetFetchPlugin.java`：原生 HTTP 请求（天气/搜索，规避 CORS）。
  - `Tts.kt`：sherpa-onnx v2.0.4 Kotlin API。
- `mobile/tools/`：`gen_zhuoban_icons.py`（生成矢量图标与头像）、`render_zhuoban_icons.py`（渲染位图）、`mock_llm.py`、`install_run.sh`、`cdp_eval.py`。

### 图标与头像生成（仓库不含图片，全部由脚本重建）

图标是原创矢量吉祥物「书芽」：品牌绿（`#2F6F5E`）圆底 + 奶油色圆脸 + 头顶两片嫩芽（左暖黄 / 右薄荷）+ 大眼睛、腮红与小鼻子，共 12 个动作表情：`front / read / think / talk / wave / tea / happy / care / curious / serious / write / nap`。

```bash
# 1) 纯标准库：生成默认角色 12 帧 SVG 头像、design/*.svg 设计源、Android 矢量图标 XML（自适应图标 + 通知栏图标）
python mobile/tools/gen_zhuoban_icons.py

# 2) 栅格化（仅本地生成位图，不提交）：SVG -> 默认角色 WebP、mipmap PNG、11 张启动页 PNG
#    需要 pip install playwright pillow && playwright install chromium
python mobile/tools/render_zhuoban_icons.py
```

生成后的文件位置（均已被 `.gitignore` 忽略）：

- 第 1 步：`mobile/www/avatars/default/<frame>.svg`、`mobile/design/*.svg`、`mobile/android/app/src/main/res/drawable/{ic_launcher_background,ic_launcher_foreground,ic_stat_zhuoban}.xml`、`mobile/android/app/src/main/res/mipmap-anydpi-v26/ic_launcher{,_round}.xml`
- 第 2 步：`mobile/android/app/src/main/assets/public/avatars/default/<frame>.webp + .svg + meta.json`、`res/mipmap-*dpi/*.png`、`res/drawable/splash.png` 及 `res/drawable-land-*/splash.png`、`res/drawable-port-*/splash.png`

说明：

- Web 端默认角色（未自定义图片时）直接加载 `avatars/default/<frame>.svg`；Android 原生悬浮桌宠读取由渲染脚本生成的 `assets/public/avatars/default/*.webp`（448×448，质量 92）。
- Android 8.0+ 使用自适应图标：`res/mipmap-anydpi-v26/ic_launcher.xml` 引用 `@drawable/ic_launcher_background` 与 `@drawable/ic_launcher_foreground`（108dp 视口矢量）；旧系统回退 `mipmap-*dpi/*.png`。通知栏小图标为白色剪影矢量 `drawable/ic_stat_zhuoban.xml`。

### 素材准备（不随仓库）

1. **Capacitor 依赖**：`cd mobile && npm install @capacitor/core@5.7.8 @capacitor/android@5.7.8`（`android/capacitor.settings.gradle` 引用 `../node_modules/@capacitor/android/capacitor`）。
2. **语音模型**：把 ZipVoice 的模型压缩包放到 `mobile/android/app/src/main/assets/zhuoban_tts/model.zip`；声线参考音与文本放到 `mobile/www/voices/` 与 `mobile/android/app/src/main/assets/public/voices/`（同时把 `voices/index.json` 更新为可用声线列表）。
3. **原生库**：把 `libonnxruntime.so`、`libsherpa-onnx-jni.so` 放到 `mobile/android/app/src/main/jniLibs/{arm64-v8a,x86_64}/`。
4. **图片与网页资源**：运行上面的 `gen_zhuoban_icons.py` 与 `render_zhuoban_icons.py`；把 `www/` 同步到 `android/app/src/main/assets/public/`（保留渲染好的 `avatars/default/*.webp`）。其他角色头像、`worlds/` 等按需自备。

### 构建 debug APK

需要 JDK 17、Android SDK（platform 33 / build-tools）、Gradle 8.x（工程自带 wrapper）以及 Node 的 Capacitor 依赖。在 WSL Ubuntu / Linux / macOS 中：

```bash
export ANDROID_HOME="$HOME/Android/Sdk"       # 按本机 SDK 路径修改
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
bash mobile/android/build_apk.sh
# 产物：mobile/android/app/build/outputs/apk/debug/app-debug.apk（debug 签名，可直接侧载）
```

Windows 下可在 WSL 中运行；使用 Android Studio 时请新建 `mobile/android/local.properties` 写入 `sdk.dir`。首次点「朗读」会把内置 ZipVoice 模型解压到应用私有目录并复制声线，之后离线合成。

### 配置 API

App 内「设置 → 模型接口」填写自己的 OpenAI 兼容 Base URL、模型 ID 与 API Key。仓库里的默认地址是占位地址 `https://api.example.com/v1`；API Key 只保存在本机 WebView `localStorage`，不会写入 APK，也不随仓库分发。

### 开发与调试工具

- `python mobile/tools/mock_llm.py`：启动本地 OpenAI 兼容 mock 服务（`0.0.0.0:18080`），请求记录写入同目录 `mock_requests.jsonl`（已在 `.gitignore` 中忽略）。模拟器内可通过 `http://10.0.2.2:18080/v1` 访问。
- `bash mobile/tools/install_run.sh [apk路径]`：安装并启动 APK，并把 WebView 调试端口转发到本机 `9222`（可用 `ADB=/path/to/adb` 覆盖 adb 路径）。
- `python mobile/tools/cdp_eval.py "<JS表达式>"`：通过 Chrome DevTools Protocol 在 WebView 中执行 JavaScript（默认读取 `127.0.0.1:9222`）。
- 更多说明见 [`mobile/README.md`](mobile/README.md)。

## 隐私与许可

- 本仓库不包含任何个人密钥、Token、真实服务器地址、本机用户名/路径、聊天记录或用户数据；发布前已做敏感信息扫描。
- 源码以 [MIT License](LICENSE) 发布。
- 本仓库未包含第三方模型/素材本体（如 ZipVoice、sherpa-onnx、onnxruntime 及相关角色/音频/图片素材）；如需使用这些资源，请自行获取并遵守其各自的许可协议。
