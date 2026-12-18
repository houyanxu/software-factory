# Software Factory

运行在本机的 Web 软件工厂。用自然语言提交需求后，工厂会生成可审阅的规格与 HTML 原型；经人工确认，再由 Codex 在独立的 Git 副本中开发，并通过独立评审、浏览器场景和历史回归产出可应用的补丁。控制台还提供项目管理、验收证据、成本估算、流程配置、本机部署和可选的 GitHub 草稿 PR。

> 面向可信的单用户本机环境，不是多租户安全沙箱。

## 工作流程

1. **提出需求**：从现有 Git 仓库或新项目创建工单，按项目、状态和关键词检索。
2. **澄清与原型**：交付前先完成需求分流；需要变更时生成规格、桌面与移动端原型，并回答待确认问题。修订沿用同一工单编号并保留历史版本。
3. **人工确认**：核对影响范围、规格、原型与独立评审结果。未确认的版本不会进入开发。
4. **隔离开发与验证**：最多同时运行两个工单。开发在临时 Git 副本中进行，应用代码不会直接写入原仓库；浏览器场景、历史回归和交付证据共同决定能否产出补丁。
5. **验收与交付**：在控制台查看逐项证据和缺口。补丁可手动应用到工作目录（不会自动提交），也可推送分支并创建 GitHub 草稿 PR，或部署为 macOS 本机版本。

## 控制台

启动后访问 <http://127.0.0.1:8765/>。控制台仅绑定本机回环地址，主要包含：

- **驾驶舱与需求**：查看正式工单状态、交付风险和项目概况，维护产品需求与项目约定。
- **工单与原型**：创建工单、回答问题、预览原型、确认规格、启动开发和修订版本。
- **智能体与流程**：调整基于 OFS 0.1 本机子集的阶段指令、角色模型和开发轮次；每次修改保留原因与历史版本。
- **执行中心**：按状态筛选任务，查看阶段产物、事件和 Token 用量。停止是协作式的，不会撤销已发生的模型调用或费用。
- **发布中心**：管理本机部署、健康检查、历史版本、回滚，以及带审批门禁的 GitHub Actions 发布记录。
- **成本与设置**：配置默认模型、单价、开发规则和 GitHub 连接，查看成本与 Benchmark 对照结果。

完整的页面操作和发布接入条件见 [控制台手册](docs/factory-console.md)。

## 快速开始

### 环境要求

- Python 3.11+
- Git
- Google Chrome
- 已登录的 Codex CLI
- Node.js 与 npm（仅 Vite 项目需要）
- 已登录的 GitHub CLI `gh`（仅草稿 PR 和云端发布需要）

