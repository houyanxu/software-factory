# Software Factory

Software Factory 是一个在本机运行的 Web 软件工厂：用自然语言提出变更，先审阅规格、验收场景和可交互 HTML 原型，再由 Codex 在独立 Git 副本中开发，并通过证据门禁完成验收、交付与发布。

> 控制台默认绑定 `127.0.0.1:8765`，仅用于可信单用户机器。生成规格、开发和评测会调用本机 Codex CLI，并可能消耗模型额度。

## 核心能力

- **从需求到工单**：保存带版本和差异的需求草稿，关联负责人、范围、验收条件与本机 Git 仓库；确认后生成工单并保留澄清记录。
- **先评审再开发**：生成桌面端与移动端 HTML 原型及可执行浏览器场景，经独立需求评审和人工确认后才进入开发。
- **受约束的智能体编排**：使用受限本机 [OFS](https://github.com/warpdotdev/open-factory-spec) 工作流编排 Foreman、Analyst、Product、Reviewer、Developer 和 QA；工作流快照与工单绑定，可在控制台调整并恢复历史版本。
- **证据化验收与交付**：独立实施评审、浏览器场景和历史回归共同决定交付结果，补丁、项目基线与验收证据相互绑定。补丁只写入工作目录，不自动提交。
- **发布与观测**：静态和 Vite 项目支持 macOS 本机版本化部署、健康检查与回滚；另提供 GitHub 草稿 PR、受控 Actions 发布、Token 成本估算、Benchmark 和规则对照。

## 快速开始

准备 Python 3.11+、Git、Google Chrome 和已安装并登录的 Codex CLI。Vite 项目还需要 Node.js 与 npm；GitHub 集成依赖已登录的 `gh`；全栈项目需要 Docker 与 PostgreSQL 16 镜像；本机持久部署依赖 macOS `launchctl`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 ofs.py
python3 -m unittest
python3 dashboard.py
```

- `python3 ofs.py` 校验 [工厂定义](definition/factory.yaml) 并输出当前指纹。
- `python3 -m unittest` 使用本地桩替代模型调用，并启动本机 Chrome 执行控制台和浏览器回归测试。
- 打开 <http://127.0.0.1:8765/> 使用控制台。首次使用可新建静态应用，例如「创建一个支持增删和筛选的本地待办清单，刷新后保留数据」；新项目会创建在工厂目录的同级目录。

## 使用流程

1. **登记需求**：在“需求与知识”填写负责人、目标、边界、验收条件和本机 Git 仓库。保存草稿不调用模型，确认需求后生成关联工单。
2. **确认规格与原型**：在“工单中心”回答澄清问题、预览桌面/移动原型并核对独立评审。修订沿用工单编号并保留历史版本。
3. **启动开发**：确认当前版本后由 Codex 在独立 Git 副本中实现，本机最多同时运行两项任务。QA 是固定验收执行器，只有开发角色可写副本。
4. **核对证据并交付**：检查必需场景、历史回归和验收结论。应用补丁会写入项目工作目录且不提交；启用草稿 PR 时会推送分支，需事先核对 `origin` 与远端基线。
5. **部署与回滚**：静态和 Vite 项目可在“发布中心”部署通过验收的版本，查看健康状态、历史版本并回滚；全栈项目走独立的容器发布流程。

## 控制台页面

| 页面 | 主要用途 |
| --- | --- |
| 工厂驾驶舱 | 汇总正式工单、执行状态、待处理项和最近发布。 |
| 需求与知识 | 编写和修订产品需求，关联本机仓库，确认后转为工单。 |
| 工单中心 | 管理项目和工单，完成澄清、规格与原型审阅、执行和验收。 |
| 项目管理 | 查看项目版本、交付沿革、本机部署状态与候选交付。 |
| 智能体与流程 | 配置 OFS 角色、阶段指令、模型、故障分支和开发轮次。 |
| 执行中心 | 查看队列、阶段产物、实时事件和用量，取消、停止或重试执行。 |
| 发布中心 | 核对发布证据，管理本机部署与回滚，发起和审批 GitHub 发布申请。 |
| 成本与评测 | 查看模型 Token 用量与估算金额，运行 Benchmark。 |
| 工厂改进 | 根据浏览器失败样例管理开发规则，并在同一工单上做对照评测。 |
| 设置 | 配置默认模型、Token 单价和 GitHub 连接。 |

完整操作说明与 GitHub Actions 接入条件见 [控制台手册](docs/factory-console.md)。

## 项目类型与约定

仓库提供三种内置项目配置：`factory.json`（新建或已有静态项目）、`vite.json`（已有 Vite 项目）和 `fullstack.json`（单仓全栈项目）。

- **静态项目**：无构建步骤，优先使用 HTML、CSS 和原生 JavaScript，通过 `python3 -m http.server` 预览和验收。
- **Vite 项目**：使用 `package-lock.json`、`npm ci` 和 `npm run build`，预览通过本机开发服务器完成。
- **全栈项目**：单仓保留现有前端，使用 FastAPI 与 PostgreSQL 16。需要 Docker、可信项目以及以下运行约定：
  - 根目录提供 `Dockerfile`，服务监听 8000，读取 `DATABASE_URL`，在空库启动时执行迁移。
  - 镜像内提供 Python 和 `test_service` 测试模块，验收使用一次性 `factory_test` 数据库；可提供 `seed_test.py` 准备离线场景。
  - 设置 `COLLECT=0` 时关闭外部采集，`GET /health` 返回包含布尔字段 `ok` 的 JSON。
  - 运行容器使用内部网络；集成测试后重启服务，再回放浏览器场景。测试转发器会缓冲响应，实时流式行为需在预发环境验证。

## 发布与持续集成

- **GitHub 草稿 PR**：仅对 origin 已知且与工单基线一致的仓库提供，需要已登录且有权限的 `gh`。创建草稿 PR 会推送分支，不会自动合并。
- **本机部署**：macOS 通过 `launchctl` 部署静态和 Vite 验收版本，支持健康检查、历史版本与回滚；全栈应用需使用独立发布流程。
- **测试模板**：[`ci/check.yml`](ci/check.yml) 可复制到目标仓库的 `.github/workflows/check.yml`。它在 GitHub 托管 Linux 上运行 JS 语法检查、OFS 校验和离线模型/浏览器测试，不包含部署凭据。
- **发布模板**：[`ci/factory-release.yml`](ci/factory-release.yml) 用于受控的 staging/production 发布。目标仓库需自行实现可执行的 `ops/promote` 和 `ops/verify-release`，并配置受保护的 `main`、环境和独立审批；模板本身不授予部署权限。

## 安全边界与限制

- 仅在可信单用户机器上使用，不要将本机控制台暴露到公网。项目构建脚本、Docker 构建和模型命令可能执行代码，不能作为多租户安全沙箱；不要把生产凭据放进工厂环境。
- 能力判断依赖规则和独立模型评审，需要人工核对范围。人工实测登记保存在本机，不能替代身份认证、受保护分支或生产审批。
- 需求、工单、原型、测试结果、日志和发布记录保存在 `runs/` 下，应限制访问、按需备份并避免提交。旧候选缺少绑定证据时需要复验。
- 成本估算依赖 CLI 返回的用量和自行配置的价格，不代表订阅账单。Benchmark 可在同一基线和场景下对照规则，但单次对照无法证明长期质量改善。
- 可选的离线翻译适配器需要自行提供兼容模型和运行依赖，示例资讯为合成数据。本仓库不含用户数据、生产凭据、外部模型权重或应用仓库。
- [工厂定义](definition/factory.yaml) 与 [角色](definition/workers) 使用 [Warp Open Factory Spec](https://github.com/warpdotdev/open-factory-spec) 的受限本机子集，上游 Schema、版本与许可见 [vendor/ofs](vendor/ofs)。本项目不包含完整的 OFS 平台、云端部署服务或团队权限系统。
