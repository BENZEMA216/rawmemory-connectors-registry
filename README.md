# Raw Memory Community Connectors Registry

> **独立社区声明**：本仓库是由社区独立维护的 [Raw Memory](https://github.com/rawmemory/context-instrumentality-project) 连接器插件索引目录（参考 Magpie / Obsidian 社区插件模式），**与 Raw Memory 主项目仓库物理隔离，亦与清单中任何第三方软件厂商无官方关联**。所有插件由各自独立作者托管并在用户本机按需安装运行。

---

## 一、用户如何使用（一键订阅安装）

1. 打开 **Raw Memory** 客户端（或访问 `http://127.0.0.1:8765/`）；
2. 在左侧栏进入 **`连接器`** → 切换到 **`安装插件（使用方法）`**；
3. 在「社区插件目录」输入框粘贴以下订阅链接并点击 **「订阅目录」**：

```text
https://raw.githubusercontent.com/BENZEMA216/rawmemory-connectors-registry/main/registry.json
```

4. 订阅成功后，即可直接浏览社区连接器清单（含版本号、免责声明与 SHA-256），点击 **「一键安装」**。

---

## 二、开发者如何提交 / 上架自己的插件（PR 流程）

1. 在 Raw Memory 客户端进入 **`连接器 → 开发与上传插件`**（完整规范见主仓 `docs/PLUGIN_SDK.md`）：
   - 生成插件脚手架、完成开发并点击 **「校验清单」**；
   - 点击 **「打包 .rmplugin」**，得到 `<id>-v<version>.rmplugin` 与自动计算好 `sha256` 的 `dist/registry-entry.json`。
2. 在你**自己的独立 GitHub 仓库**创建 Release 并上传 `<id>-v<version>.rmplugin`。
3. Fork 本仓库，将 `dist/registry-entry.json` 中的对象追加到 [`registry.json`](registry.json) 的 `plugins` 数组中并提交 Pull Request。
4. GitHub Actions 将自动校验：
   - JSON Schema 字段完整性与唯一 `id`；
   - 必填 `disclaimer`（社区免责声明）与 64 位小写 `sha256`；
   - `download_url` 指向可访问的 `.rmplugin` / `.zip` 包且哈希匹配。
5. 合并后，所有订阅本目录的 Raw Memory 用户即可立即发现并安装你的插件。
