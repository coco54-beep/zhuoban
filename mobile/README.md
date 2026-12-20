# 桌伴 Android 端（mobile/）

基于 Capacitor（`@capacitor/android` 5.7.8）+ 原生插件的桌伴手机版，当前版本 **1.1.14**（versionCode 27，debug）。

> 本仓库是「不带素材」的代码版：默认只有一个角色 **桌伴**（原创吉祥物「书芽」），不包含任何图片（位图与 SVG/矢量产物均不提交，由脚本生成）和音频（声线、模型均不包含）。

## 目录

```text
mobile/
├─ www/                  网页界面与逻辑（WebView 加载）
│  ├─ app.js             全部前端逻辑：聊天、朗读、读书（TXT）、角色、主题等（CRLF）
│  ├─ index.html         页面结构（当前版本提示 Android 1.1.14）
│  ├─ styles.css         样式
│  ├─ avatars/index.json 只有 default 一个角色（name=桌伴）
│  ├─ avatars/default/meta.json   默认角色「桌伴」的定义（人设 + 3 条通用记忆）
│  └─ voices/index.json  空列表（不含任何声线）
├─ design/               图标设计源 SVG 的输出目录（仓库不提交，由 gen 脚本生成）
├─ tools/
│  ├─ gen_zhuoban_icons.py       仅标准库：生成 SVG 头像、设计源 SVG、Android 矢量 XML（自适应图标 / 通知栏图标）
│  ├─ render_zhuoban_icons.py    Playwright + Pillow：把 SVG 渲染为默认角色 WebP、mipmap PNG、11 张启动页 PNG
│  ├─ mock_llm.py                本地 OpenAI 兼容 mock（端口 18080）
│  ├─ install_run.sh             安装并启动 APK，转发 WebView 调试端口 9222
│  └─ cdp_eval.py                通过 CDP 在 WebView 中执行 JS
└─ android/              Capacitor Android 工程（com.zhuoban.pet）
   └─ app/src/main/
      ├─ AndroidManifest.xml
      ├─ assets/capacitor.config.json、capacitor.plugins.json
      ├─ assets/public/       与 www/ 同步（app.js 同内容）；avatars/default 含 meta.json
      ├─ java/com/zhuoban/pet/
      │  ├─ ZipVoicePlugin.kt      sherpa-onnx ZipVoice 合成与 AudioTrack 播放
      │  ├─ LocalAvatarPlugin.java 自建角色存储、换帧、选 TXT、录音导入导出
      │  ├─ AudioWav.java          录音解码并重采样为 24 kHz 单声道 WAV
      │  ├─ OverlayPetPlugin.java  悬浮桌宠权限与启动
      │  ├─ OverlayPetService.java 悬浮窗前台服务与通知（通知小图标 ic_stat_zhuoban）
      │  ├─ NetFetchPlugin.java    原生 HTTP 请求（天气 / 搜索）
      │  └─ MainActivity.java
      ├─ java/com/k2fsa/sherpa/onnx/Tts.kt   sherpa-onnx v2.0.4 Kotlin API
      └─ res/
         ├─ layout/activity_main.xml、values/*.xml、xml/*.xml
         └─ （drawable 矢量图标、mipmap-anydpi-v26 自适应图标、mipmap-*dpi 与 splash PNG 均为生成产物，不在仓库中）
```

## 默认角色：桌伴（书芽）

- 默认角色名为 **桌伴**，形象是原创矢量吉祥物「书芽」：品牌绿（`#2F6F5E`）圆底 + 奶油色圆脸（`#FBF3E2`）+ 头顶两片嫩芽（左暖黄 `#F6E3BE`、右薄荷 `#B9E3CF`）+ 大眼睛、腮红、小鼻子。
- 12 个动作表情：`front / read / think / talk / wave / tea / happy / care / curious / serious / write / nap`（各自带书、思考泡泡、挥手爪、茶杯、爱心、问号、铅笔、Z 等小元素）。
- `avatars/index.json` 仅包含 `{"id": "default", "name": "桌伴"}`；`avatars/default/meta.json` 是通用人设与 3 条简短记忆，不含原著角色设定；`voices/index.json` 为空（没有内置声线）。
- Web 端：`app.js` 的 `avatarUrl(id, file)` 在 `id === 'default'` 且没有本地覆盖目录时返回 `avatars/default/<frame>.svg`；其他角色仍使用位图。
- Android 原生悬浮桌宠读取位图：由 `render_zhuoban_icons.py` 把 SVG 渲染成 `assets/public/avatars/default/<frame>.webp`（448×448，质量 92）并同步 `.svg` 与 `meta.json`。
- Android 8.0+ 自适应图标：`mipmap-anydpi-v26/ic_launcher(.xml/_round.xml)` 引用 `@drawable/ic_launcher_background` 与 `@drawable/ic_launcher_foreground`（108dp 矢量，内容在 66dp 安全区内）。
- 通知栏小图标：白色剪影矢量 `drawable/ic_stat_zhuoban.xml`（`OverlayPetService` 中 `.setSmallIcon(R.drawable.ic_stat_zhuoban)`）。
- 启动页：奶油底 `#F6F1E7` + 居中圆角方形图标，共 11 张（`drawable/splash.png`、`drawable-land-*`、`drawable-port-*`）。

