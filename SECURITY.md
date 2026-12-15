# 安全策略

## 报告漏洞

请不要在公开 Issue 中披露可被利用的细节。通过仓库的 GitHub Security Advisories（Private vulnerability reporting）提交，或在 Issue 中只写「发现一个安全问题，希望私下沟通」，维护者会跟进。

## 部署建议

- 新部署的 `JWT_SECRET` 和 `DATA_ENCRYPTION_SECRET` 应分别生成，均至少 32 个字符。`ADMIN_PASSWORD` 只初始化新管理员，已有账号请在系统设置中改密。使用独立随机密码，至少 12 个字符，最多 72 字节。
- Compose 只发布 `127.0.0.1:8910`。远程使用优先选择私有网络或同机 HTTPS 反向代理，相应更新 `PUBLIC_BASE_URL` 和 `CORS_ORIGINS`，生产环境不允许通配符。
- 反向代理的访问日志不要记录完整 query string；WebSocket 与下载已改用短期票据，但旧的 `?token=` 兼容入口仍存在，生产环境建议在代理层拒绝。
- Cookie、Webhook 地址与 OpenAI `/v1` Key 使用 `DATA_ENCRYPTION_SECRET` 派生的 Fernet 密钥加密。浏览器配置和附件并非全盘加密。备份 `deploy/data/` 时应加密并与密钥分开保管。
- 生产环境关闭 Uvicorn 访问日志，过滤常见敏感字段及 URL。`muse.audit` 记录 HTTP 写操作的身份编号、处理函数、状态码等元数据，不记录请求体、查询串和实际 URL。可用 `docker compose logs muse-hub` 查看，不要把未检查的日志对外发布。
- 所有 HTTP 响应默认带 CSP、`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy` 等安全头；登录 token 只存 `sessionStorage`，不再写入 `localStorage`。

## 升级与安全开关

从使用 `JWT_SECRET` 加密的旧版升级时，先停止服务并备份数据和原配置。若旧密钥符合强度要求，首次升级将原签名密钥作为 `DATA_ENCRYPTION_SECRET` 保留，另生成全新的 `JWT_SECRET`；原登录令牌会失效。旧密钥过弱或已泄露时，使用全新密钥并准备重新登录、重新配置受影响的凭证。不要在没有备份的情况下切换数据密钥。

下列开关均默认 `false`。确实需要时，在 `deploy/.env` 单独设为 `true`，执行 `docker compose up -d --force-recreate` 后重新登录。只有运行环境能开启这些功能。

| 开关 | 开启后的行为 |
| --- | --- |
| `ENABLE_SECRET_DISPATCH` | 直连成员会将原文作为提示词发给 Muse；外部成员可接收原文。直接回复替换为固定回执，不能约束远端留存。不要在标签、备注或聊天中填写密码。 |
| `ENABLE_YOLO` | 允许成员使用自动审批；已有的 YOLO 策略也会恢复生效。关闭时本地审批轮询始终转人工。 |
| `ENABLE_EXTERNAL_MCP` | 开放 `/mcp`、MCP 成员接入和自定义连接器注册。关闭不会撤销远端已有的授权，也不关闭独立的 HTTP 或 WebSocket 桥接。 |
| `ENABLE_WEBHOOK` | 允许保存和测试通知配置，已有通知地址也会恢复接收所选事件。 |

查看 VM 不需要接管。主动接管 VM 或浏览器任务时，界面要求确认，API 要求 `confirm: true`。这是误操作保护，不是额外身份验证。

## 构建与依赖

`tools/` 含访问本地 Chrome 数据的调试工具，不参与生产镜像构建。请勿在存有真实账号的环境执行。发布工作流固定 Actions 提交，并生成构建来源证明和 SBOM。部署前核对 Actions 里的提交和镜像摘要。

`backend/requirements-muse.txt` 指定公开 Fork [qshhb/muse-cli 的 0.3.32 源码提交](https://github.com/qshhb/muse-cli/tree/33fd185591470969f0d53096c96627846cd5ddc2) 和归档 SHA-256。后端 CI 和 Docker 各自下载并校验源码，用独立环境中的 Hatchling 构建 Wheel，再从本地安装。不运行 CLI 的安装脚本，不需要 CLI 仓库的 Actions 或 PyPI 发布权限。下载、哈希或构建失败时中止，不回退到其他来源。

发布目标为 CPython 3.11、Linux AMD64。`backend/requirements-build.lock` 固定打包工具，`requirements-linux-amd64.lock` 固定运行依赖（含 CLI 的依赖），`requirements-ci.lock` 在此基础上增加测试工具。三者均以 `--require-hashes --only-binary=:all:` 安装。其他平台本地开发用 `requirements-dev.txt`，共享 CLI 源码校验，但不使用 Linux 专用的依赖锁。基础镜像和 Debian 软件源仍可能更新，哈希校验不代表第三方代码已通过安全审计。

升级时先审查新旧提交之间的差异，包括 `pyproject.toml` 和打包内容，再更新 `requirements-muse.txt` 的完整提交号和归档 SHA-256。GitHub 重新压缩归档也可能改变哈希；应先与 Git 原始文件逐一核对，不能直接替换哈希或关闭校验。依赖变更需同步更新开发清单和对应的锁文件，核对目标平台的 Wheel 摘要。先通过 Hub 的 PR 验证，再合并到 `main` 发布。

## 范围

本项目是个人自托管工具，使用 Meta Muse 的账号与协议，请遵守相关服务条款，并自行承担账号风险。
