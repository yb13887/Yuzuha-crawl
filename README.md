# Yuzuha-crawl 1.2.0

Windows x64 桌面版。支持 TikTok 和 Instagram 视频链接整理、数据筛选，以及从本地视频生成中文分镜脚本和 AI 视频提示词。

[下载 Windows 便携版](https://github.com/yb13887/Yuzuha-crawl/releases/latest)

完整解压到可写目录，双击 Yuzuha-crawl.exe。便携版包含 Python 和 FFmpeg，需要 Windows 10/11、.NET Framework 4.8 和 Chrome。无需 GitHub 令牌。

## AI 视频脚本

1. 点击「AI 视频脚本」，选择最长 5 分钟的 MP4、MOV、MKV、WebM、M4V 或 AVI。
2. 在 [Google AI Studio](https://aistudio.google.com/apikey) 获取 Gemini API Key，在窗口中填写或设置 GEMINI_API_KEY 环境变量。模型可改为账号可用的 Gemini 视频理解模型。
3. 可填写「改成 15 秒竖屏产品广告，输出英文镜头提示词和中文原创口播」等要求。点击「一键生成」将压缩后的视频、音频及创作要求发送到 Google Gemini，可能产生费用。仅处理有权上传的素材。
4. 查看时间码、镜头、口播、字幕与改编提示词。点击「复制生成提示词」用于其他视频制作工具。文本自动保存在 Scripts。生成结果可能遗漏快切、细小字幕或对白，请复核。软件本身不渲染新视频。

本机输入的 AI 密钥仅用于当前进程。不要公开含登录信息的 auth、浏览器配置、个人视频或生成脚本。遇到平台验证请按页面要求操作。

## 从源码构建

在 Windows x64 安装 Python 3.12、Chrome、FFmpeg（含 ffprobe）及 .NET Framework 4.8。确保 python、ffmpeg 和 ffprobe 在 PATH 中。在源码目录运行以下 PowerShell 命令。

```powershell
python -m pip install --target vendor playwright==1.66.1 yt-dlp==2026.12.12 certifi
$fw='C:\Windows\Microsoft.NET\Framework64\v4.0.30319'; & "$fw\csc.exe" /nologo /nowarn:0649 /target:winexe /platform:x64 /codepage:65001 /win32icon:flower.ico /out:Yuzuha-crawl.exe /r:"$fw\WPF\PresentationFramework.dll" /r:"$fw\WPF\PresentationCore.dll" /r:"$fw\WPF\WindowsBase.dll" /r:System.Xaml.dll /r:System.Web.Extensions.dll Desktop.cs Story.cs
```

第三方组件按各自许可证提供。[FFmpeg 项目](https://ffmpeg.org/) · [Python](https://www.python.org/) · [Playwright](https://github.com/microsoft/playwright-python) · [yt-dlp](https://github.com/yt-dlp/yt-dlp)