## 重新生成图标与头像（仓库不含任何图片）

```bash
# 1) 生成纯文本矢量资源（幂等，可重复运行；输出已加入 .gitignore）
python mobile/tools/gen_zhuoban_icons.py

# 2) 渲染位图（仅在本地产出，仓库不提交）：需要 pip install playwright pillow && playwright install chromium
python mobile/tools/render_zhuoban_icons.py
```

生成后的文件位置：

- 第 1 步：`www/avatars/default/<frame>.svg`、`design/*.svg`、`res/drawable/{ic_launcher_background,ic_launcher_foreground,ic_stat_zhuoban}.xml`、`res/mipmap-anydpi-v26/ic_launcher{,_round}.xml`
- 第 2 步：`assets/public/avatars/default/<frame>.webp + .svg + meta.json`、`res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/{ic_launcher,ic_launcher_round,ic_launcher_foreground}.png`、`res/drawable/splash.png` 及 `res/drawable-land-*/splash.png`、`res/drawable-port-*/splash.png`

## 缺失资源（需自备，仓库不包含）

- 默认角色与图标的 SVG / 矢量 XML / WebP / PNG：运行上面两个脚本生成。
- `mobile/node_modules/`：`@capacitor/core`、`@capacitor/android` 5.7.8（`capacitor.settings.gradle` 依赖其中的 `capacitor` 子工程）。
- `android/app/src/main/assets/zhuoban_tts/model.zip`：ZipVoice 语音模型压缩包（约 159 MB）。
- `android/app/src/main/jniLibs/{arm64-v8a,x86_64}/libonnxruntime.so`、`libsherpa-onnx-jni.so`。
- 声线音频：`www/voices/*.wav|*.txt`（及 `voices/index.json` 声线列表）——仓库内 `voices/index.json` 为空。
- 其他角色头像 `www/avatars/<id>/`、`avatars/index.json` 中的更多角色、`www/worlds/` 世界数据 JSON。

## 构建

环境：JDK 17、Android SDK（compileSdk 33 / targetSdk 33 / minSdk 22）、Gradle 8.x、Node（Capacitor 依赖）。

```bash
# 1) 在仓库根目录生成图标与位图
python mobile/tools/gen_zhuoban_icons.py
python mobile/tools/render_zhuoban_icons.py

# 2) 同步网页资源到 Android assets（保留 render 生成的 avatars/default/*.webp）
cp -r mobile/www/* mobile/android/app/src/main/assets/public/

# 3) 构建（WSL / Linux / macOS）
export ANDROID_HOME="$HOME/Android/Sdk"
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
bash mobile/android/build_apk.sh
# 产物：mobile/android/app/build/outputs/apk/debug/app-debug.apk
```

> 构建前把仓库不带的大文件（模型、so、node_modules）放到上述路径；首次点「朗读」会把模型解压到应用私有目录并复制声线，之后离线合成。

## 调试

```bash
# 本地 mock LLM（OpenAI 兼容，0.0.0.0:18080）
python mobile/tools/mock_llm.py

# 安装并启动 APK（默认取 android/app/build/outputs/apk/debug/app-debug.apk），转发 WebView 调试端口 9222
bash mobile/tools/install_run.sh

# 通过 CDP 在 WebView 中执行 JS
python mobile/tools/cdp_eval.py "document.title"
```

## 备注

- `www/app.js` 为 CRLF 行尾；`www/` 与 `android/app/src/main/assets/public/` 中的 `app.js`、`index.html`、`styles.css`、`avatars/default/meta.json`、`avatars/index.json`、`voices/index.json` 必须保持一致（本仓库二者完全相同）。
- 默认接口地址为占位地址 `https://api.example.com/v1`；API Key 在应用设置里填写，只保存在 WebView `localStorage`。
- 编辑角色不会修改 APK 自带 assets：改名/人设/记忆覆盖存 `localStorage`，换图存应用私有目录 `files/avatars/<id>/` 并把覆盖目录记到 `zb_frames_<id>`，声线覆盖存 `files/avatars/custom_<id>/`。
- 悬浮桌宠从 `assets/public/avatars/<id>/` 读取头像；默认角色回退读 `avatars/default/<frame>.webp`，自建角色 `local_*` 从 `files/avatars/<id>/` 读取。