### 安装与启动

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 dashboard.py
```

默认监听 `127.0.0.1:8765`，也可以传入端口：`python3 dashboard.py 9000`。macOS 上可使用 `./start-web.sh` 通过 `launchctl` 在后台启动并打开浏览器。

新项目会初始化在工厂目录的同级目录。首次使用可在控制台新建一个静态应用，例如：

> 创建一个支持增删和筛选的本地待办清单，刷新后保留数据。

生成规格、开发和评测会消耗本机模型额度。工单产物、日志和部署记录保存在 `runs/` 下；中断的付费任务不会自动重跑。

### 验证

```sh
python3 ofs.py
node --check panel/app.js && node --check panel/studio.js
python3 -m unittest
```

测试中的模型调用使用本地桩，浏览器测试需要 Google Chrome。

## 命令行

不使用控制台时，也可以直接通过 `factory.py` 执行完整流程：

```sh
python3 factory.py new ../my-app "创建一个支持增删和筛选的本地待办清单"
python3 factory.py review <job>
python3 factory.py build <job> --approve <token>
python3 factory.py apply <job> <run>
```

- `new` 创建起始 Git 项目并生成规格；`init` 仅初始化项目。
- `plan` 为已有且工作区干净的 Git 仓库生成工单；`--config` 指定项目模板。
- `review` 输出评审材料；`revise <job> <feedback>` 创建修订；`retry` 重试未完成的规划。
- `build` 需要评审输出中的确认码；`verify` 在指定目录重新验收；`preview` 启动本机预览。
- `apply` 将已通过验收的补丁应用到原仓库，但不创建提交。

## 项目模板

仓库根目录提供以下配置，均由 `setup`、`checks`、`serve`、`widths`、`rounds`、`channel` 和 `context` 等字段控制：

- `factory.json`：无构建步骤的静态 Web 应用。
- `vite.json`：使用 npm 与 `package-lock.json` 的 Vite 项目。
- `fullstack.json`：单仓 FastAPI + PostgreSQL 全栈项目。
- `console.json`：工厂控制台自身的检查配置。

目标项目必须是一个有本地提交的 Git 仓库；`factory.py` 会拒绝含有未提交改动的基线。项目长期约定可在控制台保存，并会注入后续工单上下文。

## 全栈应用约定

全栈项目需要 Docker、PostgreSQL 16 镜像和可信代码：

- 项目提供 `Dockerfile`，服务监听 `8000`，从 `DATABASE_URL` 读取数据库连接，并在空库启动时执行迁移。
- 镜像内提供 Python 与 `test_service` 测试模块，集成测试使用一次性的 `factory_test` 数据库；可加入 `seed_test.py` 准备离线场景。
- 设置 `COLLECT=0` 时关闭外部采集；`GET /health` 返回包含布尔字段 `ok` 的 JSON。
- 运行时容器使用内部网络，集成测试后重启服务，再回放浏览器场景。
- 测试转发器会缓冲响应；涉及实时流式行为时，需要在预发环境额外验证。

全栈应用不进入 macOS 本机静态部署，需使用独立的容器发布流程。

## 发布与持续集成

- **本机部署**：macOS 上通过 `launchctl` 部署静态和 Vite 项目，提供健康检查、历史版本与回滚。部署或回滚时，会重新校验与工单绑定的验收证据。
- **GitHub 草稿 PR**：需要仓库存在匹配的 GitHub `origin`、默认分支与工单基线一致，并已登录 `gh`。工厂会推送分支并创建草稿 PR，不会自动合并。
- **GitHub Actions**：[CI 检查模板](ci/check.yml) 可复制到 `.github/workflows/check.yml`，在托管 Linux 环境运行离线模型测试与浏览器回归；[发布模板](ci/factory-release.yml) 需要目标仓库自行提供可执行的 `ops/promote` 与 `ops/verify-release`，并配置受保护的 `staging`、`production` 环境及独立审批。

发布模板本身不授予部署权限，也不会在表单中保存凭据。接入细节和审批要求见 [控制台手册](docs/factory-console.md#接入-github-actions)。

## 安全与限制

- 仅在可信单用户机器上使用。项目构建脚本、Docker 构建和模型命令都可能执行代码；不要在工厂主机环境中放置生产凭据。
- 能力判断、独立评审和自动验收可能存在遗漏，仍需人工核对范围与结果。人工验收登记保存在本机，不能替代身份认证、受保护分支或生产审批。
- `runs/` 保存工单、原型、测试结果、日志和部署记录，应限制访问权限并按需备份；不要提交到 Git 仓库。本仓库不包含用户数据、生产凭据、模型权重或应用仓库。
- 成本页依赖 CLI 返回的用量和设置中的单价；Benchmark 单次结果只能作为线索，不能证明长期质量改善。
- 工作流使用 [OFS](https://github.com/warpdotdev/open-factory-spec) 的受限本机子集，具体定义见 [工厂定义](definition/factory.yaml) 与 [角色定义](definition/workers)，上游 Schema 和许可见 [vendor/ofs](vendor/ofs)。本项目不提供多租户、团队权限、云端部署服务或完整的 OFS 平台。
- 可选的离线翻译适配器需要自行提供兼容的翻译模型与运行依赖；仓库中的示例资讯为合成数据。

## 延伸阅读

- [控制台手册](docs/factory-console.md)
- [工厂定义](definition/factory.yaml)
- [角色定义](definition/workers)
- [CI 检查模板](ci/check.yml)
- [GitHub Actions 发布模板](ci/factory-release.yml)
