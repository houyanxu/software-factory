# Software Factory

本机运行的 Web 软件工厂。用自然语言提出变更，先审阅规格和 HTML 原型，再由 Codex 在独立的 Git 副本中开发。控制台提供项目与工单管理、独立评审、验收报告、成本估算、规则对照和可选的 GitHub 草稿 PR。

## 快速开始

准备 Python 3.11+、Git、Google Chrome 和已登录的 Codex CLI。Vite 项目还需要 Node.js 与 npm。草稿 PR 依赖已登录的 GitHub CLI。可先运行测试，测试中的模型调用已替换为本地桩。

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 ofs.py
python3 -m unittest
python3 dashboard.py
```

打开 [工厂驾驶舱](http://127.0.0.1:8765/)。五个工作区的操作方法及 GitHub Actions 接入条件见 [控制台手册](docs/factory-console.md)。首次使用可新建一个静态应用，例如「创建一个支持增删和筛选的本地待办清单，刷新后保留数据」。新项目建在工厂目录的同级目录。生成规格和开发都会使用本机模型额度。

1. 从干净的 Git 仓库创建工单，或创建静态项目。可按项目、状态及关键词检索。
2. 回答澄清问题，预览桌面和移动端原型。修订沿用工单编号，并保留旧版本。
3. 确认规格后启动开发。最多同时运行两项任务。独立评审、浏览器场景和历史回归共同决定能否生成候选。
4. 在验收页检查必需项、证据与缺口。应用补丁会写入工作目录，不自动提交。选择草稿 PR 时会推送分支，需核对 origin 和远端基线。
5. macOS 的项目管理通过 launchctl 提供静态和 Vite 本机部署、健康检查、历史版本与回滚。全栈应用需要独立的发布流程。

## 全栈约定

需要 Docker、PostgreSQL 16 镜像和可信项目。项目应包含 Dockerfile，监听 8000，读取 DATABASE_URL，在空库启动时迁移。镜像内提供 Python 和 test_service 测试模块，使用一次性 factory_test 数据库。可加入 seed_test.py 准备离线场景。设置 COLLECT=0 时关闭外部采集，GET /health 需返回含布尔字段 ok 的 JSON。运行时容器使用内部网络，集成测试后重启服务，再回放浏览器场景。此测试转发器会缓冲响应，实时流式行为需在预发验证。

## 交付约束

- 仅在可信单用户机器上使用。控制台绑定本机回环地址。项目构建脚本、Docker 构建和模型命令可能执行代码，不能作为多租户安全沙箱。不要把生产凭据放进工厂环境。
- 能力判断依赖规则和独立模型评审，需人工核对范围。人工实测登记保存在本机，不能替代身份认证、受保护分支或生产审批。
- 测试结果、原型和日志保存在 runs 下，请限制访问并按需备份。旧候选缺少绑定证据时需要复验。该仓库不含用户数据、生产凭据、外部模型权重或应用仓库。
- 本机可选的离线翻译适配器需要自行提供兼容的翻译模型和运行依赖。示例资讯为合成数据。
- 成本页依赖 CLI 返回的用量和自行配置的价格。Benchmark 可在同一基线对照规则，选择是否采纳。单次对照无法证明长期质量改善。

## 工作流

[工厂定义](definition/factory.yaml) 与 [角色](definition/workers) 使用 [Warp Open Factory Spec](https://github.com/warpdotdev/open-factory-spec) 的受限本机子集。上游 Schema、版本和许可见 [vendor/ofs](vendor/ofs)。工作流快照与工单绑定。本项目没有实现完整的 OFS 平台、云端部署服务或团队权限系统。

## 持续集成

[GitHub Actions 测试模板](ci/check.yml) 可放入 `.github/workflows/check.yml` 启用。默认未启用，模板在 GitHub 托管的 Linux 环境运行离线模型测试与浏览器回归。模板不包含部署凭据。
