# GoDraw

[English](README.md)

GoDraw 记录你真正画画的时间。它是一个 Windows 小工具：你在 Clip Studio
Paint、Krita、Photoshop 等绘画软件里画画时自动计时，走神时提醒你回来。

- **自动计时**：你添加的绘画软件在前台、你在动笔时计时。
- **手动计时**：自己开始、暂停、完成的计时，可以设成没在画时自动暂停。
- **小窗**：显示时间，不挡画面。
- **记录**：可以修改、新建、删除和导出，有分项统计和每天的热力图。
- **专注模式**：停下来不画时提醒你。
- 简体中文、English、日本語；Windows 11 风格或 GoDraw 的手绘风格。

## 安装

在 [Releases](https://github.com/abandon-etc/GoDraw/releases) 下载
`GoDraw-Setup-版本号.exe` 并运行。需要 Windows 10 或 11（64 位），只给当前用户
安装，不需要管理员权限。安装程序没有签名，Windows 可能会提醒：点“更多信息”，
再点“仍要运行”。

记录和设置保存在 `%LOCALAPPDATA%\GoDraw`，每天自动备份一份记录。

## 卸载

在 GoDraw 的“通用”页，或 Windows 的“已安装的应用”里卸载。记录和设置默认保留，
勾选后才会移到回收站。

## 隐私

每条记录只有日期、开始和结束时间、时长、是否自动计时，以及你选的分类和进度。
设置里保存你在 GoDraw 里设置的内容，例如你添加的绘画软件、自定义的文字和窗口位置。

自动计时开着时，GoDraw 会查看前台是哪个程序、键盘和鼠标多久没有操作，用来判断
你是否在画，这些都不保存。不记录按键，不读窗口标题。打开“手动计时自动暂停”后，
手动计时有没完成的时间时也会这样判断。

用安装程序装的 GoDraw 会检查更新：启动一分钟后问一次，一直开着的话每天再问一次，
问不到时每小时再试。它向 GitHub（api.github.com）问最新版本号，发出去的只有
GoDraw 自己的版本号，不带记录和设置；和访问任何网站一样，GitHub 会看到你的 IP
地址。可以在“通用”页关掉“自动检查更新”，关掉后只有点“检查更新”时才联网。

有新版本时，点“立即更新”后，GoDraw 从 GitHub（github.com）下载安装包，并和这次
发布的校验和核对；然后保存计时、退出、装上新版本并重新打开。除此之外 GoDraw
不联网。

## 从源代码运行

在 Windows 上装好 Python 3.15 和 [uv](https://docs.astral.sh/uv/)：

```
uv sync
uv run godraw
uv run pytest
```

要打包安装程序，先装 [Inno Setup 7](https://jrsoftware.org)，再运行
`uv run python -B packaging/build.py <输出文件夹>`，输出文件夹要在项目外面。

## 许可证

Copyright (C) 2026 abandon-etc

GoDraw 是自由软件：你可以按照自由软件基金会发布的 GNU Affero 通用公共许可证
第 3 版或（由你选择）任何更新的版本，重新发布或修改它。发布 GoDraw 是希望它有用，
但不提供任何担保。详见 [LICENSE](LICENSE)（法律效力以英文原文为准）。

GoDraw 用到的其他项目按各自的许可证使用，见
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
