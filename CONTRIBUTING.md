# 参与 NikkeAPS 开发

## 开发环境

使用 Windows x64 和 64 位 Python 3.11 或 3.12。在仓库根目录运行安装脚本，依赖会安装到项目的 `.venv`。

```powershell
.\setup.cmd
.\.venv\Scripts\python.exe -m nikkeaps
```

应用入口位于 `src/nikkeaps/__main__.py`。Qt 页面位于 `src/nikkeaps/ui/pages/`，采集、OCR 和工作簿导出位于 `src/nikkeaps/extraction/`，素材匹配和 Spine 播放位于 `src/nikkeaps/media/`。Windows 安装与打包脚本位于 `scripts/`，项目模板、便携版和素材配置见 [使用指南](docs/使用指南.md)。

## 本地验证

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -v
Remove-Item Env:QT_QPA_PLATFORM
```

Windows CI 在 Python 3.11 和 3.12 上执行同样的依赖检查和测试。涉及真实游戏交互、OCR 校准、系统主题或 Spine 播放的改动，需要另外在 Windows 桌面验证。涉及打包时，在 PowerShell 7 中按 [构建说明](docs/使用指南.md#构建-windows-便携版)检查 EXE 和 ZIP。

## 提交改动

1. 从 `dev` 创建任务分支，功能提交按独立改动组织。
2. 将 PR 的目标分支设为 `dev`，说明改动范围、测试结果和仍需实机验证的场景。
3. 界面改动附真实应用截图，截图使用示例记录。诊断文件如需放入 Issue，先移除 UID、账户信息和本机路径。个人配置、采集结果、模型缓存和打包目录均留在本机。
4. 便携包由维护者在验收后安排发布。
