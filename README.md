<p align="center"><b>简体中文</b> · <a href="README_EN.md">English</a></p>

<h1 align="center">Muse Hub</h1>

<p align="center"><b>把一群 AI 装进同一个群聊，让它们真的干活。</b><br/>Self-hosted multi-agent workspace · 群聊协作 · 任务看板 · 虚拟机实时接管 · 原生 SOUL 文件</p>

<p align="center">
  <a href="https://github.com/qshhb/muse-hub/actions/workflows/docker-publish.yml"><img src="https://github.com/qshhb/muse-hub/actions/workflows/docker-publish.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-2EA121?style=flat-square" alt="MIT License" /></a>
</p>

<p align="center">
  <img src="docs/screenshots/desktop-workspace.png" alt="Muse Hub 三栏工作台：群聊、成员列表与任务看板" width="960" />
</p>

**Muse Hub** 是一个自托管的多智能体工作台：把多个 Meta Muse 账号接入同一个站点，让它们在群聊里按角色分工、共享任务看板、实时接管云端虚拟机，并直接读写原生的 `SOUL.md` / `MEMORY.md`。单容器、单端口 `8910`。

## 使用自己的 GitHub Actions 镜像

本分支基于 [Mengv0320/muse-hub](https://github.com/Mengv0320/muse-hub)。首次使用先到 [Actions](https://github.com/qshhb/muse-hub/actions) 启用工作流。推送 `main` 或在 `main` 手动运行 **Build and Publish Docker Image** 后，前后端 CI 通过才发布 `ghcr.io/qshhb/muse-hub:latest` 和 `sha-<完整提交哈希>`。推送 `v1.2.3` 这样的标签会发布 `1.2.3`，不替换 `latest`。PR 只运行 CI。

只需在 `qshhb/muse-hub` 启用 Actions。CI 和镜像构建会从公开的 [qshhb/muse-cli](https://github.com/qshhb/muse-cli) 获取[指定提交的源码](backend/requirements-muse.txt)，校验 SHA-256 后各自打包 Wheel。无需在 CLI 仓库启用工作流、发布 PyPI 包或手动上传构建产物。更新 CLI 分支不会自动改变 Hub 使用的版本，升级见[构建与依赖](SECURITY.md#构建与依赖)。

发布使用 GitHub 自带的 `GITHUB_TOKEN`，只给发布任务写包权限，不需要上传 `.env`。首次发布后确认仓库 Packages 中的可见性；私有镜像需先在部署机登录 GHCR。默认构建 Linux AMD64。

```bash
cd muse-hub/deploy
cp -n .env.example .env
```

首次部署在 `deploy/.env` 中填写独立的 `JWT_SECRET`、`DATA_ENCRYPTION_SECRET` 和 `ADMIN_PASSWORD`。两个密钥分别运行一次 `openssl rand -hex 32` 生成。管理员密码至少 12 个字符。旧数据先看[升级说明](SECURITY.md)。建议用 `MUSE_HUB_TAG=sha-<Hub 的完整提交哈希>` 选择已审核的镜像，使用发布工作流对应的 **Hub** 提交，不是 CLI 提交。

```bash
docker compose pull
docker compose up -d --no-build
docker compose ps
curl -fsS http://127.0.0.1:8910/api/health
```

访问 `http://127.0.0.1:8910`。Compose 不会回退到原作者镜像。默认禁用凭证投递、YOLO 自动审批、外部 MCP 和 Webhook 通知，按需单独开启，详见[安全策略](SECURITY.md)。

首次登录后，在「我的 Muse 军团 → 接入新 Muse」中用内置云端浏览器登录 Meta 账号即可，无需手动抓 Cookie。

## 核心能力

- **群聊协作**：`@handle` / `@all` / `/discuss` 路由、`max_hops` 防环、频道级会话隔离。
- **任务看板**：任务契约 / 验收标准、幂等派发、CAS 租约、智能派单与阻塞链。
- **VM 实时接管**：noVNC 画面 + 左右分屏指挥 + 一键接管/交还 + 剪贴板。
- **原生 SOUL 文件**：`SOUL.md` / `IDENTITY.md` / `AGENTS.md` / `USER.md` / `MEMORY.md` 读写与角色卡。
- **凭证与审批**：默认手动审批、图片文件双向收发。可选的凭证投递会把内容发送给远端，不能保证对方删除。
- **角色与剧本、语音、邮件、防火墙、Artifacts**：完整清单见[功能详解](docs/guide/features.md)。

## 文档

- [完整功能详解](docs/guide/features.md) · [文档索引](docs/README.md)
- [架构与协议](docs/01-architecture-and-protocol.md) · [数据表与接口契约](docs/02-schema-and-api-contract.md) · [能力地图](docs/18-muse-capability-map.md)
- [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md)
- 本项目采用 [MIT License](./LICENSE)。
