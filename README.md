# Windows 上的 Skydive 打不开，或一直卡在 Starting voice

适用于 Windows 商店版 ChatGPT / Codex（应用包 `OpenAI.Codex`）。这是一份社区排障记录，附可选的 Python 工具。**先看报错发生在哪一步。** 如果悬浮框已经能打开，直接看第二节。

| 你看到的现象 | 先做什么 | 怎样算这一步通过 |
| --- | --- | --- |
| 点击后弹出“未能打开 Skydive / Unexpected Skydive process.” | [检查商店应用实际装在哪个盘](#path) | 从客户端点击后能稳定打开悬浮框 |
| 悬浮框能打开，打字一直转圈，语音停在 `Starting voice...` | [检查 Skydive 自己的连接](#network) | 文字、语音各自完成一次任务 |
| 文字正常，只有语音失败 | 检查 Windows 麦克风权限、输入设备和[实时语音网络要求](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps) | 能单独完成语音任务 |

<a id="path"></a>

## 1. 看到 Unexpected Skydive process

先保存工作，检查 Microsoft Store 是否有应用更新。更新后仍报错，再在 **Windows PowerShell** 运行以下只读命令。无需管理员权限。

```powershell
$pkg = Get-AppxPackage -Name OpenAI.Codex
if ($pkg) {
    $pkg | Format-List Name, Version, Status, InstallLocation
    Get-Item -LiteralPath $pkg.InstallLocation | Format-List LinkType, Target
} else {
    Write-Output 'OpenAI.Codex not found'
}
```

重点看 `Target`。案例中，`InstallLocation` 以 `C:\Program Files\WindowsApps` 开头，但 `LinkType` 是 `Junction`，目标实际在 `D:\WindowsApps`。只看第一行路径会漏掉这个情况。

**如果应用实际在非系统盘，且系统盘空间足够**，可以试试 Windows 自带的移动功能。

1. 备份重要工作，完全退出 ChatGPT 和 Skydive，包括系统托盘中的实例。
2. 打开「设置 → 应用 → 已安装的应用」，找到 ChatGPT，点右侧「… → 移动」，选择系统盘（案例中为 C 盘）。
3. 等移动完成，再运行上面的命令，确认应用位置。用开始菜单打开 ChatGPT，点击 Skydive。

如果已在系统盘、查不到包、拒绝访问或没有“移动”按钮，到这里就停下。不要接管 `WindowsApps` 权限、手动剪切应用文件、移动项目和 `CODEX_HOME`，也不要为了这一步重置客户端。

本例迁移后能打开悬浮框。路径联接可能与报错有关，我们没有验证客户端内部怎样校验进程。其他用户也记录过[相似的安装位置问题（openai/codex #69290）](https://github.com/openai/codex/issues/69290)。

<a id="network"></a>

## 2. 能打开，但文字和语音都没有响应

先看 [OpenAI 服务状态](https://status.openai.com/)，再确认普通对话是否稳定。如果普通对话也在重连，先排查网络是否允许 WebSocket 长连接。可参考 [OpenAI 网络建议](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps)。

在 Skydive 里输入一次“打开计算器”。等待时在 PowerShell 运行下面的命令，隔几秒再看一次。它只统计 `Skydive.exe` 的 TCP 连接，不输出远端地址。

```powershell
Get-Process -Name Skydive -ErrorAction SilentlyContinue | ForEach-Object {
    Get-NetTCPConnection -OwningProcess $_.Id -ErrorAction SilentlyContinue |
        Group-Object State, RemotePort | Select-Object Name, Count
}
```

- 一直看到 `SynSent, 443` 表示有 TCP 握手尚未完成。单次快照、空结果或一次短暂握手都不足以判断原因。
- 在本来就依赖本地 HTTP 代理的网络里，可以同时检查代理客户端的连接记录。普通聊天可用、`codex.exe` 辅助进程连上代理，都不能证明 `Skydive.exe` 本身已经连上。
- 如果没有使用本地代理，跳过下面的启动工具。检查防火墙或组织网络策略，必要时联系网络管理员。不要把陌生地址设为代理。

### 本例怎么恢复的

Windows 11，首次启动报错时的商店包为 `26.1215.4371.0`，后续网络测试时为 `26.1215.5372.0`。本机已有可用的本地 HTTP 代理，TUN 关闭。

先让 ChatGPT 通过已有代理稳定联网，再单独退出卡住的 Skydive。启动 Skydive 时短暂写入当前用户的 `HTTP_PROXY` 和 `HTTPS_PROXY`，并给启动命令传入进程代理变量。等常驻的 `Skydive.exe` 和它的 `codex.exe` 子进程出现，随即撤销临时用户变量。

| 尝试 | 在什么时候还原 | 观察结果 |
| --- | --- | --- |
| 第一次 | 看到首个进程，约 0.39 秒 | 短暂出现的启动进程很快退出，任务仍卡住 |
| 第二次 | 确认常驻进程和子进程，约 1.10 秒 | 主进程连到本地代理，文字和语音各打开了一次计算器 |

这两个时间只描述本机记录。**不要把 1.10 秒当成通用等待时间。** 成功时仍观察到部分直连尝试，偶尔有 `Slow connection` 提示。这里没有证明所有流量都经过代理，也没有单独验证哪个变量起决定作用。另见[社区代理问题报告（openai/codex #69450）](https://github.com/openai/codex/issues/69450)。

## 3. 可选工具

[按需启动与还原说明](USAGE.md)包含安装、只读检查、启动步骤和异常恢复。已有 Git 和 Python 的用户可在普通 PowerShell 中运行以下命令做只读检查。

```powershell
git clone https://github.com/qqqyy121/skydive-windows-guide.git
cd skydive-windows-guide
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe skydive.py check
```

`check` 不修改配置。`start` 会在确认后临时写入两个**用户级**环境变量，期间其他程序也可能读到它们。需要严格隔离或已有自动代理工具的用户请勿运行 `start`。

**验证范围**　上表来自本机原始脚本。仓库中的独立版已做只读检查和模拟测试，尚未用它重新做完整的冷启动和语音测试。应用更新可能改变启动别名、参数或进程关系。

## 4. 验收与反馈

先关掉计算器，用文字发送“打开计算器”。看到窗口后关掉，再用 **Skydive 自己的麦克风**说一次“打开计算器”。两次分别记录结果。悬浮框出现、普通聊天恢复、代理有连接都只能说明其中一步通过。

[提交问题](https://github.com/qqqyy121/skydive-windows-guide/issues)时请注明 Windows 和应用包版本、安装盘、具体报错、是否使用本地代理，以及文字和语音各自的结果。请勿上传原始日志、聊天截图、账号凭据、代理配置或本机完整路径。

本项目与 OpenAI 无隶属关系，不包含客户端程序、账号数据或第三方代理软件。[MIT 许可证](LICENSE)适用于本仓库的代码和文档。
