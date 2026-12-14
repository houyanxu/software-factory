const routes = [
  "tickets",
  "cost",
  "improve",
  "settings",
  "projects",
  "overview",
  "product",
  "workflow",
  "execution",
  "releases",
];
function routeIndex() {
  const i = routes.indexOf(location.hash.slice(1));
  return i < 0 ? 5 : i;
}
const marks = [
  "M4 4h16v16H4z M8 9h8M8 14h5",
  "M4 20V10m8 10V4m8 16V8",
  "M4 10a8 8 0 0 1 15-3l1 3m0-6v6h-6M20 14a8 8 0 0 1-15 3l-1-3m0 6v-6h6",
  "M3 6h5m4 0h9M3 17h11m4 0h3M8 3v6M17 14v6",
  "M3 6h7l2 2h9v12H3z",
  "M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z",
  "M5 3h10l4 4v14H5zM14 3v6h5M9 12h6m-6 4h4",
  "M3 3h7v6H3zM14 15h7v6h-7zM6 9v9h8M10 6h8v9",
  "M2 12h5l3-8 4 16 3-8h5",
  "M12 3v12M7 8l5-5 5 5M4 14v6h16v-6",
];
const glyph = (i) =>
  '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
  marks[i] +
  '"/></svg>';
function navigation() {
  return [5, 6, 0, 4, 7, 8, 9, 1, 2, 3]
    .map(
      (i) =>
        (i === 5
          ? "<small>工作空间</small>"
          : i === 7
            ? "<small>生产与交付</small>"
            : i === 1
              ? "<small>分析与治理</small>"
              : "") +
        btn("nav", glyph(i) + names[i], page === i ? "selected" : "", i),
    )
    .join("");
}
const box = (name, body, actions = "") =>
  '<section class="card studio"><div class="row"><h2>' +
  name +
  "</h2>" +
  actions +
  "</div>" +
  body +
  "</section>";
const empty = (t) => '<div class="vacant">' + esc(t) + "</div>";
const pick = (name, rows, value, label) =>
  '<select aria-label="' +
  label +
  '" id="' +
  name +
  '">' +
  options(rows, value) +
  "</select>";
const input = (
  name,
  label,
  value = "",
  limit = 180,
  multi = false,
  required = true,
) =>
  "<label>" +
  label +
  (multi ? "<textarea" : "<input") +
  ' id="' +
  name +
  '" maxlength="' +
  limit +
  '" ' +
  (required ? "required" : "") +
  (multi ? ">" + esc(value) + "</textarea>" : ' value="' + esc(value) + '">') +
  "</label>";
const val = (name) => $("#" + name).value.trim();
const datestr = (s) =>
  s ? new Date(s).toLocaleString("zh-CN", { hour12: false }) : "";
const roleNames = {
  triage: "需求分流",
  investigate: "故障调查",
  spec: "规格设计",
  review: "独立评审",
  implement: "编码实现",
  verify: "回归验收",
  end: "结束",
};
const groupNames = [
  "需求确认",
  "排队中",
  "执行中",
  "待验收",
  "已交付",
  "需要处理",
];
function bucket(j) {
  if (["review", "clarify", "planning"].includes(j.status)) return 0;
  if (j.status === "queued") return 1;
  if (j.status === "running") return 2;
  if (j.status === "evidence") return 3;
  if (
    !j.hold &&
    ["applied", "passed", "answered", "verified"].includes(j.status)
  )
    return 4;
  return 5;
}
const official = () =>
  S.jobs.filter(
    (j) => j.kind === "job" && !["superseded", "copied"].includes(j.status),
  );
let lane = -1,
  execId = "",
  execScope = "all",
  docId = "",
  releaseScope = "",
  overviewRepo = "";
