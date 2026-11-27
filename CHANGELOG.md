# 更新记录

## 1.1.0 — 2026-10-10

- Mac 的普通 Desktop 清理改为精确缓存/网站存储，保留 MCP、会话、附件、VM 和未知资料；整目录重置另用 `--desktop-full-reset`。
- Mac 新增 `--credentials` 处理默认目录的 OAuth 文件回退；两平台发现自定义 Claude 配置时停止默认路径写入。
- 补齐 Mac 回执写入失败时的部分完成报告；新增备份容量预检和阶段进度。
- 新增 `doctor` 环境检查与 `restore` 冲突预览/确认恢复；保持原恢复副本。
- Windows 新增 `--cli-only`，CLI 计划不依赖 Desktop/MSIX 盘点。
- 浏览器损坏元数据回退到实际配置，补 Chrome 发布通道和显式 Chromium 数据根参数。
- 发布包加入文件摘要清单，CI 验证 ZIP 与源码一致；补许可、支持范围和反馈模板。
- 清理计划/回执升级至 v2。旧计划需重新审计；旧回执仍可单独清除批次，自动恢复仅支持新证据格式。

测试使用隔离夹具及 Windows 原生 ACL/junction，不代表验证了所有 Claude Desktop 版本。浏览器删除需要原生 UI 权限，Linux/WSL 暂无客户端写入后端。
