# 客户端审计与保护范围

## 平台入口

Python 3.10+ 标准库，支持 macOS 与原生 Windows 的当前用户数据。`local_cleanup.py` 自动分派后端；以下目标说明主要针对 macOS，Windows 的路径、MSIX 分支、ACL、凭据和恢复机制见 [windows.md](windows.md)。执行者须有文件和终端权限；操作用户目录、钥匙串或 Windows PowerShell 时，按 AI 工具本身的审批机制授权。脚本不安装依赖、不需要读管理员密码。

先读取 `local_cleanup.py --help`，以随附版本实际参数为准。遇到应用新版本改变路径，先核实应用归属，补充精确计划，不能扩展成任意文件匹配删除。

## 目标类别

1. **再生缓存与日志**：`.claude/cache`、统计/用量/遥测缓存，以及明确属于 Claude 的 macOS Caches、Logs、DiagnosticReports 和 CrashReporter 项。删除遥测文件不等于修改遥测开关。
2. **Desktop 网站存储**：`--desktop` 仅选择已知数据根中的 Network、Cookies、Local Storage、Session Storage、IndexedDB、Service Worker、WebStorage 等允许项；保留 MCP、会话、附件、VM 和未知目录。`--desktop --desktop-full-reset` 才选择旧版的整个 Application Support、HTTPStorages、WebKit、Preferences、ByHost 和 Saved Application State；该选项可能移除 MCP/Cowork/附件/VM，必须另列数据损失确认。
3. **账号缓存**：`.claude.json` 已知顶层账号元信息/功能缓存键。只删除随附脚本允许的键，不根据字段名模糊搜索删除整个 JSON。同步内部 `.claude.json.backup.*` 的同类键，防止旧配置被恢复。
4. **钥匙串**：只查并删除 service `Claude Code-credentials`。用不带 `-g` 的 `security find-generic-password -s ...` 检测存在性，不提取秘密。删除后 CLI 需要重新认证；该凭据没有自动备份。
5. **文件回退凭据**：`--credentials` 仅删除默认 `~/.claude/.credentials.json` 中已识别的 `claudeAiOauth`，保留其他字段。macOS 钥匙串不可用时可能写入此文件。发现自定义 `CLAUDE_CONFIG_DIR` 停止默认路径写入，另审该账号目录及对应钥匙串 service，不猜测/广删钥匙串。
6. **可选应用移除**：只涉及明确路径 `/Applications/Claude.app` 或 `~/Applications/Claude.app`；不批量删除 Anthropic 或 Node 的程序。
7. **可选本地 ID**：仅 `.claude.json` 的 `userID`、`machineID` 和相同内部备份；保留其他字段，不修改系统硬件 ID。默认保留 ID。

## 保护范围

不移动整个 `.claude`，不删除 `projects`、`sessions`、`history.jsonl`、`file-history`、`plans`、`debug`、`skills`、`plugins`、`hooks`、`commands`、`agents`、`scripts`、`mcp-servers`、`CLAUDE.md`、项目仓库或其他 AI 工具资料。

保留 `settings.json`、`settings.local.json` 和 shell 配置。只读盘点若发现 `ANTHROPIC_AUTH_TOKEN`、`ANTHROPIC_API_KEY`、`CLAUDE_CODE_OAUTH_TOKEN`，报告键名和位置、不报告值。它们可能是第三方 API 配置，不要把所有 Claude 环境变量都当作旧账号登录 token。

用户明确要求清除这些具体认证项时，另提交结构化修改计划：保留其他 env、权限、hooks、MCP、插件、模型和遥测键；先备份并只删获批字段。不要删除整个 `.zshrc`、`.bash_profile` 或设置文件。本脚本不自动修改这些文件。

## 备份、移动与部分失败

- 审计展示备份逻辑字节、选定移动空间上界和可用空间，执行前再次检查；不是空间预留。stderr 给出阶段进度。
- 先完整备份原 `.claude`（若存在）与 `.claude.json`，逐文件内容校验；符号链接只备份链接本身，不跟随去复制外部目录。
- 限制恢复目录权限。凭据/会话备份可能包含敏感资料，不写入公开仓库、不作为共享技能内容、不上传云盘。
- Desktop 大文件直接移至专属废纸篓批次；该批次是它们的恢复位置。不要在备份失败时继续删除。
- 拒绝删除目标或父级路径的符号链接；保护路径重叠、计划被更改或新增目标需要重审。
- 任何步骤失败都尽量保存 receipt；保存失败也显示最新动作及恢复位置。新 v2 批次可用 `restore` 先预览再确认复制还原，冲突时停止；不整块覆盖 `.claude`。详见 [恢复参考](recovery.md)。
- receipt 的 `recoverable` 表示文件恢复批次仍存在，不表示被删除的钥匙串凭据也能恢复。

## Windows / Linux / WSL

原生 Windows 已有独立后端 `scripts/windows_cleanup.py`，由统一入口自动调用，流程见 [Windows 参考](windows.md)。它不调用 macOS `security`、不扫描其他系统用户、不整删 AppData，也不修改注册表或 Windows 凭据管理器。两平台均提供隔离测试，Windows 原生 ACL 和 NTFS junction 检查由 Windows CI 运行；这不等于验证过每个 Claude 版本。

Linux/WSL 尚无客户端写入后端。不要从 Windows 清理脚本进入 WSL 挂载目录；未知 Desktop 路径跳过并报告。可使用浏览器原生设置和受支持的卸载/退出登录功能，但不能假称全面清理成功。
