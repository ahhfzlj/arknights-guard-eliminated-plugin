# 《明日方舟》“卫戍协议”队友淘汰娱乐插件 — 实现计划

> 严格遵守 TDD（先写失败测试 -> 验证失败 -> 最少代码通过 -> 验证全量通过）与完成前实测验证（Verification Before Completion）。

## 全局约束
- 平台：Windows 桌面端，Python 3.12（`d:\pangguai\.venv`）。
- 安全红线（绝对只读）：严禁读取游戏内存、DLL 注入、任何系统 Hook（`F9` 全局热键必须使用 `user32.RegisterHotKey` + `QAbstractNativeEventFilter`）、严禁调用 `maafw` 任何输入控制接口（`post_click`/`post_swipe`/`post_touch`/`post_key`/`post_input_text`/`post_press_key`/`post_touch_down`/`post_touch_move`/`post_touch_up`）。`Win32Controller` 与 `AdbController` 初始化时显式禁用输入方式。
- 核心依赖：`maafw`、`opencv-python`、`numpy`、`PySide6`、`pygame`、`pyinstaller`、`pytest`。
- 识别策略：方案 A — 基于用户参考截图提取左列白色 `××o` 图标的 4 通道 BGRA 掩码模板，结合多尺度匹配 + 白色色度纯度校验彻底排除右列红色图标 + NMS 去重。
- 打包策略：方案 1 — PyInstaller `--onedir` 绿色便携包为主（集成 `maa` 原生 DLL 离线运行），同时提供 `--onefile` 配置。

## 审查重点
1. **ROI 跨过右列红图标导致重复计数**：在 `tests/fixtures/eliminated_ref.jpg` 整图及 720p 模拟缩放图上精确检出 `count == 4` 且全部位于左列；纯右列裁剪图检出 `count == 0`。
2. **极端帧尺寸 / 无效 ROI / 模板大于 ROI**：安全降级返回空结果，不抛 `cv2.error`。
3. **`.wav` 起始偏移跳转与连续重触发淡出竞态**：`wave` 切片 + 递增代次 ID 防误杀。
4. **纯只读安全门禁**：AST 静态扫描 `src/` 与 `main.py` 强制禁止输入/Hook/内存 API。
5. **PyInstaller 离线集成验证**：冻结产物 `--self-check` 实测加载 `MaaFramework.dll`、默认模板与 `pygame.mixer` 并退出码 0。

## 任务列表
- [x] 任务 0：归档设计文档、计划文档与参考测试截图 `tests/fixtures/eliminated_ref.jpg`
- [x] 任务 1：安装 Python 3.12、构建 `.venv` 并实测核对最新版 `maafw` API
- [x] 任务 2：路径解析（`src/paths.py`）与配置/预设管理（`src/config/manager.py`）
- [x] 任务 3：短边 720p 归一化与 ROI 裁剪（`src/capture/normalizer.py`）
- [x] 任务 4：默认掩码模板提取与多目标检测（`src/vision/template_extractor.py`、`src/vision/detector.py`）
- [x] 任务 5：防抖与触发状态机（`src/vision/state_machine.py`）
- [x] 任务 6：音频播放模块（`src/audio/player.py`）
- [x] 任务 7：纯只读 `maafw` 采集后端（`src/capture/backend.py`）、后台线程（`src/capture/worker.py`）与静态安全门禁
- [x] 任务 8：PySide6 深色 GUI、高 DPI 感知、可视化 ROI/模板框选与零 Hook `F9` 热键
- [x] 任务 9：PyInstaller 打包配置、实测打包验证与 `README.md`
