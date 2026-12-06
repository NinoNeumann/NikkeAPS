<p align="center">
  <img src="src/nikkeaps/resources/branding/nikkeaps.png" width="88" alt="NikkeAPS 图标">
</p>

<h1 align="center">NikkeAPS</h1>

<p align="center">《胜利女神：新的希望》Windows PC 国服的练度采集与角色图鉴。</p>

NikkeAPS 通过桌面截图和本地 OCR 采集技能等级、收藏品、装备等级与词条。支持按游戏名单批量导入全部已拥有角色，并导出 Excel。PySide6 和 QFluentWidgets 界面跟随 Windows 浅色或深色设置。

[快速开始](#快速开始) · [界面预览](#界面预览) · [使用指南](docs/使用指南.md) · [参与开发](CONTRIBUTING.md)

## 功能

- **练度提取**支持指定角色、模板名单和游戏内全部已拥有角色。全量采集保留游戏排序，抓图与识别可并行。
- **我的 NIKKE 总览**集中显示已拥有角色、采集进度和收藏品分布，分别统计身份待确认与装备等级待核实。
- **已拥有角色**支持按名称搜索，按稀有度、属性、职业、爆裂阶段和收藏品状态筛选。卡片可打开对应角色的练度详情。
- **我的 NIKKE**浏览历史批次，查看角色立绘、技能等级、收藏品与珍藏品、装备等级及词条。有本地 Spine 素材和播放器时，可切换站立、战斗、装扮及可用版本。
- **素材导入**从国服 WeGame 安装目录读取本机缓存，建立头像、装备、技能和收藏品图标库，打开角色详情时按需整理 Spine。
- **Excel 导出**输出单独的工作簿。模板以外的角色进入「模板外角色」工作表，原始截图与核对记录保留在本地批次目录。

## 界面预览

以下截图来自桌面应用，角色练度与采集统计均使用示例数据。

### 我的 NIKKE 总览

![首页显示采集进度、身份与装备等级待核实情况和收藏品分布](docs/screenshots/overview.png)

### 已拥有角色

![已拥有角色图鉴显示头像、角色属性和筛选控件](docs/screenshots/owned-gallery.png)

### 我的 NIKKE

![角色练度详情显示 Spine 立绘、技能与收藏品等级、装备等级和词条](docs/screenshots/character-details.png)

### 练度提取

![练度提取页面显示 Excel 模板、输出目录、采集范围、启动预检和运行状态](docs/screenshots/extraction.png)

## 快速开始

### Windows 便携版

将便携 ZIP 完整解压到可写目录，双击 `NikkeAPS.exe`。在源码中构建便携 ZIP 的命令见 [构建 Windows 便携版](docs/使用指南.md#构建-windows-便携版)。

### 从源码运行

1. 安装 64 位 Python 3.11 或 3.12。
2. 在项目根目录运行 `setup.cmd`。看到 `Setup completed` 后，双击 `start-nikkeaps.vbs`。
3. 登录游戏并停在大厅。在「练度提取」使用随附的 `练度模板.xlsx`，选择采集范围，再点「启动预检」和「开始提取」。

首次使用可以先采集一位角色，检查「我的 NIKKE」中的记录与 Excel。采集时将游戏保持在前台，按 Esc 或将鼠标移到屏幕左上角可以停止。游戏以管理员权限运行时，请用同等权限启动 NikkeAPS。依赖安装和首次 OCR 初始化可能需要联网，截图识别在本机执行。

需要角色图片时，请先打开「素材导入」并选择包含 `nikke.exe` 的游戏目录。普通 Unity 缓存可以直接读取。NKAB 缓存和动态播放的本机组件配置见 [素材导入说明](docs/使用指南.md#从游戏目录导入素材)。

默认输出到 `runs/<批次>/`。配置、素材目录、结果核对和故障排查见 [使用指南](docs/使用指南.md)。

## 开发与测试

应用代码位于 `src/nikkeaps/`，测试位于 `tests/`，安装和构建脚本位于 `scripts/`。Windows 测试工作流和 Issue、PR 模板位于 `.github/`。本地测试、截图规范与 PR 流程见 [贡献指南](CONTRIBUTING.md)。