function overview() {
  const all = official().filter(
      (j) => !overviewRepo || j.repo === overviewRepo,
    ),
    us = all.flatMap((j) => j.usage),
    total = us.reduce((n, u) => n + (u.total || 0), 0),
    priced = us.filter((u) => u.usd != null),
    amount = priced.reduce((n, u) => n + u.usd, 0);
  const released = S.projects.filter(
    (p) => (!overviewRepo || p.repo === overviewRepo) && p.deployment.current,
  );
  const active = all.filter((j) => bucket(j) === 2);
  const list = all.filter((j) =>
    lane < 0 ? [0, 3, 5].includes(bucket(j)) : bucket(j) === lane,
  );
  const pipeline = groupNames
    .map((t, i) =>
      btn(
        "lane",
        "<span>" +
          t +
          "</span><b>" +
          all.filter((j) => bucket(j) === i).length +
          "</b><i></i>",
        (i === lane ? "chosen " : "") + "node n" + i,
        i,
      ),
    )
    .join("");
  return (
    header(
      "工厂驾驶舱",
      "正式工单的当前状态与交付风险",
      '<div class="actions">' +
        pick(
          "overviewRepo",
          [["", "全部项目"], ...S.projects.map((p) => [p.repo, p.name])],
          overviewRepo,
          "选择项目",
        ) +
        btn("new", icon(4) + "新建工单", "primary") +
        "</div>",
    ) +
    '<section class="lineboard"><div class="row"><h2>生产流程</h2><span class="live">' +
    active.length +
    " / " +
    S.workers +
    ' 并发执行</span></div><div class="rail">' +
    pipeline +
    '</div><div class="totals">' +
    [
      [0, "正式工单", all.length],
      [9, "本机已部署项目", released.length],
      [1, "累计 Token", fmt(total)],
      [
        1,
        "估算费用",
        priced.length
          ? money(amount) + (priced.length < us.length ? "（部分）" : "")
          : "未定价",
      ],
    ]
      .map(([i, t, value]) =>
        btn(
          "nav",
          "<small>" + t + "</small><strong>" + value + "</strong>",
          "",
          i,
        ),
      )
      .join("") +
    "</div></section>" +
    '<div class="desk">' +
    box(
      lane < 0 ? "等待你处理" : groupNames[lane],
      list
        .map(
          (j) =>
            '<button class="todo" data-act="openTicket" data-val="' +
            esc(j.id) +
            '"><span><small>' +
            esc(j.project) +
            "　" +
            date(j) +
            "</small><strong>" +
            esc(title(j)) +
            "</strong><small>" +
            esc(
              j.hold || j.activity || j.events.at(-1)?.[1] || labels[j.status],
            ) +
            "</small></span>" +
            (j.hold ? "<em>待复验</em>" : pill(j.status)) +
            "<b>›</b></button>",
        )
        .join("") || empty("当前没有符合条件的工单"),
      lane < 0
        ? btn("nav", "查看工单", "textbtn", 0)
        : btn("lane", "返回待办", "textbtn", -1),
    ) +
    "<div>" +
    box(
      "执行动态",
      all
        .filter((j) => j.events.length)
        .slice(0, 5)
        .map((j) =>
          btn(
            "trace",
            "<small>" +
              date(j) +
              " 创建 · " +
              esc(j.project) +
              "</small><span>" +
              esc(j.activity || j.events.at(-1)[1]) +
              "</span>",
            "pulse",
            j.id,
          ),
        )
        .join("") || empty("暂无执行事件"),
      btn("nav", "完整记录", "textbtn", 8),
    ) +
    box(
      "发布概况",
      released
        .map(
          (p) =>
            '<div class="releaseShort"><b>' +
            esc(p.name) +
            "</b><small>" +
            esc(p.deployment.current.version) +
            "</small>" +
            (p.hold ? "<em>历史版本缺少有效验收</em>" : "") +
            "</div>",
        )
        .join("") || empty("暂无本机部署"),
      btn("nav", "管理发布", "textbtn", 9),
    ) +
    "</div></div>"
  );
}
function product() {
  const docs = S.documents,
    doc = docs.find((d) => d.id === docId) || docs[0];
  const detail = doc
    ? '<div class="row"><h2>' +
      esc(doc.title) +
      '</h2><span class="pill">' +
      doc.priority +
      " · V" +
      doc.rev +
      "</span></div><small>" +
      esc(doc.owner) +
      " · " +
      esc(doc.repo) +
      " · " +
      esc(doc.type) +
      "</small>" +
      [
        ["goal", "产品目标"],
        ["scope", "范围与非目标"],
        ["acceptance", "验收条件"],
      ]
        .map(
          ([k, t]) =>
            "<h3>" + t + '</h3><p class="spec">' + esc(doc[k]) + "</p>",
        )
        .join("") +
      (doc.diff.length
        ? "<details open><summary>与上一版差异</summary><pre>" +
          esc(doc.diff.join("\n")) +
          "</pre></details>"
        : "") +
      doc.versions
        .slice(0, -1)
        .map(
          (d, i) =>
            "<details><summary>V" +
            (i + 1) +
            " · " +
            datestr(d.at) +
            "</summary><pre>" +
            esc(
              [
                d.title,
                d.owner,
                d.priority,
                d.repo,
                d.type,
                d.goal,
                d.scope,
                d.acceptance,
              ].join("\n"),
            ) +
            "</pre></details>",
        )
        .join("") +
      '<div class="actions">' +
      (doc.ticket
        ? btn("openTicket", "打开关联工单", "primary", doc.ticket)
        : btn("docEdit", "修订文档", "", doc.id) +
          btn("convert", "确认并生成工单", "primary", doc.id)) +
      "</div>"
    : empty("先记录目标、范围和可验证的结果。保存草稿不调用模型。");
  return (
    header(
      "需求与知识",
      "先确认产品目标和边界，再将需求交给工厂",
      btn("docEdit", icon(4) + "新建需求", "primary"),
    ) +
    '<div class="split">' +
    box(
      "产品需求文档",
      docs
        .map((d) =>
          btn(
            "selectDoc",
            "<b>" +
              esc(d.title) +
              "</b><small>" +
              d.priority +
              " · V" +
              d.rev +
              " · " +
              (d.ticket ? "已转工单" : "草稿") +
              "</small>",
            doc === d ? "pick selected" : "pick",
            d.id,
          ),
        )
        .join("") || empty("尚无独立文档"),
    ) +
    '<section class="card studio">' +
    detail +
    "</section></div>" +
    box(
      "项目知识库",
      S.projects
        .map(
          (p) =>
            '<div class="row project record" data-project="' +
            esc(p.repo) +
            '"><div><b>' +
            esc(p.name) +
            "</b><small>" +
            esc(p.rules.slice(0, 100) || "尚无长期约定") +
            '</small></div><div class="actions">' +
            btn("knowledge", "交付沿革") +
            btn("projectRules", "项目约定") +
            btn("projectTickets", p.count + " 张工单", "", p.repo) +
            "</div></div>",
        )
        .join("") || empty("建立第一张工单后可维护项目知识"),
    ) +
    box(
      "已有工单规格",
      official()
        .map((j) =>
          btn(
            "openTicket",
            esc(title(j)) +
              "<small>" +
              esc(j.project) +
              " · V" +
              j.version +
              "</small>",
            "pick",
            j.id,
          ),
        )
        .join("") || empty("暂无历史规格"),
    )
  );
}
function workflow() {
  const w = S.workflow;
  if (w.error) return header("智能体与流程", "配置不可用") + empty(w.error);
  return (
    header(
      "智能体与流程",
      "OFS 0.1 本机流程 · 当前版本 " + esc(w.version.slice(0, 12)),
      '<div class="actions">' +
        (w.rev ? btn("resetFlow", "恢复基础定义") : "") +
        btn("editFlow", "配置工作流", "primary") +
        "</div>",
    ) +
    (w.stale
      ? '<p class="error">基础定义已变化，请重新核对并保存。新工单暂时停止。</p>'
      : "") +
    box(
      "执行路径",
      '<div class="diagram">' +
        w.stages
          .map(
            (x) =>
              "<div><b>" +
              roleNames[x.name] +
              "</b><small>" +
              esc(x.worker) +
              "</small>" +
              (x.gates ? "<em>必须人工批准</em>" : "") +
              "</div>",
          )
          .join("") +
        "</div>" +
        w.stages
          .filter((s) => Array.isArray(s.to))
          .map(
            (s) =>
              '<p class="sub">' +
              roleNames[s.name] +
              "　" +
              s.to
                .map(
                  (x) =>
                    esc(
                      {
                        inquiry: "咨询",
                        clarify: "需澄清",
                        bug: "缺陷",
                        change: "变更",
                        failed: "失败",
                        passed: "通过",
                      }[x.when],
                    ) +
                    " → " +
                    roleNames[x.stage],
                )
                .join("　 /　 ") +
              "</p>",
          )
          .join("") +
        "<small>开发上限 " +
        (w.rounds || "按项目模板设定") +
        (w.rounds ? " 轮" : "") +
        "。评审与开发独立，只有开发角色可写入副本。</small>",
    ) +
    box(
      "角色配置",
      Object.entries(w.workers)
        .map(
          ([k, v]) =>
            '<div class="record row"><div><b>' +
            esc(k) +
            "　" +
            esc(
              w.stages
                .filter((s) => s.worker === k)
                .map((s) => roleNames[s.name])
                .join("/") || "未启用",
            ) +
            "</b><small>" +
            esc(v.body) +
            '</small></div><div class="actions"><span class="pill">' +
            esc(
              k === "qa"
                ? "固定执行器"
                : v.model || S.settings.default || "Codex 默认",
            ) +
            "</span>" +
            (k === "qa" ? "" : btn("editFlow", "编辑", "", k)) +
            "</div></div>",
        )
        .join(""),
    ) +
    box(
      "变更历史",
      w.history
        .map(
          (h, i) =>
            '<div class="record row"><span>V' +
            (i + 1) +
            "　" +
            esc(h.reason) +
            "<small>" +
            datestr(h.at) +
            " · " +
            esc(h.version.slice(0, 12)) +
            "</small></span>" +
            (i + 1 === w.rev
              ? "当前生效"
              : btn("restoreFlow", "恢复此版", "", i)) +
            "</div>",
        )
        .reverse()
        .join("") || empty("正在使用默认定义，首次保存后可查看历史。"),
    )
  );
}
function execution() {
  const js = S.jobs.filter(
    (j) =>
      execScope === "all" ||
      (execScope === "live"
        ? ["running", "queued"].includes(j.status)
        : execScope === "failed"
          ? [3, 5].includes(bucket(j))
          : j.kind === "benchmark"),
  );
  const job =
    js.find((j) => j.id === execId) ||
    js.find((j) => j.status === "running") ||
    js[0];
  return (
    header(
      "执行中心",
      "每 3 秒同步状态，点击运行记录查看阶段与用量",
      pick(
        "execScope",
        [
          ["all", "全部记录"],
          ["live", "运行与排队"],
          ["failed", "需要处理"],
          ["benchmark", "评测任务"],
        ],
        execScope,
        "执行筛选",
      ),
    ) +
    '<div class="split">' +
    box(
      "运行记录",
      js
        .map((j) =>
          btn(
            "trace",
            "<small>" +
              date(j) +
              " · " +
              esc(j.project) +
              "</small><b>" +
              esc(title(j)) +
              "</b>" +
              pill(j.status),
            j === job ? "pick selected" : "pick",
            j.id,
          ),
        )
        .join("") || empty("没有匹配的记录"),
    ) +
    (job
      ? box(
          esc(job.project),
          "<h3>" +
            esc(title(job)) +
            "</h3><small>" +
            esc(job.id) +
            " · V" +
            job.version +
            " · " +
            esc(job.factoryVersion || "历史流程") +
            "</small><p>" +
            esc(job.activity || job.events.at(-1)?.[1] || "暂无事件") +
            '</p><div class="actions">' +
            btn("artifacts", "阶段输入与产出", "", job.id) +
            btn("openTicket", "打开工单", "", job.id) +
            btn("results", "查看验收", "", job.id) +
            (["failed", "pr_failed", "interrupted"].includes(job.status)
              ? btn("rerun", "重试", "", job.id)
              : "") +
            (!job.delivering &&
            !job.stopping &&
            (job.status === "queued" ||
              (job.status === "running" &&
                ["plan", "build"].includes(job.action)))
              ? btn(
                  "stopJob",
                  job.status === "queued" ? "取消排队" : "请求停止",
                  "",
                  job.id,
                )
              : "") +
            "</div>" +
            usageTable(job.usage) +
            "<h3>阶段事件</h3>" +
            job.events
              .slice()
              .reverse()
              .map(
                ([t, e]) =>
                  '<div class="event"><code>' +
                  esc(t) +
                  "</code><span>" +
                  esc(e) +
                  "</span></div>",
              )
              .join(""),
          pill(job.status),
        )
      : empty("等待任务")) +
    "</div>"
  );
}
const statesCN = {
  pending: "等待审批",
  rejected: "已驳回",
  submitted: "已提交",
  unknown: "触发待核对",
  in_progress: "运行中",
  failed: "未通过",
  success: "工作流成功",
};
function releases() {
  const projects = S.projects.filter(
    (p) => !releaseScope || releaseScope === p.repo,
  );
  const rows = S.releases.filter(
    (r) => !releaseScope || r.repo === releaseScope,
  );
  return (
    header(
      "发布中心",
      "本机版本与 GitHub Actions 发布记录",
      '<div class="actions">' +
        pick(
          "releaseScope",
          [["", "全部项目"], ...S.projects.map((p) => [p.repo, p.name])],
          releaseScope,
          "发布项目",
        ) +
        btn("proposal", "申请云端发布", "primary") +
        "</div>",
    ) +
    box(
      "环境与制品",
      projects
        .map((p) => {
          const r = p.deployment,
            c = r.current;
          return (
            '<section class="project env" data-project="' +
            esc(p.repo) +
            '"><div class="row"><h3>' +
            esc(p.name) +
            "</h3>" +
            btn("projectTickets", "关联工单", "", p.repo) +
            '</div><div class="record row"><div><b>本机　' +
            esc(c?.version || "未部署") +
            "</b>" +
            (c
              ? '<small><a target="_blank" rel="noopener" href="' +
                esc(r.url) +
                '">' +
                esc(r.url) +
                "</a> · " +
                esc(c.sha.slice(0, 12)) +
                "</small>"
              : "") +
            "<small>" +
            esc(r.error || p.hold || r.message || "等待验收") +
            "</small></div>" +
            (p.candidate && !r.busy
              ? btn("deploy", c ? "重新部署" : "部署", "primary")
              : r.busy
                ? "部署中"
                : "") +
            "</div>" +
            (p.eligible?.length && !r.busy
              ? "<details><summary>可部署的验收版本（" +
                p.eligible.length +
                "）</summary>" +
                p.eligible
                  .map(
                    (job) =>
                      '<div class="record row"><span>' +
                      esc(title(S.jobs.find((j) => j.id === job))) +
                      "<small>" +
                      esc(job) +
                      "</small></span>" +
                      btn("ship", "部署此版本", "", job) +
                      "</div>",
                  )
                  .join("") +
                "</details>"
              : "") +
            ["staging", "production"]
              .map((env) => {
                const run = rows.find(
                  (x) =>
                    x.repo === p.repo &&
                    x.environment === env &&
                    x.status === "success",
                );
                return (
                  '<div class="row record"><b>' +
                  (env === "staging" ? "预发" : "生产") +
                  "</b>" +
                  (run
                    ? "<code>" + esc(run.digest.slice(0, 22)) + "…</code>"
                    : "<small>未记录成功的工作流</small>") +
                  "</div>"
                );
              })
              .join("") +
            (r.history.length
              ? "<details><summary>本机部署历史（" +
                r.history.length +
                "）</summary>" +
                r.history
                  .map(
                    (h) =>
                      '<div class="record row"><span>' +
                      esc(h.at + " · " + h.action + " · " + h.version) +
                      "</span>" +
                      (h.evidence &&
                      p.candidate &&
                      !r.busy &&
                      h.version !== c?.version
                        ? btn("revertRelease", "回滚", "", h.version)
                        : "") +
                      "</div>",
                  )
                  .join("") +
                "</details>"
              : "") +
            "</section>"
          );
        })
        .join("") || empty("暂无项目"),
    ) +
    box(
      "云端发布审批",
      '<p class="sub">仅支持已接入发布协议的 GitHub 仓库。生产必须使用预发成功的同一制品。平台审批和健康检查由目标仓库执行。</p>' +
        rows
          .map(
            (r) =>
              '<div class="record"><div class="row"><b>' +
              esc(r.slug) +
              " · " +
              (r.environment === "staging" ? "预发" : "生产") +
              '</b><span class="pill">' +
              statesCN[r.status] +
              "</span></div><p>" +
              esc(r.reason) +
              "</p><code>" +
              esc(r.digest) +
              "</code><small>" +
              datestr(r.id) +
              " · " +
              esc(r.actor) +
              " · " +
              esc(r.file) +
              " · " +
              esc(r.approver || "未签署") +
              "</small><small>" +
              esc(r.note || "") +
              '</small><div class="actions"><a href="https://github.com/' +
              esc(r.slug) +
              "/actions" +
              (r.run ? "/runs/" + esc(r.run) : "") +
              '" rel="noopener" target="_blank">查看 GitHub ↗</a>' +
              (r.status === "pending"
                ? btn("decision", "驳回", "", r.id) +
                  btn("dispatch", "审批并触发", "primary", r.id)
                : ["submitted", "unknown", "in_progress"].includes(r.status)
                  ? btn("syncRelease", "核对运行结果", "", r.id)
                  : "") +
              "</div></div>",
          )
          .join("") +
        (rows.length ? "" : empty("尚未发起云端申请")),
    )
  );
}
function editFlow(focus) {
  const w = S.workflow;
  dialog(
    "配置工作流",
    '<small>保存后仅影响新规划。评审、人工批准和验收不可跳过。模型留空时使用工单默认模型。</small><label><input type="checkbox" id="investigate" ' +
      (w.stages.some((x) => x.name === "investigate") ? "checked" : "") +
      "> 缺陷修复先调查根因</label><label>最多开发轮次" +
      pick(
        "rounds",
        [1, 2, 3, 4].map((n) => [String(n), n + " 轮"]),
        String(w.rounds || 2),
        "轮次",
      ) +
      "</label>" +
      Object.entries(w.workers)
        .filter(([k]) => k !== "qa")
        .map(
          ([k, v]) =>
            "<details " +
            (focus === k ? "open" : "") +
            "><summary>" +
            esc(k) +
            "</summary>" +
            input("m-" + k, "模型", v.model, 90, false, false) +
            input("b-" + k, "角色职责", v.body, 3000, true) +
            Object.entries(w.defaults)
              .filter(([, x]) => x.worker === k)
              .map(([n, x]) =>
                input(
                  "p-" + n,
                  roleNames[n] + "指令",
                  w.stages.find((y) => y.name === n)?.prompt || x.prompt,
                  3000,
                  true,
                ),
              )
              .join("") +
            "</details>",
        )
        .join("") +
      input("reason", "变更原因"),
    "保存并启用",
    () =>
      post("workflow", {
        rev: w.rev,
        source: w.source,
        reason: val("reason"),
        rounds: Number(val("rounds")),
        investigate: $("#investigate").checked,
        agents: Object.fromEntries(
          Object.keys(w.workers)
            .filter((k) => k !== "qa")
            .map((k) => [k, { model: val("m-" + k), body: val("b-" + k) }]),
        ),
        prompts: Object.fromEntries(
          Object.keys(w.defaults)
            .filter((n) => n !== "verify")
            .map((n) => [n, val("p-" + n)]),
        ),
      }),
  );
}
async function studioAction(a, v) {
  const j = S.jobs.find((x) => x.id === v),
    doc = S.documents.find((x) => x.id === v),
    r = S.releases.find((x) => x.id === v);
  if (a === "ship") {
    const p = S.projects.find((x) => x.repo === j.repo),
      expected = p.deployment.current?.version || "";
    dialog(
      "发布已验收版本",
      "<p>" +
        esc(j.project) +
        " · " +
        esc(v) +
        "</p><p>从该工单基线与补丁重新构建、复验后切换本机版本。当前版本 " +
        esc(expected || "未部署") +
        "</p>",
      "确认部署",
      () => post("deploy", { id: v, expected }),
    );
  }
  if (a === "artifacts") {
    try {
      const rows = await get("trace/" + v);
      dialog(
        "阶段输入与产出",
        rows
          .map(
            (x, i) =>
              "<details " +
              (i === 0 ? "open" : "") +
              "><summary>" +
              esc(x.role + " · " + x.name) +
              "</summary><pre>" +
              esc(x.content) +
              "</pre></details>",
          )
          .join("") +
          "<small>展示当前版本可用的工单产物，每项最多一万字。</small>",
        "完成",
        () => modal.close(),
      );
    } catch (e) {
      toast(e.message);
    }
  }
  if (a === "resetFlow") {
    const w = S.workflow;
    dialog("恢复基础定义", input("reason", "恢复原因"), "确认恢复", () =>
      post("workflow", {
        rev: w.rev,
        source: w.source,
        reset: true,
        reason: val("reason"),
      }),
    );
  }
  if (a === "lane") {
    lane = Number(v);
    render();
  }
  if (a === "selectDoc") {
    docId = v;
    render();
  }
  if (a === "trace") {
    execId = v;
    page = 8;
    await refresh(true);
  }
  if (["openTicket", "results"].includes(a)) {
    id = v;
    filter = projectFilter = query = "";
    page = 0;
    tab = a === "results" || j?.hold || j?.status === "evidence" ? 2 : 0;
    await refresh(true);
    if (innerWidth < 740) $(".detail")?.scrollIntoView();
  }
  if (a === "stopJob")
    dialog(
      "停止任务",
      "<p>排队任务立即取消。运行中的步骤会先完成，已发生的用量仍计费。停止后可重试。</p>",
      "确认停止",
      () => post("stop", { id: j.id, generation: j.generation }),
    );
  if (a === "rerun")
    dialog(
      "重试执行",
      "<p>可能消耗模型用量或重试原来的草稿 PR。</p>",
      "确认重试",
      () => post("retry", { id: j.id }),
    );
  if (a === "docEdit") {
    dialog(
      doc ? "修订需求" : "新建需求",
      input("d-title", "需求标题", doc?.title, 100) +
        input("d-owner", "负责人", doc?.owner, 80) +
        "<label>优先级" +
        pick(
          "priority",
          ["P0", "P1", "P2"].map((x) => [x, x]),
          doc?.priority || "P1",
          "优先级",
        ) +
        "</label><label>项目模板" +
        pick(
          "docType",
          [
            ["static", "静态 Web"],
            ["vite", "Vite"],
            ["stack", "全栈应用"],
          ],
          doc?.type || "static",
          "项目模板",
        ) +
        "</label><label>已有项目" +
        pick(
          "existing",
          [
            ["", "选择项目或在下方填写路径"],
            ...S.projects.map((p) => [p.repo, p.name]),
          ],
          doc?.repo,
          "已有项目",
        ) +
        "</label>" +
        input("d-repo", "Git 仓库绝对路径", doc?.repo, 1024) +
        input("d-goal", "产品目标", doc?.goal, 2500, true) +
        input("d-scope", "范围与非目标", doc?.scope, 2500, true) +
        input("d-acceptance", "验收条件", doc?.acceptance, 3500, true),
      "保存需求",
      () => {
        docId = v;
        return post("document", {
          doc: v,
          rev: doc?.rev || 0,
          type: val("docType"),
          priority: val("priority"),
          ...Object.fromEntries(
            ["title", "owner", "repo", "goal", "scope", "acceptance"].map(
              (k) => [k, val("d-" + k)],
            ),
          ),
        });
      },
    );
    $("#existing").onchange = (e) => ($("#d-repo").value = e.target.value);
  }
  if (a === "convert")
    dialog(
      "创建关联工单",
      "<p>" +
        esc(doc.title) +
        " · V" +
        doc.rev +
        "。将调用 Codex 生成规格和原型。之后请在原工单继续修订。</p>",
      "生成规格",
      () => post("convert", { doc: v, rev: doc.rev }),
    );
  if (a === "editFlow") editFlow(v);
  if (a === "restoreFlow")
    dialog(
      "恢复工作流",
      "<p>恢复至 V" +
        (Number(v) + 1) +
        " 的配置。已有工单不受影响。</p>" +
        input("reason", "恢复原因"),
      "确认恢复",
      () =>
        post("workflow", {
          rev: S.workflow.rev,
          source: S.workflow.source,
          restore: Number(v),
          reason: val("reason"),
        }),
    );
  if (a === "proposal")
    dialog(
      "申请云端发布",
      "<p>仅登记申请。主分支工作流须接受 environment、digest 和 request_id 三个输入，运行名称为 factory- 加 request_id。</p><label>目标项目" +
        pick(
          "dest",
          S.projects.map((p) => [p.repo, p.name]),
          releaseScope,
          "目标项目",
        ) +
        "</label><label>环境" +
        pick(
          "environment",
          [
            ["staging", "预发"],
            ["production", "生产"],
          ],
          "staging",
          "环境",
        ) +
        "</label>" +
        input("slug", "GitHub 仓库（owner/repo）") +
        input("file", "工作流文件名", "release.yml") +
        input("digest", "制品摘要（sha256:…）") +
        input("actor", "申请人") +
        input("reason", "发布说明与验收依据", "", 500, true),
      "提交申请",
      () =>
        post("propose", {
          repo: val("dest"),
          ...Object.fromEntries(
            ["environment", "slug", "file", "digest", "actor", "reason"].map(
              (k) => [k, val(k)],
            ),
          ),
        }),
    );
  if (a === "decision")
    dialog(
      "驳回申请",
      input("note", "驳回原因", "", 500, true),
      "确认驳回",
      () =>
        post("reject", { release: v, expected: r.status, note: val("note") }),
    );
  if (a === "dispatch")
    dialog(
      "审批并触发 GitHub Actions",
      "<p>将真实触发 " +
        esc(r.slug) +
        " 的 " +
        esc(r.file) +
        "，环境 " +
        esc(r.environment) +
        "。审批人姓名仅作本机登记，真实身份审批需由 GitHub 环境保护。</p><pre>" +
        esc(r.digest) +
        "</pre>" +
        input("approver", "审批人") +
        input("confirm", "再次填写完整摘要"),
      "确认触发",
      () =>
        post("dispatch", {
          release: v,
          expected: r.status,
          approver: val("approver"),
          confirm: val("confirm"),
        }),
    );
  if (a === "syncRelease")
    dialog(
      "核对 GitHub 运行",
      "<small>请查找 factory-" +
        esc(r.key) +
        "</small>" +
        input("run", "GitHub 运行编号", r.run),
      "同步状态",
      () =>
        post("syncRelease", {
          release: v,
          expected: r.status,
          run: val("run"),
        }),
    );
}
document.addEventListener("change", (e) => {
  const k = e.target.id,
    v = e.target.value;
  if (k === "execScope") {
    execScope = v;
    execId = "";
  } else if (k === "releaseScope") releaseScope = v;
  else if (k === "overviewRepo") {
    overviewRepo = v;
    lane = -1;
  } else return;
  render();
});
