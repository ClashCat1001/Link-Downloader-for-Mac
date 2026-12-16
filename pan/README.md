# macOS 网盘引擎 pan-engine

`pan-engine` 是由 macOS 应用启动的 Go 后台进程，负责网盘分享、磁力与种子、Telegram 下载和文件校验。引擎源自 [PanDL 网盘下载器](https://github.com/MoyerZhang-Claude/cloud-drive-link-parsing)。

- `cmd/pan-engine/` 实现界面桥接。请求、回复和事件通过标准输入输出传输，每行一个 JSON 对象。
- `internal/` 包含链接识别、平台会话、下载队列、多连接下载、断点续传和校验。
- `cmd/` 下的命令行工具可用于开发诊断。

在项目根目录运行 `./编译网盘引擎.command`，使用 Go 1.27 或更新版本编译本机架构的引擎。生成的文件位于 `pan/bin/pan-engine`。

在 `pan/` 下运行回归测试。

```sh
go test -tags nowebtorrent,purego_utp ./...
```

默认引擎数据目录为 `~/Library/Application Support/VideoDownloader/pan`。应用使用 macOS 钥匙串中的密钥派生引擎专用密钥，启动时由 `PAN_ENGINE_KEY` 传入，用于加密本地账号数据。
