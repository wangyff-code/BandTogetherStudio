# Band Together Studio

为《潜渊症》Band Together 模组制作乐曲。导入音频或 MIDI，在时间轴上剪辑、混音、编辑演奏动作，再导出为附加 Mod。

## Windows x64 快速开始

1. 打开本仓库的 **Releases**，在最新版本的 **Assets** 中下载以 **-Portable.exe** 结尾的文件。[直接下载 v1.4.0 单文件版](https://github.com/wangyff-code/BandTogetherStudio/releases/download/v1.4.0/BandTogetherStudio-1.4.0-win64-Portable.exe)
2. 启动程序，点击空白时间轴上的「试听 Harbour Lights」，试用小提琴与萨克斯二重奏。
3. 按[制曲指南](docs/使用说明.md)导入自己的音轨并导出。游戏内读取这两种乐器的动作谱需要 Band Together 0.8.4 或更新版本。

程序内含 Python 与 FFmpeg，界面依赖 Microsoft Edge WebView2。可选的本地 AI 分轨扩展和模型在首次使用时下载。

## 从源码构建

在 Windows x64 上准备 Python 3.12、Node.js 22 和 PowerShell 7，确保 python 和 npm.cmd 在 PATH 中。在仓库根目录运行以下命令。

~~~powershell
pwsh -File ./Build.ps1
~~~

脚本会创建独立环境、安装依赖、构建前端、打包和自检。输出位于 release 目录。已有发行包可用 .build/venv/Scripts/python.exe tests/portable.py 复测。

## 第三方组件

模型实现的许可见 [ai/models/LICENSE](ai/models/LICENSE)。发行包包含第三方组件说明与 [FFmpeg 相关 GPL 文本](docs/GPL-3.0.txt)。模型来源和使用说明见制曲指南。
