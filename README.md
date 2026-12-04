# NikkeAPS

《胜利女神：新的希望》Windows PC 中文客户端装备词条采集工具。读取指定结构的 Excel 角色名单，从大厅进入角色列表，自动读取四件装备，保存为新的工作簿。

桌面版使用 PySide6，界面跟随 Windows 浅色或深色设置。首页可以进入练度提取并查看最近结果，「我的 NIKKE」可以按批次查看角色预览卡以及四个装备部位的已确认词条。每角色 2 秒目标尚未达成。

## 便携版与源码安装

使用便携版时，完整解压 Windows x64 ZIP，双击目录里的 `NikkeAPS.exe`。默认模板、日志、运行结果和本机配置位于应用目录，请将其解压到有写入权限的位置。首次 OCR 初始化可能需要联网。使用源码开发时按下面步骤安装。

### 源码首次安装

1. 准备 64 位 Python 3.12 或 3.11。`setup.cmd` 会检测现有项目环境、`py` 启动器、PATH 和常见安装目录，不强制要求存在 `py` 命令。
2. 完整下载并解压本项目，双击 `setup.cmd`，等待出现 `Setup completed`。
3. 安装脚本会创建 `.venv`，以可编辑方式安装 `src/nikkeaps` 及 `requirements.txt` 声明的依赖，并从 `启动设置示例.json` 生成本机的 `启动设置.json`。已有配置会保留。
4. 项目根目录已附带`练度模板.xlsx`，默认配置直接使用这个相对路径，无需修改表格位置。也可以自行指定同结构模板。仓库不包含采集结果、个人配置、截图缓存或模型。

安装与首次 OCR 初始化可能需要联网下载依赖和模型。之后截图识别在本地进行。

如果没有可用的Python，需要先安装Python；WindowsApps中的商店占位入口不算已安装。安装错误详情保存在`setup-install.log`。自定义解释器位置和检测命令：

```powershell
setup.cmd --check-python
setup.cmd "C:\path\to\python.exe"
```

也可通过`NIKKE_PYTHON`环境变量指定解释器。安装脚本只在本项目`.venv`中安装依赖，并保留已有`启动设置.json`。

## 配置

使用记事本编辑 `启动设置.json`，例如：

```json
{
  "原始表格": "练度模板.xlsx",
  "保存目录": "runs",
  "只采集角色": ["爱丽丝"]
}
```

相对路径从项目目录解析。默认的`练度模板.xlsx`就是仓库根目录附带的表格，与从哪个文件夹启动无关；也可以使用 `D:/资料/练度模板.xlsx` 等完整路径。首次建议只测试一位已拥有的角色，确认四件装备正确后将角色列表改为 `[]`，读取模板内全部角色。

模板需要保留角色块、九类词条、数值下拉及公式。装备词条输入区应为空；已有值与本次结果冲突时，默认停止写入。角色名称需与游戏一致，例如 `QUEEN（真）`、`雪子`。

## 启动

1. 源码目录双击 `start-nikkeaps.vbs`，便携版双击 `NikkeAPS.exe`，打开首页。
2. 游戏完成加载后停在大厅，关闭遮挡页面的弹窗。若游戏以管理员身份运行，桌面版 EXE 也需由用户以管理员身份启动。源码版可在同等权限的终端运行 `.\.venv\Scripts\pythonw.exe -m nikkeaps`。
3. 进入「练度提取」，选择模板、输出目录和角色范围。可先点「启动预检」检查游戏窗口和截图，再点「开始提取」。
4. 采集期间保持游戏在前台，避免操作鼠标键盘或切换窗口。按 Esc 或将鼠标移到屏幕左上角可停止。
5. 提取结束后，「我的 NIKKE」会自动载入本次已采集的结果，并选中本次批次。也可点「浏览我的 NIKKE」直接进入。从左侧搜索角色可查看预览卡和装备词条，也可在顶部切换历史批次或打开导出的 Excel。游戏中断后，已经保存的部分也可查看。
6. 左侧播放本地 Spine 4.0 / 4.1 动画。角色预览默认选「站立」，可切换到「战斗」。有站立资源时，可以选择「装扮」。同一装扮有多份资源时出现「版本」，默认优先使用标准来源，并分别记住各个装扮所选的版本。「立绘」菜单也可以手动关联对应姿态的素材。缺少站立素材时显示静态封面或占位。
7. 装备卡片从本地图标库自动匹配装备图片，并显示装备图块上识别出的等级。「图标…」可手动校正或恢复自动匹配。点击图标可打开该装备的原始截图。等级无法确认时显示「等级未识别」。
8. 角色卡将全身立绘、技能和装备词条放在同一屏。技能等级来自游戏技能页的两帧确认，技能图标来自本地已核验的角色对应表。收藏品名称、稀有度和阶段来自对应角色的收藏品详情页。历史批次缺少角色养成记录时，显示空缺值。

