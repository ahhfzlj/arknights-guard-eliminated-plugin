# 本地 `maafw` SDK 接口实测核对记录

- **安装版本**：`maafw==5.16.1`（`MaaAgentBinary==1.0.1`），Python 3.12.10（`d:\pangguai\.venv`）
- **原生二进制目录**：
  - `maa/bin/`（含 `MaaFramework.dll`、`MaaToolkit.dll`、`MaaWin32ControlUnit.dll`、`MaaAdbControlUnit.dll`、`opencv_world4_maa.dll` 等 21 个文件及 `bin/plugins/`）
  - `maa/agent/`（含 `agent_server.py`、`__init__.py`）
  - `MaaAgentBinary/`（位于 `site-packages/MaaAgentBinary`，`AdbController` 默认 `AGENT_BINARY_PATH` 指向 `../MaaAgentBinary`）
  - `maa/__init__.py` 支持 `MAAFW_BINARY_PATH` 环境变量，默认读取 `Path(__file__).parent / "bin"` 并调用 `Library.open(path, agent_server=False)`。

## 核对的精确签名

### 1. `maa.toolkit.Toolkit`
- `Toolkit.init_option(user_path: Union[str, Path], default_config: Optional[dict[str, Any]] = None) -> bool`
- `Toolkit.find_desktop_windows() -> list[DesktopWindow]`
  - `DesktopWindow(hwnd: ctypes.c_void_p, class_name: str, window_name: str)`
- `Toolkit.find_adb_devices(specified_adb: Optional[Union[str, Path]] = None) -> list[AdbDevice]`
  - `AdbDevice(name: str, adb_path: Path, address: str, screencap_methods: int, input_methods: int, config: dict[str, Any])`

### 2. `maa.controller.Win32Controller`
```python
Win32Controller(
    hWnd: Union[ctypes.c_void_p, int, None],
    screencap_method: int = MaaWin32ScreencapMethodEnum.Background,
    mouse_method: int = MaaWin32InputMethodEnum.Seize,
    keyboard_method: int = MaaWin32InputMethodEnum.Seize,
)
```
- **只读必填**：显式传入 `mouse_method=MaaWin32InputMethodEnum.Null`、`keyboard_method=MaaWin32InputMethodEnum.Null`（值为 `0`）。
- **截图枚举 `MaaWin32ScreencapMethodEnum`**：
  - `FramePool = 2`
  - `DXGI_DesktopDup = 4`
  - `DXGI_DesktopDup_Window = 8`
  - `PrintWindow = 16`
  - `ScreenDC = 32`
  - `GDI = 1`
  - `Background = 18`（`FramePool | PrintWindow`）
  - `Foreground = 40`（`DXGI_DesktopDup_Window | ScreenDC`）

### 3. `maa.controller.AdbController`
```python
AdbController(
    adb_path: Union[str, Path],
    address: str,
    screencap_methods: int = MaaAdbScreencapMethodEnum.Default,
    input_methods: int = MaaAdbInputMethodEnum.Default,
    config: Optional[dict[str, Any]] = None,
    agent_path: Union[str, Path] = AGENT_BINARY_PATH,
)
```
- **只读必填**：显式传入 `input_methods=MaaAdbInputMethodEnum.Null`（值为 `0`）。
- **截图枚举 `MaaAdbScreencapMethodEnum`**：`Default`（除 lossy minicap 与 netcat 外全部可用方式，含 `EmulatorExtras`）。

### 4. 抓图与缓存图像格式
- `controller.post_connection().wait()` -> `Job`（`.succeeded` 判断是否连接成功）
- `controller.post_screencap().wait()` -> `JobWithResult[numpy.ndarray]`
- `controller.cached_image` -> `numpy.ndarray`，形状 `(height, width, channels)`，通道顺序为 **OpenCV BGR**（已在 `maa/buffer.py` `ImageBuffer.get()` 注释与实现确认）。
- `controller.post_inactive().wait()` -> 对 Win32 控制器取消置顶并恢复状态。
