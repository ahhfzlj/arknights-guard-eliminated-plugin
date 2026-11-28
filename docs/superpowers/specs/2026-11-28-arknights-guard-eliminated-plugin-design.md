# 《明日方舟》“卫戍协议”队友淘汰娱乐插件 — 设计文档

## 1. 目标、非目标与安全底线
- **目标**：Windows 平台纯外置、只读的“卫戍协议”队友淘汰检测与高潮音频触发插件，支持 PC 窗口 / 模拟器后台一键切换、短边 720p 归一化、方案 A 掩码多目标识别、`pygame.mixer` 高潮空降播放、`PySide6` 深色高 DPI 调试界面，以及离线集成 `maafw` DLL 的 PyInstaller 打包。
- **非目标**：不支持 macOS/Linux；不做干员名 OCR 或语音播报；不做任何游戏自动操作。
- **反目标（红线）**：
  - 严禁内存读取、DLL 注入、任何系统 Hook（包括 `WH_KEYBOARD_LL` 底层键盘钩子）及键鼠/触控模拟。
  - 源码中严禁调用 `post_click`、`post_swipe`、`post_touch`、`post_key` 等任何 `maafw` 输入接口。
  - 绝不在多人同时淘汰时音频重叠鬼畜，绝不在 UI 线程执行抓图/识别阻塞界面。
  - 打包产物离线自带 `maafw` 全部原生 DLL，运行时不要求用户下载 Python 或 `maafw`。

## 2. 选定方案
- **架构与打包**：**方案 1**（模块化 Python + PyInstaller `--onedir` 绿色便携目录为主，附带 `--onefile` 单文件 `.spec` 配置），打包时显式收集 `maa/bin`（及 `maa/agent`）并排除对 MAA DLL 的 UPX 压缩，保证启动速度与 DLL 加载稳定性。
- **图标识别**：**方案 A**（基于用户上传的参考图离线提取左列白色 `××o` 图标的 4 通道 RGBA 掩码默认模板，忽略透出的不同干员头像背景，并结合白色色度纯度校验彻底排除右列红色图标，防止重复计数）。

## 3. 模块架构与目录结构
```text
d:\pangguai\
├── main.py                              # 开启 DPI 感知 -> 启动 PySide6 主窗口
├── requirements.txt                     # maafw, opencv-python, numpy, PySide6, pygame, pyinstaller, pytest
├── config.json                          # 运行时自动生成（位于程序同级目录，绿色便携）
├── assets/templates/
│   └── eliminated_white_default.png     # 从参考截图提取的内置 4 通道白色掩码模板
├── src/
│   ├── paths.py                         # 源码/PyInstaller 冻结模式统一路径解析
│   ├── config/manager.py                # config.json 读写与 Profile/全局配置模型
│   ├── capture/
│   │   ├── backend.py                   # maafw 纯只读封装（Win32Controller + AdbController，禁用所有输入）
│   │   ├── normalizer.py                # 短边 720px 等比缩放 + ROI 相对坐标裁剪
│   │   └── worker.py                    # 独立后台线程（2~4 FPS 限速），通过信号推送给 UI
│   ├── vision/
│   │   ├── template_extractor.py        # 从参考图/当前帧提取带透明掩码的白色 ××o 模板
│   │   ├── detector.py                  # 多模板 + 多尺度掩码匹配 + 白色纯度排红 + NMS 去重
│   │   └── state_machine.py             # N 帧防抖、高水位新增触发/单局仅一次、5 秒归零自动重置
│   ├── audio/player.py                  # pygame.mixer 播放（精准起播、定时淡出、打断/忽略、音量试听）
│   └── ui/
│       ├── hotkey.py                    # Windows RegisterHotKey(F9) + QAbstractNativeEventFilter（零 Hook）
│       ├── roi_dialog.py                # 720p 归一化画面可视化 ROI 框选 & 一键截取自定义模板弹窗
│       ├── main_window.py               # 深色主题主界面 + 顶部模式/设备/预设栏 + 实时绿框调试区
│       └── theme.py                     # 深色 QSS 样式表
├── packaging/
│   ├── build_onedir.spec                # 默认绿色便携文件夹打包配置
│   └── build_onefile.spec               # 可选单文件打包配置
├── tests/
│   ├── fixtures/eliminated_ref.jpg      # 参考截图，用于回归验证“4 白 0 红”
│   └── test_*.py                        # 安全 AST 扫描、归一化、模板识别、NMS、状态机、音频、配置测试
└── README.md                            # 启动步骤、PC/模拟器首次校准指南、PyInstaller 打包命令
```

## 4. 关键模块行为规格
1. **`maafw` 实测核对与只读门禁**：
   - 安装最新 `maafw` 后先执行本地 API 自省脚本，核对 `Toolkit.find_desktop_windows()`、`Toolkit.find_adb_devices()`、`Win32Controller`、`AdbController`、截图枚举（优先 `FramePool` / `DXGI_DesktopDup`）、输入禁用枚举与 `cached_image` 格式，再写入 `backend.py`。
   - 新增自动化 AST 静态扫描测试，禁止 `src/` 内出现任何 `post_click`/`post_swipe`/`post_touch`/`post_key`/`SetWindowsHookEx`/`ReadProcessMemory`/`SendInput`/`keyboard`/`pynput`。
2. **检测与防误报管线**：
   - 归一化：`scale = 720.0 / min(H, W)` 等比缩放，ROI 以 `[x_rel, y_rel, w_rel, h_rel]` 存储。
   - 匹配：内置默认模板启用多尺度搜索 + 白色像素纯度过滤（拒绝右列红图标）；用户自行追加的外部模板可独立勾选是否启用、是否开启白色过滤（以兼容不同 UI 主题），且内置模板也可禁用。
   - 去重与防抖：多模板/多尺度候选框统一做 NMS（IoU 0.35）；连续 N 帧（默认 3）数量一致才更新 `confirmed_count`。
3. **触发状态机**：
   - **新增即触发（默认）**：维护本局历史最大值 `session_max_count`，仅当 `confirmed_count > session_max_count` 时触发一次播放并刷新最大值（短暂遮挡导致 `2 -> 1 -> 2` 不会误重播；同时多人淘汰 `0 -> 2` 合并为一次播放）。
   - **单局仅播一次**：`confirmed_count >= 1` 触发一次后锁定，直至重置。
   - **自动/手动重置**：连续 5 秒 `eliminated_count == 0` 自动归零重置；点击重置按钮或按全局 `F9` 立即清零本局状态（并停止当前音频）。
4. **音频播放（`pygame.mixer`）**：
   - 支持 `.mp3` / `.wav`；对 `.wav` 使用标准库 `wave` 按起始秒数做内存精准切片，弥补部分 SDL_mixer 构建不支持 `.wav` `start=` 跳转的问题；对 `.mp3` 使用 `music.play(start=start_sec)`。
   - 每次播放分配递增代次 ID，到达 `duration_sec - fadeout_sec` 时执行淡出，避免被打断的旧定时任务误杀新音频。
5. **配置归属（`config.json`）**：
   - **按 Profile 独立保存**（默认内置 `PC 端`、`模拟器端`）：连接模式（Win32/ADB）、目标窗口/设备名、Win32 截图方式、ROI 相对坐标、匹配阈值。
   - **全局共享**：音频配置（路径、起始秒、持续时长、淡出、音量、打断/忽略策略）、触发与防抖参数（触发模式、防抖帧数、自动重置秒数、采集 FPS）、模板列表。
