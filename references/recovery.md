# 环境检查、版本和文件恢复

## 环境检查

在技能文件夹中运行 `python3 scripts/local_cleanup.py --version` 和 `python3 scripts/local_cleanup.py doctor`；Windows 用 `py -3`。`doctor` 不修改原数据、不请求读取 token、不调用认证 helper、不验证付费账号。

它分模块显示 Python 与技能版本、完整技能位置、必需文件、ZIP 文件摘要、真实终端是否可用、客户端路径范围、进程可见性、备份容量和浏览器盘点。认证环境只显示键名，其他 API/profile 凭据不自动删除。某项受阻不表示其他项已完成；浏览器/UI 及 Agent 权限仍需执行者在现场验证。

缺少 Python 时可从 [Python 官方下载页](https://www.python.org/downloads/) 手动安装 Python 3.10+。Mac 不修改系统 Python，Windows 无 `py` 时用实际安装的 `python`。脚本只有标准库依赖，不自动下载/执行安装器。无本机终端权限时报告限制，交给用户本机终端接续。

## 版本与更新

版本以 `--version` 输出及实际 `skill_directory` 为准。网页 README 更新不等于已安装技能更新。更新时先保存旧的完整技能文件夹，再替换为新的完整 ZIP 文件夹，按当前 Agent 的技能刷新/重启方式重新加载。

ZIP 提供 `.zip.sha256` 和内部文件清单；`doctor` 可发现文件缺失或版本混装。摘要可检测损坏/漂移，不能代替对发布者的信任。不要只替换 `SKILL.md` 或将其他来源的脚本混入技能。源码维护者发布前运行 `python3 scripts/package_skill.py --check`，CI 也会检查。

1.1.0 使用 v2 计划/回执。旧清理计划不能继续执行，必须重新审计并确认。旧 v1 回执仍可检查及单独删除其恢复批次，但不具备自动恢复所需的逐目标内容证据。

## 恢复预览

先正常退出 Claude 及相关 helper。保留原计划、清理回执和对应批次，不把它们上传到公开反馈中。

```bash
python3 scripts/local_cleanup.py restore \
  --plan /absolute/task/claude-cleanup-plan.json \
  --receipt /absolute/task/claude-cleanup-plan.receipt.json
```

Windows 用 `py -3` 和本机的绝对路径。此命令只读，展示复制还原的目标、配置、已恢复项、冲突及恢复编号。它验证当前用户、原计划、回执、批次 marker、允许路径和保存内容。

## 确认执行

确认预览后，在同一命令追加 `--execute`；真实终端要求 `RESTORE <restore_id>`。执行前再次核验计划和进程，逐项恢复并校验，另写恢复回执。

- 仅恢复本次移动的精确目标及本次改写的配置，不整块覆盖 `.claude`。
- 清理后原位置出现新内容，或者配置内容变了，整批自动恢复停止；先人工审阅冲突。没有强制覆盖开关。
- 原内容已经存在则跳过。副本仍保留，可以另行确认删除。
- 复制/文件锁/空间/回执写入失败时停止，显示已尝试与已完成项。部分恢复不会被称为自动回滚；不要盲目重试。
- 被删除的钥匙串条目没有自动备份，需重新登录。浏览器 UI 删除、CC Switch 额外清理、系统快照均不属于此文件恢复命令的覆盖范围。

旧批次按原回执的 source/destination 映射逐项检查：先正常退出相关应用，只还原确实移动的文件；配置先比较并仅还原获批变更。原位置有新资料时停止，不拿整份旧 `.claude` 覆盖新会话。无法确认内容完整性时保留批次并报告限制。
