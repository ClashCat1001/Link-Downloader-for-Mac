# Link Downloader for Mac

这是基于 Link Downloader 2.8.1 的 macOS 移植版。上游项目由 MoyerZhang-Claude 维护。[原仓库](https://github.com/MoyerZhang-Claude/link-downloader)

支持通过链接解析和下载视频、音频、图文、网盘分享、磁力链接和种子，以及 Telegram 文件。macOS 版优化了 HEVC MP4 和 M4A 的封装兼容性。

## 使用

当前打包版适用于 **Apple 芯片 Mac，macOS 15 或更新版本**。解压 `dist/LinkDownloader-2.8.1-macos-arm64.zip`，将 `LinkDownloader.app` 拖到「应用程序」。启动后粘贴链接，解析并选择要下载的内容。

- [新手帮助](使用文档/新手帮助.md)
- [功能说明](使用文档/功能说明.md)

## 从源码运行

配置依赖后运行 `./启动.command`。用 `./打包.command` 为本机架构生成 App 和 ZIP。[开发说明](使用文档/开发说明.md)

## 许可证

本项目沿用上游的 [GNU GPL v3](LICENSE)。
