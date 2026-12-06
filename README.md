# pupu

pupu 是基于 Lulu 4.4.1 的个人版 macOS 内容工作台，适用于 Apple Silicon Mac 和 macOS 15 或更高版本。可以导入音视频转写、管理文稿、采集作品、录制直播和制作配音。侧栏、工作区和图标采用了新的设计。

将 pupu.app 拖入「应用程序」，也可以放入个人的「应用程序」文件夹。模型按需准备。个人版使用独立的运行目录及安装身份，通过新版 pupu 安装包更新。

## 构建个人版

在 Apple Silicon Mac 上安装 Python 3.11、PyInstaller 6.20.0 和 Xcode 命令行工具。取得与源码标签 v4.4.1 一致的原版 Lulu.app，可将其中签名的运行库用作构建缓存。本构建重新编译第一方 Python 模块并保留第三方运行库。构建只读取原包。

```sh
python3.11 branding/styles.py
git status --short
# 提交本地修改后运行
python3.11 branding/build.py --base /Applications/Lulu.app --output ~/Applications/pupu.app
```

原始工程和完整构建方法见 [Lulu](https://github.com/AidenXu-1/Lulu) 和 [BUILDING.md](BUILDING.md)。第一方源码沿用 [MIT 许可证](LICENSE)，Lulu 原作者为兆基。第三方组件见 [第三方说明](THIRD_PARTY_NOTICES.md)。
