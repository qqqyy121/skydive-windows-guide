# 按需启动与还原

先看[故障分流](README.md)。工具只适用于 Windows 商店包 `OpenAI.Codex_2p2nqsd0c76g0` 和已经可用、可信的本地 HTTP 代理。它不会安装代理、移动应用、结束进程或替换任务栏入口。

| 命令 | 做什么 | 会改用户环境变量吗 |
| --- | --- | --- |
| `check`（默认） | 输出进程数、别名、变量是否存在和 TCP 统计 | 不会 |
| `client` | 通过应用执行别名请求启动 ChatGPT，向新进程传入代理参数 | 不会 |
| `start` | 通过同一别名和 `--open-skydive` 请求打开 Skydive | 会，限于启动期间的两项变量 |

## 先看限制

- 请使用普通权限。不要与其他会自动切换代理变量的工具同时运行。组织管理的设备请先遵循组织网络策略。
- 只支持明确监听在 `127.0.0.1` 的 HTTP 或混合端口。纯 SOCKS、需要认证的端口和通配地址监听不适用。脚本能检查监听进程，无法判断代理是否可信或确认上游可用性。代理可以看到部分连接信息。
- `client` 和 `start` 向启动命令传入 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`、`NODE_USE_ENV_PROXY=1`，并在 `NO_PROXY` 中加入回环地址。已有进程不会因此自动更新。运行中的客户端及其子进程可能一直保留这些设置，直到完全退出。
- `start` 也会短暂写入 `HKEY_CURRENT_USER\Environment` 下的 `HTTP_PROXY` 和 `HTTPS_PROXY`。任意一项已存在（包括空值）就停止。**这段时间里，其他启动的程序也可能读取代理设置。** 请不要同时打开其他程序或编辑环境变量。需要严格隔离时只用 `check`。参见 [Microsoft 关于环境变量作用域的说明](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_environment_variables)。

## 1. 安装与检查

在 GitHub 点 **Code → Download ZIP**，解压后进入有 `skydive.py` 的目录，右键打开终端。使用 PowerShell 和 Python 3.10 或更高版本。验证环境为 Windows 11 x64、Python 3.14、psutil 7.2.2。已按首页创建虚拟环境可跳过前两行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$port = 7897
.\.venv\Scripts\python.exe skydive.py check --port $port
```

把 `7897` 换成你在代理客户端中核对过的 **HTTP 或混合端口**，后续在同一终端操作。看不到别名时，检查 Windows「应用执行别名」中应用对应的入口。已有代理变量、端口无人监听或检测不到商店应用时，请先排查原因，不要为运行工具删掉原有配置。

## 2. 启动

**普通聊天稳定时可以跳到第二步。** 原案例使用了带进程代理参数的 ChatGPT。若直接从普通客户端运行 `start` 没有效果，可在保存工作后从第一步重试。

1. 如需重开 ChatGPT，先保存任务，从托盘完全退出 Skydive 和 ChatGPT。运行下列命令，核对代理程序名称和端口，确认后输入 `YES`。等待 ChatGPT 窗口加载并确认普通聊天可用。

   ```powershell
   .\.venv\Scripts\python.exe skydive.py client --port $port
   ```

2. 保留一个 ChatGPT 主实例。若 Skydive 卡住，先从托盘单独退出它。若它正在执行任务，等任务结束。运行下列命令，核对提示后输入 `YES`，等脚本报告临时变量已清除。

   ```powershell
   .\.venv\Scripts\python.exe skydive.py start --port $port
   ```

3. 依次测试文字、语音“打开计算器”，中间关闭计算器。再运行 `check --port $port` 复核。空闲时连接数为零并不表示故障。客户端完全退出后，临时效果可能消失。

工具会等候由 ChatGPT 创建、存活至少 0.4 秒且带有 `codex.exe` 子进程的 Skydive。观察窗口约 4 秒。超时也会进入清理流程。如果应用更新改变了进程结构，工具可能报超时，先检查实际窗口，不要连续重试。

## 3. 中断或异常恢复

正常路径使用 `finally` 清理，另有独立进程在就绪约 6 秒后尝试兜底。清理只删除本次标记、仍与写入值和类型一致的项。检查和写入不是原子操作。强制关闭整个终端、系统断电或其他程序同时写入时，无法保证还原。

1. 等至少 6 秒，运行下面的只读检查。输出仅表示两项用户变量是否存在。

   ```powershell
   $key = Get-Item -LiteralPath 'HKCU:\Environment'
   'HTTP_PROXY','HTTPS_PROXY' | ForEach-Object {
       [PSCustomObject]@{ Name = $_; Present = $key.GetValueNames() -contains $_ }
   }
   ```

2. 如果运行前两项都不存在，运行后却有残留，打开开始菜单，搜索“编辑帐户的环境变量”。只在**用户变量**里核对。仅当确认是本次新增且仍等于 `http://127.0.0.1:你的端口` 时才删除对应条目。来源不明就保留，勿动系统变量。
3. 保存工作后，完全退出受影响的程序，再从平常的入口打开。要撤销 `client` 的进程代理设置，同样退出后正常重开即可。

## 开发验证

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

测试使用模拟注册表和模拟启动入口，不会关闭桌面客户端或写入真实用户变量。欢迎在 Issue 中补充经脱敏的版本号、报错和复现条件。
