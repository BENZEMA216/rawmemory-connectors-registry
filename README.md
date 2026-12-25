<p align="center">
  <a href="https://github.com/BENZEMA216/rawmemory-connectors-registry">
    <img src="assets/rawmemory-connectors-registry-banner.png" alt="Raw Memory Community Connectors Registry" width="100%" />
  </a>
</p>

<h1 align="center">Raw Memory Community Connectors Registry</h1>

<p align="center">
  <strong>One-click subscribable <code>registry.json</code> catalog for Raw Memory Connector Plugin Protocol v1.</strong><br />
  社区独立维护的 Raw Memory 插件索引目录，与主项目物理隔离，PR 自动执行 Schema 与 SHA-256 校验。
</p>

<p align="center">
  <a href="https://github.com/BENZEMA216/rawmemory-connectors-registry/actions/workflows/validate-registry.yml"><img src="https://github.com/BENZEMA216/rawmemory-connectors-registry/actions/workflows/validate-registry.yml/badge.svg" alt="Validate Registry CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-brightgreen.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/protocol-v1%20%C2%B7%20SHA--256-f59e0b.svg" alt="Protocol v1" />
  <img src="https://img.shields.io/badge/ecosystem-Independent%20Community-f59e0b.svg" alt="Independent Community" />
</p>

<p align="center">
  <a href="https://github.com/rawmemory">Raw Memory 组织</a> ·
  <a href="https://github.com/rawmemory/raw-memory">Raw Memory 主仓</a> ·
  <a href="https://github.com/BENZEMA216/rawmemory-connectors">社区连接器源码</a> ·
  <a href="registry.json">registry.json</a>
</p>

---

> **独立社区声明**：本仓库是由社区独立维护的 [Raw Memory](https://github.com/rawmemory/raw-memory) 连接器插件索引目录（参考 Magpie / Obsidian 社区插件模式），**与 Raw Memory 主项目仓库物理隔离，亦与清单中任何第三方软件厂商无官方关联**。所有插件由各自独立作者托管并在用户本机按需安装运行。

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

## 离线候选目录与发布核对

在相邻目录保留连接器构建产物和各自的索引，执行以下命令。脚本会读取当前目录，校验版本递增、来源、清单、压缩包成员、唯一 `source_namespace`（防冲突）和 SHA-256。未参与升级的条目保持原样。脚本拒绝覆盖已发布目录。

```bash
# 1. 运行离线校验与单元测试
python3 -m unittest discover -s scripts -v
python3 scripts/validate_registry.py --catalog registry.json

# 2. 生成包含新增 v2 连接器（如 v0.3.0 13 插件 + WeChat v0.4.6）的离线候选目录
python3 scripts/prepare_catalog.py --allow-new \
  ../rawmemory-connectors/dist/registry-entries.json \
  ../rawmemory-connector-wechat/dist/registry-entry.json \
  --output ../registry.candidate.json

# 3. 离线校验候选目录 Schema / 命名空间唯一性 / v2 契约
python3 scripts/validate_registry.py --catalog ../registry.candidate.json

# 4. 在 GitHub Release 标签与 .rmplugin 资产全部上传后，在线校验所有 HTTPS 下载链接与 SHA-256
python3 scripts/validate_registry.py --catalog ../registry.candidate.json --verify-remote
```

候选目录中的下载地址指向计划发布的版本（例如 `BENZEMA216/rawmemory-connectors` `v0.3.0` 与 `BENZEMA216/rawmemory-connector-wechat` `v0.4.6`）。仅在每项 GitHub Release 实际创建并可下载、`--verify-remote` 全量 SHA-256 核验通过且客户端安装验证通过后，才将候选目录提升至 `registry.json`。不要提交指向未发布标签的 404 链接或占位校验和，也不要在官网或客户端订阅未发布的候选目录。

---

## 生态边界与关联仓库 / Ecosystem Links

| 仓库 | 边界定位 | 说明 |
| :--- | :---: | :--- |
| **[rawmemory/raw-memory](https://github.com/rawmemory/raw-memory)** | 官方核心 | 本地优先个人记忆引擎、`Raw Memory.app` 与 `.rmplugin` 插件协议 |
| **[BENZEMA216/rawmemory-connectors-registry](https://github.com/BENZEMA216/rawmemory-connectors-registry)** | 独立社区目录 | 可一键订阅的 `registry.json` 插件索引与 SHA-256 校验 *（当前仓库）* |
| **[BENZEMA216/rawmemory-connectors](https://github.com/BENZEMA216/rawmemory-connectors)** | 独立社区插件 | Obsidian / GitHub / Apple Calendar 开源连接器合集与 Conformance CI |