`start-oneclick.vbs`、`start-oneclick.cmd` 和原命令行参数仍可用于诊断。

## 结果

默认结果路径：`runs/时间/NIKKE练度统计-自动采集.xlsx`。原始表格保留，每完成一位角色会保存已完成部分。

- `records.json`：已确认的装备记录。
- `完成情况.json`：完成、未完成和待核对角色。
- 角色子目录：装备截图及识别证据。
- `logs/启动状态.json`、`logs/启动-时间.log`：启动状态和异常信息。

运行数据、模型、个人配置和其他 Excel 文件已加入 `.gitignore`，仅项目根目录的`练度模板.xlsx`作为通用输入模板纳入版本控制。

## 流程及范围

本地 RapidOCR + ONNX Runtime 读取文字，OpenCV 定位与核对装备界面；两帧结果一致、置信度和模板数值校验通过后才接受。支持已验证布局中的改造装备、普通 T9 及明确未穿戴的部位。未知状态会停止或列入待核对，不将识别失败作为零值。

只通过桌面截图和鼠标操作采集，不读取游戏进程内存，不执行升级、洗词条、穿戴或购买。

历史同机测试：30 位名单中完成 24 位、96 件装备，逐人搜索整批约 221 秒；实验列表优先路线约 198 秒，两轮相同角色结果一致。这些数字不是其他电脑的性能保证，也不证明所有游戏界面和装备状态均支持。角色别名修正后仍需再次实测。

实验性列表优先路线使用本机先前成功读取后建立的头像与战力缓存，仅用于定位；词条每次重新截图读取。默认入口仍为逐人搜索。

## 检查与测试

以下命令在项目目录执行：

```powershell
# 仅检查启动、权限、窗口和截图，不采集、不写表
.\.venv\Scripts\python.exe oneclick.py --check-startup

# 测试；使用项目内附带模板运行全部工作簿集成测试
.\.venv\Scripts\python.exe -m unittest discover -v

# 使用自己的模板运行集成测试（模板不会被覆盖）
$env:NIKKE_WORKBOOK = "D:/资料/练度模板.xlsx"
.\.venv\Scripts\python.exe -m unittest discover -v
```

直接运行 CLI 时可用 `--workbook`、`--out`、`--targets` 指定输入、输出和角色。旧的 `start-single.cmd`、`start-batch.cmd` 是调试入口，日常从大厅启动请使用 `start-oneclick`。

完整人工安装步骤见 [首次使用说明.txt](docs/首次使用说明.txt)。

## 项目结构

```text
NikkeAPS/
├── pyproject.toml
├── src/nikkeaps/
│   ├── ui/              # Qt 页面和主题
│   ├── extraction/      # 采集、OCR 和 Excel 导出
│   ├── media/           # Spine、立绘和装备图库
│   └── resources/ocr/   # 随应用分发的 OCR 模板
├── tests/               # 词条解析、工作簿、角色列表和窗口测试
├── scripts/             # 安装、构建和诊断工具
├── docs/                # 首次使用说明
└── outputs/             # 本机素材与构建产物
```

源码版和便携版都从各自的应用目录定位 `练度模板.xlsx`、配置、`runs/` 和 `logs/`。根目录保留现有的 Windows 启动入口。只更新源码的开发环境可运行 `.\.venv\Scripts\python.exe -m pip install -e .` 注册包。

## 本地 Spine 预览

站立资源从 `outputs/game_assets/<批次>/11_角色待机与皮肤` 读取，索引来自同批次的 `10_角色与Spine名称对应`。战斗资源可放在 `06_Spine`。将 Esoteric Software 的对应版本 Web Player 文件 `spine-player.js` 和 `spine-player.css` 放入 `outputs/spine-runtime/4.1` 或 `outputs/spine-runtime/4.0`，也可在应用的「立绘 → 选择本地 Spine 播放器」中选目录。便携版可在程序所在目录保留同样的 `outputs` 目录结构，也支持手动关联单个素材目录。

装备图库直接读取 `outputs/game_assets/<批次>/07_装备图标/装备图标_72张.zip`。本地构建便携包时，如果该压缩包存在，就会将它复制到 EXE 旁。历史批次可以从原装备面板截图匹配图标。历史截图的等级可用 `scripts/validate_saved_run.py <批次目录> --save-equipment-levels` 补充。

## 构建与发布

在 Windows x64 的 PowerShell 7 中，从项目根目录运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\build-portable.ps1
```

构建输出为 `outputs/portable/NikkeAPS-Windows-x64.zip`，构建脚本会输出 SHA-256。功能开发在 `dev` 提交和同步，验收后再通过 PR 合入发布分支 `main`。GitHub Release 承载便携 ZIP。
