# 若娜瓦桌面助手 · Ronova 0.3.0

若娜瓦是面向 Windows x64 的桌面助手。点击桌面头像，可打开陪伴聊天、Codex 工作区、桌面整理、截图或设置。

[Windows 下载](https://github.com/LMHaruna/Ronova-desktop-assistant/releases) · [发布说明](RELEASE_NOTES.md) · [反馈问题](https://github.com/LMHaruna/Ronova-desktop-assistant/issues)

![桌面头像和功能入口](docs/screenshots/desktop-launcher.png)

## 安装与登录

1. 在 GitHub Releases 选择所需版本，下载对应的 `Ronova-Setup.exe`。建议预留至少 **45 GiB**，并确保 Windows x64 能访问 GitHub 和运行 .NET Framework 4.8。
2. 双击安装器，选择空目录。安装器会下载、校验并解压资源。下载中断后，可使用同一安装目录重试。
3. 启动 `Ronova.exe`。在「设置 → 大模型 → ChatGPT」登录账号。工作区与陪伴聊天共用该登录。在 ChatGPT 卡片中选择聊天模型和推理强度后即可开始聊天。

通过 ChatGPT 登录使用 Codex 聊天无需配置 API Key。聊天、记忆分析和主动联系会使用 Codex 额度。可选的千问与 DeepSeek 模型按各自的服务配置使用。千问实时语音需要千问密钥和相应服务权限。

## 陪伴聊天与语音

- 支持文字、麦克风输入、语音通话和静态立绘通话。语音识别在本机运行。
- Codex 聊天可用本地 IndexTTS-2.5 朗读最终回复。开启自动播放即可在文字聊天中听到语音。
- 支持聊天记录、长期记忆和关系阶段。可在记忆设置中用自然语言更正或删除记忆。主动文字和主动来电可分别开启。

![陪伴聊天](docs/screenshots/companion-chat.png)

## Codex 工作区

在「若娜瓦加班区」选择项目目录和会话，可切换模型、推理强度和审批方式。工作区支持修改已发送消息后从该处继续，也可展开查看修改的文件。

标题栏拖到屏幕右侧可吸附，点击侧边条可折叠或展开。预览区可查看图片、代码、PDF 和支持的文档。截图支持多选区，可在发送前加画笔、文字和形状标记。可通过 `Extensions/MCP` 和 `Extensions/Skills` 添加本机扩展。

![Codex 工作区](docs/screenshots/codex-workspace.png)

## 桌面整理与游戏性能

- **桌面整理**可随 Ronova 启动。分区可自行新建和改名，新文件优先匹配已有分区，再结合文件名、格式和本地语义模型归类。支持自动创建分区和靠左对齐。手动移出分区的图标会保留在桌面。千问辅助默认关闭，开启后可能将文件名和分区名发送给千问。
- **游戏模式**在识别到游戏窗口时隐藏桌面头像，在游戏所在屏幕左上角显示显卡占用、显卡温度、内存占用和 FPS。支持识别 Steam、Epic、GOG 以及部分独立安装的游戏。FPS 由 Intel PresentMon 采集，无法读取的指标显示「—」。

![桌面整理分区](docs/screenshots/desktop-organizer.png)

## 本机数据

`data/` 保存陪伴聊天、记忆和桌面分区配置。Windows 用户的 `%LOCALAPPDATA%\Ronova` 保存模型凭据和 Ronova 使用的 Codex 登录与会话。个人数据和本机插件、技能适合单独备份。

## 源码维护与打包

以下命令适用于已有完整运行时的开发目录。检查依赖前请从托盘退出 Ronova。

```powershell
.\维护工具.cmd verify-runtime --quick
.\维护工具.cmd test
.\scripts\run-python.cmd .\scripts\audit_github_release.py
.\scripts\run-python.cmd .\scripts\build_desktop_package.py .\dist\Ronova-0.3.0-Windows-x64-Offline
```

打包脚本按清单复制源码、资源和运行时。在线安装器需要将上面的目录原名打成 ZIP，再用 `scripts/build_online_installer.py --github-repo` 生成安装器、分卷和校验清单。提交前请复查隐私扫描结果及实际提交的文件。

[第三方组件许可与声明](THIRD_PARTY_NOTICES.md)
