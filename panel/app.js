const $ = (s) => document.querySelector(s),
  main = $("main"),
  modal = $("dialog");
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icons = [
  "M3 4h18v16H3z M8 4v16M12 9h5M12 14h5",
  "M4 19V9M11 19V4M18 19v-7M2 20h20",
  "M4 11a8 8 0 0 1 15-3l2 3m0-6v6h-6M20 14a8 8 0 0 1-15 3l-2-3m0 6v-6h6",
  "M3 6h5m4 0h9M3 17h11m4 0h3M8 3h4v6H8zM14 14h4v6h-4z",
  "M12 4v16M4 12h16",
  "M3 6h6l2 2h10v12H3z",
];
const icon = (i) =>
  '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="' +
  icons[i] +
  '"/></svg>';
const names = [
  "工单中心",
  "成本与评测",
  "工厂改进",
  "设置",
  "项目管理",
  "工厂驾驶舱",
  "需求与知识",
  "智能体与流程",
  "执行中心",
  "发布中心",
];
const labels = {
  superseded: "已撤回",
  copied: "已接单",
  running: "运行中",
  queued: "排队中",
  planning: "生成中",
  review: "待确认",
  clarify: "待澄清",
  answered: "已答复",
  failed: "未通过",
  passed: "已通过",
  evidence: "待实测签署",
  unverified: "待复验",
  pr_failed: "PR 未创建",
  applied: "已应用",
  interrupted: "已中断",
  verified: "复验通过",
};
const tabs = ["需求规格", "开发进度", "验收结果", "代码变更"];
let S,
  D,
  page = routeIndex(),
  tab = 0,
  id = "",
  query = "",
  filter = "",
  projectFilter = "",
  groupBy = "repo",
  busy = false,
  timer,
  seq = 0;
const pill = (s) =>
  '<span class="pill ' + s + '">' + esc(labels[s] || s) + "</span>";
const btn = (a, t, style = "", v = "") =>
  '<button class="' +
  style +
  '" data-act="' +
  a +
  '" data-val="' +
  esc(v) +
  '">' +
  t +
  "</button>";
const fmt = (n) => (n == null ? "—" : n.toLocaleString("zh-CN"));
const money = (n) => (n == null ? "未定价" : "$" + n.toFixed(4));
function toast(t) {
  $("#toast").textContent = t;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 4400);
}
async function get(url, body, retry = true) {
  const r = await fetch(
    "/api/" + url,
    body
      ? {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Factory": $("meta[name=csrf]").content,
          },
          body: JSON.stringify(body),
        }
      : {},
  );
  const x = await r.json();
  if (r.status === 403 && x.code === "stale_session" && body && retry) {
    const session = await get("session");
    $("meta[name=csrf]").content = session.token;
    return get(url, body, false);
  }
  if (!r.ok) {
    const error = new Error(x.error || "请求失败（HTTP " + r.status + "）");
    if (r.status === 409 && x.code === "pending_delivery") error.job = x.job;
    throw error;
  }
  return x;
}
async function post(op, data = {}) {
  if (busy) return;
  busy = true;
  try {
    const x = await get("action", { op, ...data });
    modal.close();
    if (
      x.id &&
      (!["deploy", "revertRelease"].includes(op) || ![4, 9].includes(page))
    ) {
      id = x.id;
      page = 0;
      query = "";
      filter = "";
      if (["create", "bench"].includes(op)) projectFilter = "";
      tab = ["deploy", "revertRelease"].includes(op)
        ? 4
        : ["approve", "retry", "bench"].includes(op)
          ? 1
          : 0;
    }
    await refresh(true);
    toast(
      op === "saveProject"
        ? "项目约定已保存"
        : op === "settings"
          ? "已保存设置"
          : op === "apply"
            ? "已应用补丁"
            : op === "rule"
              ? "后续新工单将使用更新后的规则"
              : "操作已受理",
    );
  } catch (e) {
    if (modal.open && e.job && op === "create") {
      $("#err").textContent = e.message;
      const save = document.createElement("button");
      save.type = "button";
      save.textContent = "仅提交上次交付到本地并生成规格";
      save.onclick = () => {
        if ($("#repo").value !== data.repo || $("#type").value !== data.type) {
          $("#err").textContent = "项目已更换，请重新生成规格。";
          return;
        }
        post("create", { ...data, task: $("#task").value, checkpoint: e.job });
      };
      $("#err").append(document.createElement("br"), save);
    } else if (modal.open) $("#err").textContent = e.message;
    else toast(e.message);
  } finally {
    busy = false;
  }
}
function title(j) {
  const t = j.task.split("\n")[0];
  return t.length > 32 ? t.slice(0, 32) + "…" : t;
}
function date(j) {
  if (j.id === "console") return "控制台";
  return /^\d{8}-/.test(j.id)
    ? j.id.slice(4, 6) +
        "/" +
        j.id.slice(6, 8) +
        " " +
        j.id.slice(9, 11) +
        ":" +
        j.id.slice(11, 13)
    : "示例";
}
function header(t, sub, action = "") {
  return (
    '<div class="row intro"><div><h1>' +
    t +
    '</h1><div class="sub">' +
    sub +
    "</div></div>" +
    action +
    "</div>"
  );
}
function jobs(state = S) {
  return state.jobs.filter(
    (j) =>
      (!projectFilter || j.repo === projectFilter) &&
      (!filter || j.status === filter || j.kind === filter) &&
      [j.task, j.repo, j.id, ...(j.priorIds || [])]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
}
function repoTitle(j) {
  return S.jobs.some(
    (other) => other.project === j.project && other.repo !== j.repo,
  )
    ? j.repo
    : j.project;
}
function list() {
  const groups = new Map();
  for (const job of jobs()) {
    const key = job[groupBy];
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(job);
  }
  return (
    [...groups]
      .map(([key, items]) => {
        const name =
          groupBy === "repo" ? repoTitle(items[0]) : labels[key] || key;
        return (
          '<div class="ticketGroup"><span title="' +
          esc(key) +
          '">' +
          esc(name) +
          "</span><small>" +
          items.length +
          "</small></div>" +
          items
            .map((j) =>
              btn(
                "job",
                '<div class="row">' +
                  pill(j.status) +
                  "<small>" +
                  (j.version > 1 ? "V" + j.version + " · " : "") +
                  date(j) +
                  "</small></div><b>" +
                  esc((j.kind === "benchmark" ? "评测 · " : "") + title(j)) +
                  "</b>" +
                  (groupBy === "status"
                    ? '<div class="sub">' +
                      icon(5) +
                      esc(repoTitle(j)) +
                      "</div>"
                    : ""),
                "job " + (id === j.id ? "current" : ""),
                j.id,
              ),
            )
            .join("")
        );
      })
      .join("") || '<div class="empty">没有匹配的工单</div>'
  );
}
function options(rows, value) {
  return rows
    .map(
      ([v, t]) =>
        '<option value="' +
        esc(v) +
        '" ' +
        (v === value ? "selected" : "") +
        ">" +
        esc(t) +
        "</option>",
    )
    .join("");
}
function filters() {
  const repos = new Map(S.jobs.map((j) => [j.repo, repoTitle(j)]));
  const scope = S.jobs.filter(
    (j) => !projectFilter || j.repo === projectFilter,
  );
  const counts = (v) =>
    scope.filter((j) => j.status === v || j.kind === v).length;
  return (
    '<div class="ticketFilters"><select aria-label="筛选项目" id="projectFilter">' +
    options(
      [
        ["", "全部项目 · " + S.jobs.length],
        ...[...repos].map(([key, name]) => [
          key,
          name + " · " + S.jobs.filter((j) => j.repo === key).length,
        ]),
      ],
      projectFilter,
    ) +
    '</select><select aria-label="筛选状态" id="filter">' +
    options(
      [
        ["", "全部状态 · " + scope.length],
        ...Object.entries({ ...labels, benchmark: "评测" }).map(
          ([key, label]) => [key, label + " · " + counts(key)],
        ),
      ],
      filter,
    ) +
    "</select></div>" +
    '<div class="row ticketSort"><span>分组</span><div>' +
    btn("group", "按项目", groupBy === "repo" ? "chosen" : "", "repo") +
    btn("group", "按状态", groupBy === "status" ? "chosen" : "", "status") +
    "</div></div>"
  );
}
function board() {
  return (
    header(
      "工单中心",
      S.jobs.filter((j) => ["review", "clarify"].includes(j.status)).length +
        " 张待处理 · " +
        S.jobs.filter((j) => j.status === "queued").length +
        " 张排队中",
      btn("new", icon(4) + "新建工单", "primary"),
    ) +
    '<div class="board"><aside class="card queue"><div class="queuehead"><input id="search" aria-label="搜索工单" placeholder="搜索需求、项目或编号" value="' +
    esc(query) +
    '">' +
    filters() +
    '</div><div class="joblist">' +
    list() +
    '</div></aside><div class="card detail">' +
    detail() +
    "</div></div>"
  );
}
async function filterSelection() {
  ++seq;
  const matches = jobs();
  if (!matches.some((j) => j.id === id)) {
    id = matches[0]?.id || "";
    tab = 0;
    D = null;
  }
  $(".joblist").innerHTML = list();
  if (!D) {
    const selectedId = id;
    $(".detail").innerHTML = id
      ? '<p class="empty">正在加载工单</p>'
      : detail();
    if (id) {
      try {
        const selected = await get("job/" + id);
        if (page === 0 && selectedId === id && selected.id === id && !D) {
          D = selected;
          $(".detail").innerHTML = detail();
        }
      } catch (e) {
        toast(e.message);
      }
    }
  }
}
function versionPanel(j) {
  if (!j.history?.length) return "";
  return (
    '<details class="ticketVersions"><summary>需求版本 · 当前 V' +
    j.version +
    " · 查看历史</summary>" +
    j.history
      .map(
        (h, i) =>
          "<details><summary>V" +
          (i + 1) +
          " · " +
          esc(h.stamp) +
          "</summary>" +
          (h.prototype
            ? '<a target="_blank" rel="noopener" href="/prototype/' +
              encodeURIComponent(j.id) +
              "/" +
              (i + 1) +
              '.html">查看此版原型 ↗</a>'
            : "") +
          '<h3>需求与答复</h3><p class="spec">' +
          esc(h.task) +
          '</p><h3>规格或分析</h3><p class="spec">' +
          esc(h.spec || "未生成") +
          "</p>" +
          h.questions
            .map((q) => '<p class="spec">' + esc(q) + "</p>")
            .join("") +
          "</details>",
      )
      .reverse()
      .join("") +
    "</details>"
  );
}
function previewLinks(j) {
  const key = encodeURIComponent(j.id) + ".html";
  return (
    '<a href="/prototype/' +
    key +
    '" target="_blank" rel="noopener">独立打开 ↗</a><a download href="/download/' +
    key +
    '">下载 HTML</a>'
  );
}
function previewPanel(j) {
  return (
    '<section class="prototype"><div><h3>界面原型</h3><small>演示数据 · 版本 ' +
    esc(j.prototype) +
    '</small></div><div class="actions">' +
    previewLinks(j) +
    btn("preview", "预览交互", "primary") +
    "</div></section>"
  );
}
function showPrototype() {
  const review = D.status === "review";
  modal.classList.add("prototypeDialog");
  modal.innerHTML =
    '<div class="row"><div class="actions">' +
    btn("viewport", "桌面", "selected", "desktop") +
    btn("viewport", "手机", "", "mobile") +
    '</div><div class="actions">' +
    previewLinks(D) +
    btn("close", "关闭") +
    "</div></div>" +
    '<div class="stageWindow"><iframe title="原型窗口" src="/prototype/' +
    encodeURIComponent(D.id) +
    '.html"></iframe></div>' +
    (review ? '<div class="actions">' + reviewActions(D) + "</div>" : "");
  modal.showModal();
}
modal.addEventListener("close", () => {
  if (!modal.open) {
    modal.classList.remove("prototypeDialog");
    modal.replaceChildren();
  }
});
function projectsPage() {
  const deployed = S.projects.filter((p) => p.deployment.current).length;
  return (
    header(
      "项目管理",
      S.projects.length + " 个项目 · " + deployed + " 个已部署到本机",
    ) +
    S.projects
      .map((p) => {
        const r = p.deployment,
          c = r.current;
        const seen = new Set();
        const rows = r.history.map((h) => {
          const active = h.version === c?.version;
          const control = seen.has(h.version)
            ? ""
            : active
              ? "当前版本"
              : !r.busy && p.candidate
                ? btn("revertRelease", "回滚", "", h.version)
                : "";
          seen.add(h.version);
          return [
            esc(h.at),
            esc(h.action),
            "<code>" + esc(h.version) + "</code>",
            esc(h.job),
            esc(h.sha.slice(0, 10)),
            control,
          ];
        });
        const status = r.busy
          ? "部署中"
          : r.error
            ? "上次操作失败"
            : c
              ? "已部署"
              : "未部署";
        return (
          '<section class="card pad project" data-project="' +
          esc(p.repo) +
          '"><div class="row"><div><h2>' +
          esc(p.name) +
          ' <span class="pill ' +
          (r.busy ? "running" : r.error ? "failed" : c ? "passed" : "") +
          '">' +
          status +
          "</span></h2><small>" +
          esc(p.repo) +
          " · " +
          p.count +
          ' 张工单</small></div><div class="actions">' +
          btn("projectTickets", "查看工单", "", p.repo) +
          btn("knowledge", "项目知识库") +
          btn("projectRules", "项目约定") +
          (p.candidate && !r.busy
            ? btn("deploy", c ? "重新部署" : "部署最新验收版本", "primary")
            : "") +
          "</div></div>" +
          (p.hold
            ? '<p class="error">当前版本仅供历史查看，重新发布前需要复验。' +
              esc(p.hold) +
              "</p>"
            : "") +
          (c
            ? '<div class="releaseInfo"><div><small>当前版本</small><code>' +
              esc(c.version) +
              '</code></div><div><small>访问地址</small><a target="_blank" rel="noopener" href="' +
              esc(r.url) +
              '">' +
              esc(r.url) +
              " ↗</a></div><div><small>文件指纹</small><code>" +
              esc(c.sha.slice(0, 10)) +
              "</code></div><div><small>最近发布</small>" +
              esc(r.history[0]?.at || "切换中") +
              "</div></div>"
            : "") +
          (r.busy || r.error
            ? '<p class="spec">' + esc(r.message) + " " + esc(r.error) + "</p>"
            : !p.candidate
              ? '<p class="sub">' +
                (c ? "当前版本的验收工单不可用。" : "暂无可部署的正式工单。") +
                "</p>"
              : "") +
          (rows.length
            ? "<details " +
              (closedProjects.has(p.repo) ? "" : "open") +
              "><summary>部署历史 · " +
              rows.length +
              "</summary>" +
              table(
                ["时间", "发布方式", "版本", "来源工单", "文件指纹", "操作"],
                rows,
              ) +
              "</details>"
            : "") +
          "</section>"
        );
      })
      .join("") +
    (S.projects.length
      ? ""
      : '<p class="empty">创建工单后，项目会自动出现在这里。</p>')
  );
}
const closedProjects = new Set();
main.addEventListener(
  "toggle",
  (e) => {
    const project = e.target.closest(".project");
    if (project && e.target.isConnected)
      closedProjects[e.target.open ? "delete" : "add"](project.dataset.project);
  },
  true,
);
function reviewActions(j) {
  if (j.matrix?.conflict) return btn("revise", "调整范围或切换模板", "primary");
  if (j.plan?.questions?.length)
    return btn("revise", "回答问题并更新规格", "primary");
  if (j.rulesChanged) return btn("revise", "按新约定更新规格", "primary");
  return (
    btn("revise", "提出修改") + btn("approve", "确认规格并开发", "primary")
  );
}
function releasePanel(j) {
  const r = j.deployment,
    c = r.current;
  const label = c?.job === j.id ? "重新部署" : "部署本工单";
  const ready =
    j.passed && ["applied", "passed", "pr_failed"].includes(j.status);
  const link = c
    ? '<a class="action" href="' +
      esc(r.url) +
      '" target="_blank" rel="noopener">打开应用 ↗</a>'
    : "";
  const seen = new Set();
  const rows = r.history.map((h) => {
    const active = c?.version === h.version;
    const action = seen.has(h.version)
      ? ""
      : active
        ? "当前版本"
        : ready && !r.busy
          ? btn("revertRelease", "回滚", "", h.version)
          : "";
    seen.add(h.version);
    return [
      esc(h.at),
      esc(h.action),
      esc(h.job),
      "<code>" + esc(h.sha.slice(0, 10)) + "</code>",
      action,
    ];
  });
  return (
    '<div class="row"><h3>本机环境</h3><div class="actions">' +
    link +
    (ready && !r.busy ? btn("deploy", label, "primary") : "") +
    "</div></div>" +
    (c ? "<p>" + esc(r.url) + " · 当前工单 " + esc(c.job) + "</p>" : "") +
    '<p class="spec">' +
    (r.busy ? "进行中 · " : "") +
    esc(r.message) +
    (r.error ? "<br>" + esc(r.error) : "") +
    "</p>" +
    "<small>还原验收补丁 → 构建 → 浏览器复验 → 切换版本 → 首页检查</small>" +
    "<p>" +
    (ready
      ? "仅发布验收版本，工作目录的其他编辑不会上线。"
      : j.autoDeploy
        ? "验收通过后自动部署。"
        : "正式工单通过验收后可部署。") +
    "</p>" +
    "<h3>项目部署记录</h3>" +
    (rows.length
      ? table(["时间", "操作", "工单", "文件指纹", "版本"], rows)
      : '<p class="empty">首次部署成功后，版本会保存在这里。</p>')
  );
}
function detail() {
  if (!D)
    return (
      '<p class="empty">' +
      (S.jobs.length
        ? "没有匹配的工单，请调整筛选条件。"
        : "新建一张工单开始") +
      "</p>"
    );
  const j = D,
    s = j.status,
    p = j.plan;
  const audit = p?.workflow?.review;
  const stage =
    j.passed || s === "verified"
      ? 4
      : j.results.length || j.events.at(-1)?.[1].includes("浏览器")
        ? 3
        : j.action === "build"
          ? 2
          : p
            ? 1
            : 0;
  const flow = ["需求分析", "规格确认", "开发", "验收", "交付"]
    .map(
      (a, i) =>
        '<div class="stage ' +
        (i < stage ? "done" : stage === i ? "live" : "") +
        '"><span>' +
        (i < stage ? "✓" : i + 1) +
        "</span>" +
        a +
        "</div>",
    )
    .join("");
  let body = "";
  if (tab === 0) {
    body =
      j.task.length > 32
        ? "<details><summary>" +
          (j.version > 1 ? "本版需求与确认记录" : "原始需求") +
          '</summary><p class="spec">' +
          esc(j.task) +
          "</p></details>"
        : "";
    if (p)
      body +=
        '<h3>产品规格</h3><p class="spec">' +
        esc(p.spec) +
        "</p>" +
        (p.preserve
          ? '<h3>保留已有功能</h3><p class="spec">' +
            esc(
              [
                ...(p.preserve.features || []),
                ...(p.preserve.endpoints || []),
              ].join(" · "),
            ) +
            (p.preserve.news ? " · 独立检查数据更新与缓存" : "") +
            "</p>"
          : "") +
        "<h3>验收场景 · " +
        (p.cases.length +
          (p.preserve?.cases?.length || 0) +
          (audit?.cases?.length || 0)) +
        "</h3>" +
        [
          ...p.cases,
          ...(audit?.cases || []).map((c) => ({
            ...c,
            name: "独立 · " + c.name,
          })),
          ...(p.preserve?.cases || []).map((c) => ({
            ...c,
            name: "回归 · " + c.name,
          })),
        ]
          .map(
            (c, i) =>
              "<details><summary>" +
              esc(c.name) +
              "</summary><ol>" +
              c.steps
                .map(
                  ([op, ...args]) =>
                    "<li>" +
                    esc(
                      {
                        goto: "访问",
                        visible: "应该看见",
                        absent: "不应看见",
                        click: "点击",
                        fill: "填写",
                        value: "检查内容",
                        reload: "刷新",
                        check: "勾选",
                        press: "按键",
                      }[op] +
                        " " +
                        args.join(" → "),
                    ) +
                    "</li>",
                )
                .join("") +
              "</ol></details>",
          )
          .join("");
    else
      body +=
        '<div class="sub">' +
        esc(j.invalid || j.events.at(-1)?.[1] || "等待规格生成") +
        "</div>";
    if (j.prototype) body = previewPanel(j) + body;
    if (audit)
      body =
        '<section class="reviewNote"><small>OFS 0.1 · ' +
        esc(p.workflow.version.slice(0, 12)) +
        "</small><h3>独立需求评审 · " +
        esc(
          { pass: "通过", pending: "等待澄清", revise: "需修改" }[
            audit.verdict
          ],
        ) +
        '</h3><p class="spec">' +
        esc(audit.summary) +
        "</p>" +
        (audit.cases.length
          ? "<small>" +
            audit.cases.length +
            " 条独立场景将参与验收，首次开发不展示给开发模型。</small>"
          : "") +
        "</section>" +
        body;
    if (p?.workflow?.investigation)
      body =
        '<h3>故障分析</h3><p class="spec">' +
        esc(p.workflow.investigation) +
        "</p>" +
        body;
    const route = j.routing || p?.workflow?.triage;
    if (route)
      body =
        "<h3>" +
        esc(
          {
            change: "变更范围",
            bug: "故障修复",
            inquiry: "咨询答复",
            clarify: "需要澄清",
          }[route.route],
        ) +
        '</h3><p class="spec">' +
        esc(route.summary) +
        "</p>" +
        route.questions
          .map((q) => '<p class="spec">' + esc(q) + "</p>")
          .join("") +
        body;
    if (p?.projectRules)
      body =
        '<h3>本单项目约定</h3><p class="spec">' +
        esc(p.projectRules) +
        "</p>" +
        body;
    if (p?.questions?.length)
      body =
        "<h3>待确认问题 · 规格和原型为暂定方案</h3><ol>" +
        p.questions.map((q) => "<li>" + esc(q) + "</li>").join("") +
        "</ol>" +
        body;
    if (s === "review" && j.rulesChanged)
      body = '<p class="spec">项目约定已更新，请重新生成规格。</p>' + body;
    if (j.originalTask)
      body =
        '<h3>原始需求</h3><p class="spec">' +
        esc(j.originalTask) +
        "</p>" +
        body;
    if (j.rule) body += "<h3>当前改进规则</h3>" + esc(j.rule);
    body +=
      "<details><summary>项目与执行配置</summary><pre>" +
      esc(JSON.stringify(j.meta, null, 2)) +
      "</pre></details>";
  }
  if (tab === 1)
    body =
      "<h3>运行记录</h3>" +
      (j.activity
        ? '<div class="pill running">' + esc(j.activity) + "</div>"
        : "") +
      j.events
        .map(
          ([t, e]) =>
            '<div class="event"><code>' +
            esc(t) +
            "</code><span>" +
            esc(e) +
            "</span></div>",
        )
        .join("") +
      (!j.events.length ? '<p class="sub">旧工单没有实时事件记录</p>' : "") +
      usageTable(j.usage);
  if (tab === 2)
    body = j.results.length
      ? "<h3>浏览器验收 · " +
        j.results.filter((x) => !x.errors.length).length +
        " / " +
        j.results.length +
        " 项通过（含历史轮次）</h3>" +
        j.results
          .slice()
          .reverse()
          .map(
            (r) =>
              "<details><summary>" +
              (!r.errors.length ? "✓ " : "✕ ") +
              esc(r.name) +
              " · " +
              r.width +
              " px</summary><small>" +
              esc(r.folder) +
              "</small>" +
              (r.errors.length
                ? "<pre>" + esc(r.errors.join("\n")) + "</pre>"
                : "") +
              '<img loading="lazy" src="/shots/' +
              esc(j.id + "/" + r.folder + "/" + r.shot) +
              '"></details>',
          )
          .join("")
      : '<p class="empty">启动浏览器验收后，截图和结果会显示在这里。</p>';
  if (tab === 3)
    body = j.diff
      ? "<h3>候选补丁</h3><pre>" +
        esc(j.diff) +
        "</pre><small>最多预览 60,000 个字符</small>"
      : '<p class="empty">全部检查通过后生成补丁</p>';
  if (tab === 4) body = j.deployment ? releasePanel(j) : "";
  const m = j.matrix;
  if (m && tab === 2) {
    body =
      "<h3>逐项验收 · " +
      (m.ready ? "交付检查通过" : "尚未放行") +
      "</h3><small>" +
      (m.stack ? "全栈" : "前端") +
      " · 规格 " +
      esc(j.token) +
      (m.sha
        ? " · 补丁 " + esc(m.sha.slice(0, 12)) + " · " + esc(m.verifiedAt)
        : "") +
      "</small>" +
      table(
        ["编号", "必需项", "负责人", "方式", "结论"],
        m.rows.map((r) => [
          esc(r.id),
          esc(r.name),
          esc(r.owner),
          esc(r.method),
          esc(r.state) +
            (s === "evidence" && m.pending?.includes(r.id)
              ? btn("attest", "登记实测", "", r.id)
              : ""),
        ]),
      ) +
      Object.entries(m.signoffs || {})
        .map(
          ([k, v]) =>
            "<details><summary>" +
            esc(k + " · " + v.actor + " · " + v.at) +
            "</summary><pre>" +
            esc([v.environment, v.digest, v.report].join("\n")) +
            "</pre></details>",
        )
        .join("") +
      body;
  }
  if (m && (m.conflict || m.blocked) && [0, 2, 4].includes(tab))
    body =
      '<p class="error">交付已暂停 · ' +
      esc(m.conflict || m.blocked) +
      "</p>" +
      body;
  let actions = "";
  if (s === "evidence")
    actions =
      btn("tab", "查看待验收项", "primary", 2) + btn("revise", "退回修订");
  if (s === "failed" && j.kind === "job" && p)
    actions += btn("revise", "修订范围");
  if (s === "clarify" || s === "answered")
    actions = btn(
      "revise",
      s === "clarify" ? "回答并继续" : "补充需求",
      "primary",
    );
  if (s === "review" && p) actions = reviewActions(j);
  if (["failed", "interrupted", "pr_failed"].includes(s))
    actions += btn("retry", s === "pr_failed" ? "重试 PR" : "重试", "primary");
  if (j.kind === "job" && j.passed && ["passed", "pr_failed"].includes(s))
    actions += btn("apply", "应用补丁");
  if (
    j.deployment &&
    !j.stack &&
    j.passed &&
    tab !== 4 &&
    ["applied", "passed", "pr_failed"].includes(s)
  ) {
    const r = j.deployment;
    actions += btn(
      "tab",
      r.busy
        ? "部署中…"
        : r.error
          ? "部署失败"
          : r.current?.job === j.id
            ? "已部署 · 管理版本"
            : "部署到本机",
      "primary",
      4,
    );
  }
  if (j.pr && j.pr.startsWith("https://github.com/"))
    actions +=
      '<a class="action" href="' +
      esc(j.pr) +
      '" target="_blank" rel="noopener">查看 PR ↗</a>';
  if ((j.passed || s === "verified") && tab !== 2)
    actions += btn("tab", "查看验收", "", 2);
  return (
    '<div class="pad"><div class="row"><small>' +
    esc(j.project) +
    "　/　" +
    esc(j.id) +
    (j.version > 1 ? " · V" + j.version : "") +
    "</small>" +
    pill(s) +
    '</div><h2 class="title">' +
    esc(title(j)) +
    "</h2>" +
    versionPanel(j) +
    '<div class="flow">' +
    flow +
    '</div></div><div class="tabs">' +
    (j.deployment ? [...tabs, "部署"] : tabs)
      .map((t, i) => btn("tab", t, tab === i ? "selected" : "", i))
      .join("") +
    '</div><div class="pad">' +
    body +
    "</div>" +
    (actions ? '<div class="actions footer">' + actions + "</div>" : "")
  );
}
function table(head, rows) {
  return (
    '<div class="scroll"><table><thead><tr>' +
    head.map((t) => "<th>" + t + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (row) =>
          "<tr>" + row.map((t) => "<td>" + t + "</td>").join("") + "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
function usageTable(us) {
  return us.length
    ? table(
        ["模型", "环节", "Token", "估算"],
        us.map((u) => [esc(u.model), esc(u.role), fmt(u.total), money(u.usd)]),
      )
    : "";
}
function costPage() {
  const us = S.jobs.flatMap((j) => j.usage),
    bs = S.jobs.filter((j) => j.kind === "benchmark"),
    priced = us.filter((u) => u.usd != null);
  const sum = (arr, k) => arr.reduce((v, a) => v + (a[k] || 0), 0);
  const rows = [...new Set(us.map((u) => u.model))].map((m) => {
    const a = us.filter((u) => u.model === m),
      p = a.filter((u) => u.usd != null);
    return [
      esc(m),
      a.length,
      fmt(sum(a, "total")),
      a.some((u) => u.input_tokens != null) ? fmt(sum(a, "input_tokens")) : "—",
      a.some((u) => u.cached_input_tokens != null)
        ? fmt(sum(a, "cached_input_tokens"))
        : "—",
      a.some((u) => u.output_tokens != null)
        ? fmt(sum(a, "output_tokens"))
        : "—",
      money(p.length ? sum(p, "usd") : null),
    ];
  });
  return (
    header(
      "成本与评测",
      "按已记录的模型调用统计，估算金额不代表订阅账单。",
      btn("bench", icon(4) + "运行 Benchmark", "primary"),
    ) +
    '<div class="stack"><section class="card pad"><h2>模型用量</h2><div class="metric"><div>调用记录<b>' +
    us.length +
    "</b></div><div>总 Token<b>" +
    fmt(sum(us, "total")) +
    "</b></div><div>可估算金额<b>" +
    money(priced.length ? sum(priced, "usd") : null) +
    "</b></div><div>已计价记录<b>" +
    priced.length +
    " / " +
    us.length +
    "</b></div></div>" +
    table(
      ["模型", "调用", "总 Token", "输入", "其中缓存", "输出", "估算 USD"],
      rows,
    ) +
    '<p class="sub">旧日志仅有总量，分项不含旧记录。可在设置中填写每百万 Token 单价。</p></section><section class="card pad"><h2>Benchmark 记录</h2><p class="sub">同一批次使用相同的 Git 基线和验收场景。每行是一次独立运行，点击项目查看详情。</p>' +
    table(
      ["批次", "项目", "模型", "规则", "结果", "用时", "Token", "估算 USD"],
      bs.map((j) => [
        esc(j.group.slice(9)),
        btn("job", esc(j.project), "", j.id),
        esc(j.model || "Codex 默认"),
        esc(j.rule?.slice(0, 14) || "基线"),
        pill(j.status),
        j.seconds ? j.seconds + "s" : "—",
        j.usage.length ? fmt(sum(j.usage, "total")) : "—",
        money(
          j.usage.length && j.usage.every((u) => u.usd != null)
            ? sum(j.usage, "usd")
            : null,
        ),
      ]),
    ) +
    "</section></div>"
  );
}
function comparisons() {
  if (!S.comparisons?.length) return "";
  return (
    '<section class="card pad"><h2>规则对照结果</h2><small>单次样本只能作为线索，不能证明长期收益。</small>' +
    S.comparisons
      .map(
        (x, i) =>
          "<details open><summary>" +
          esc(x.project) +
          " · " +
          esc(x.group) +
          "</summary><p>" +
          esc(x.verdict) +
          '</p><p class="spec">' +
          esc(x.rule) +
          "</p>" +
          (x.passed ? btn("candidate", "审阅候选规则", "", i) : "") +
          "</details>",
      )
      .join("") +
    "</section>"
  );
}
function improve() {
  return (
    header(
      "工厂改进",
      "从失败的浏览器检查中归纳问题，用同一工单比较新旧开发规则。",
    ) +
    (S.definition?.error
      ? '<p class="error">工厂定义无效 · ' + esc(S.definition.error) + "</p>"
      : S.definition
        ? '<section class="card pad project"><div class="row"><h2>工厂定义</h2><span class="pill passed">OFS 0.1 · 本机子集</span></div><small>当前版本 ' +
          esc(S.definition.version.slice(0, 12)) +
          " · 新工单按此版本执行，已生成的规格保留原快照。</small>" +
          S.definition.stages
            .map(
              (x) =>
                "<details><summary>" +
                esc(x.name) +
                " · " +
                esc(x.worker) +
                '</summary><p class="spec">' +
                esc(x.prompt) +
                "</p><small>后续步骤 · " +
                esc(
                  Array.isArray(x.to)
                    ? x.to.map((y) => y.when + " → " + y.stage).join(" / ")
                    : x.to,
                ) +
                "</small></details>",
            )
            .join("") +
          "</section>"
        : "") +
    (Object.keys(S.measurements || {}).length
      ? '<section class="card pad project"><h2>按流程版本统计</h2><small>按工单当前版本计数，Token 累计包含历史修订。评审通过与实际交付分开统计。</small>' +
        table(
          [
            "版本",
            "工单",
            "仅答复",
            "要求修订",
            "评审通过",
            "验收通过",
            "Token",
          ],
          Object.entries(S.measurements).map(([key, m]) => [
            esc(key),
            m.total,
            m.answered,
            m.blocked,
            m.approved,
            m.passed,
            fmt(m.tokens),
          ]),
        ) +
        "</section>"
      : "") +
    comparisons() +
    '<div class="split" style="margin-top:16px"><section class="card pad"><h2>改进建议</h2>' +
    S.suggestions
      .map(
        (x, i) =>
          '<div class="pad"><small>匹配 ' +
          x.count +
          " 次失败 · " +
          esc(x.source) +
          '</small><p class="spec">' +
          esc(x.rule) +
          "</p><details><summary>查看失败证据</summary><pre>" +
          esc(x.error) +
          '</pre></details><div class="actions">' +
          btn("compare", "对照评测", "", i) +
          btn("edit", "审阅并启用", "primary", i) +
          "</div></div>",
      )
      .join("") +
    (!S.suggestions.length ? '<p class="empty">尚无失败样例</p>' : "") +
    '</section><section class="card pad"><h2>当前开发规则</h2><p class="spec">' +
    esc(S.settings.active || "使用默认开发指令") +
    "</p>" +
    btn("edit", "修改规则") +
    " " +
    btn("reset", "恢复默认") +
    '<h3 style="margin-top:26px">版本历史</h3>' +
    S.settings.rules
      .map(
        (v, i) =>
          "<details><summary>" +
          esc(v.at) +
          "</summary><p>" +
          esc(v.rule || "默认") +
          "</p>" +
          btn("rollback", "恢复此版本", "", i) +
          "</details>",
      )
      .reverse()
      .join("") +
    "</section></div>"
  );
}
function settings() {
  const g = S.github;
  return (
    header("设置", "本机运行 · 最多两张工单并发") +
    '<div class="split"><section class="card pad"><h2>模型与计价</h2><label>新工单模型<input id="model" placeholder="留空使用 Codex 默认模型" value="' +
    esc(S.settings.default) +
    '"></label><label>计价模型名<input id="rateName" placeholder="例如 Codex 默认" value="' +
    esc(
      Object.keys(S.settings.rates)[0] || S.settings.default || "Codex 默认",
    ) +
    '"></label><p class="sub">每百万 Token 的美元单价，全部留空则不新增价格。历史记录按最新单价重算。</p><div class="row">' +
    ["输入", "缓存输入", "输出"]
      .map(
        (t, i) =>
          '<label style="flex:1">' +
          t +
          '<input type="number" min="0" step="any" id="rate' +
          i +
          '"></label>',
      )
      .join("") +
    "</div>" +
    btn("save", "保存设置", "primary") +
    table(
      ["模型", "输入", "缓存", "输出"],
      Object.entries(S.settings.rates).map(([m, v]) => [esc(m), ...v]),
    ) +
    '</section><section class="card pad"><h2>GitHub 连接</h2><p class="spec">' +
    esc(g.message) +
    "</p>" +
    (g.busy
      ? '<a href="https://github.com/login/device" target="_blank" rel="noopener">打开 GitHub 设备授权 ↗</a>'
      : btn("login", g.connected ? "重新连接" : "连接 GitHub")) +
    '<p class="sub" style="margin-top:20px">仅对有 GitHub origin 的仓库提供自动草稿 PR。在确认规格时按单启用。默认分支必须与工单基线一致，不会自动合并。</p></section></div>'
  );
}
function rates() {
  const r = S.settings.rates[$("#rateName").value] || [];
  for (let i = 0; i < 3; i++) $("#rate" + i).value = r[i] ?? "";
}
function render() {
  $("nav").innerHTML = navigation();
  const hash = "#" + routes[page];
  if (location.hash !== hash)
    history.replaceState(null, "", location.pathname + hash);
  main.innerHTML = [
    board,
    costPage,
    improve,
    settings,
    projectsPage,
    overview,
    product,
    workflow,
    execution,
    releases,
  ][page]();
  $("nav .selected")?.setAttribute("aria-current", "page");
  if (page === 3) rates();
}
let deployLink = new URLSearchParams(location.search).get("deploy");
async function refresh(force = false) {
  const marker = ++seq;
  try {
    const s = await get("state");
    if (
      deployLink &&
      s.jobs.some((j) => j.kind === "job" && j.id === deployLink)
    ) {
      page = 0;
      id = deployLink;
      tab = 4;
      deployLink = null;
    }
    const matching = jobs(s);
    const target =
      matching.find((j) => j.id === id || j.priorIds?.includes(id))?.id ||
      matching.find((j) => ["review", "clarify"].includes(j.status))?.id ||
      matching[0]?.id ||
      "";
    if (target !== id) tab = 0;
    const d = target && page === 0 ? await get("job/" + target) : null;
    if (marker !== seq) return;
    $("#health").textContent =
      "本地运行 · " +
      s.jobs.filter((j) => j.status === "running").length +
      " / " +
      s.workers;
    const changed = JSON.stringify([s, d]) !== JSON.stringify([S, D]);
    if (
      !force &&
      (modal.open ||
        (main.contains(document.activeElement) &&
          document.activeElement.matches("input,textarea,select")) ||
        (page === 3 &&
          S &&
          JSON.stringify(S.github) === JSON.stringify(s.github)))
    )
      return;
    S = s;
    D = d;
    id = target;
    if (force || changed) render();
  } catch (e) {
    $("#health").textContent = "连接中断";
    toast(e.message);
  }
}
function dialog(title, body, label, submit) {
  modal.innerHTML =
    '<div class="row"><h2>' +
    title +
    "</h2>" +
    btn("close", "关闭") +
    "</div><form>" +
    body +
    '<p id="err" class="error"></p><div class="actions" style="margin-top:20px"><button class="primary">' +
    label +
    "</button></div></form>";
  modal.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    submit();
  };
  modal.showModal();
}
function bench(candidate = "") {
  const jobs = S.jobs.filter(
    (j) =>
      j.kind !== "benchmark" &&
      j.id !== "console" &&
      (j.passed || j.status === "review"),
  );
  dialog(
    candidate ? "对照评测" : "运行 Benchmark",
    '<label>基准工单<select required id="source">' +
      jobs
        .map(
          (j) =>
            '<option value="' +
            esc(j.id) +
            '" ' +
            (j.id === "filter" ? "selected" : "") +
            ">" +
            esc(j.project + " · " + title(j)) +
            "</option>",
        )
        .join("") +
      '</select></label><label>模型名称<input id="models" value="' +
      esc(S.settings.default) +
      '" placeholder="留空使用 Codex 默认"></label><p class="sub">' +
      (candidate
        ? "同一模型运行两次，分别使用当前规则和候选规则。"
        : "用英文逗号分隔 1–3 个模型，每个模型独立运行一遍。") +
      " 会消耗模型额度，使用原配置执行项目命令，不创建 PR。</p><p>" +
      esc(candidate) +
      "</p>",
    "开始评测",
    () =>
      post("bench", {
        id: $("#source").value,
        models: candidate
          ? [$("#models").value, $("#models").value]
          : $("#models").value.split(","),
        candidate,
      }),
  );
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const a = b.dataset.act,
    v = b.dataset.val;
  if (a === "close") modal.close();
  await studioAction(a, v);
  if (a === "preview") showPrototype();
  if (a === "viewport") {
    $(".stageWindow").classList.toggle("mobile", v === "mobile");
    modal
      .querySelectorAll('[data-act="viewport"]')
      .forEach((el) => el.classList.toggle("selected", el === b));
  }
  if (modal.open && ["approve", "revise"].includes(a)) {
    modal.close();
    modal.classList.remove("prototypeDialog");
  }
  if (a === "group") {
    groupBy = v;
    render();
    return;
  }
  if (a === "projectTickets") {
    page = 0;
    projectFilter = v;
    filter = "";
    query = "";
    tab = 0;
    id = "";
    groupBy = "status";
    history.replaceState(null, "", location.pathname);
    await refresh(true);
    return;
  }
  if (a === "nav") {
    page = Number(v);
    window.scrollTo(0, 0);
    history.replaceState(
      null,
      "",
      location.pathname + (page === 4 ? "#projects" : ""),
    );
    await refresh(true);
  }
  if (a === "job") {
    id = v;
    tab = ["failed", "running", "pr_failed", "interrupted", "queued"].includes(
      S.jobs.find((x) => x.id === id)?.status,
    )
      ? 1
      : 0;
    page = 0;
    await refresh(true);
    if (innerWidth < 740) $(".detail").scrollIntoView({ behavior: "smooth" });
  }
  if (a === "tab") {
    tab = Number(v);
    $(".detail").innerHTML = detail();
  }
  if (a === "new")
    dialog(
      "新建工单",
      '<label>项目类型<select id="type"><option value="new">新建静态 Web 应用</option><option value="static">已有静态 Git 仓库</option><option value="vite">已有 Vite Git 仓库</option><option value="stack">全栈 Git 仓库 · FastAPI + PostgreSQL</option></select></label><label><span id="repoLabel">项目名称</span><input id="repo" required placeholder="my-app"></label><label>需求描述<textarea id="task" required placeholder="谁在什么情况下使用？希望看到什么结果？"></textarea></label><small>先由 Codex 分流。咨询只答复，变更需生成规格、原型并独立评审，通常调用 3 次模型，修复类可能多一次调查。确认后才开发。新项目将在工厂同级目录下初始化本地 Git 仓库。</small>',
      "生成规格",
      () =>
        post("create", {
          type: $("#type").value,
          repo: $("#repo").value,
          task: $("#task").value,
        }),
    );
  if (a === "attest") {
    const key = D.matrix.key;
    dialog(
      "登记预发实测 · " + esc(D.matrix.rows.find((r) => r.id === v).name),
      "<p>仅登记本机人工验收记录。生产发布需要单独授权。请核对补丁 " +
        esc(D.matrix.sha.slice(0, 12)) +
        '，不要填写凭据。</p><label>签署人<input id="actor" required></label><label>预发环境<input id="envName" required></label><label>制品摘要<input id="digest" required pattern="sha256:[0-9a-f]{64}"></label><label>报告位置与实测结论<textarea required id="report"></textarea></label>',
      "确认该项通过",
      () =>
        post("attest", {
          id,
          key,
          cap: v,
          actor: $("#actor").value,
          environment: $("#envName").value,
          digest: $("#digest").value,
          report: $("#report").value,
        }),
    );
  }
  if (a === "revise") {
    const questions = D.plan?.questions || D.routing?.questions || [];
    dialog(
      questions.length ? "确认业务规则" : "提出修改",
      questions
        .map(
          (q, i) =>
            "<label>" +
            esc(q) +
            '<textarea required id="answer' +
            i +
            '"></textarea></label>',
        )
        .join("") +
        (!D.matrix?.stack
          ? '<label><input id="stack" type="checkbox"> 切换全栈模板并重新评审（需要 Docker）</label>'
          : "") +
        "<label>修改意见<textarea " +
        (questions.length || D.rulesChanged ? "" : "required") +
        ' id="feedback"></textarea></label>在同一工单内保存历史版本，调用模型更新规格和原型。',
      "重新生成",
      () =>
        post("revise", {
          id,
          version: D.version,
          stack: !!$("#stack")?.checked,
          text: $("#feedback").value,
          answers: questions.map((_, i) => $("#answer" + i).value),
        }),
    );
  }
  if (a === "approve")
    dialog(
      "确认规格并开发",
      '<p class="spec">' +
        esc(D.plan.spec) +
        (D.plan.workflow
          ? "</p><p>" +
            esc(
              D.plan.workflow.definition.factory.blueprint.stages.review.gates
                .approval.prompt,
            ) +
            "</p><p>评审意见 · " +
            esc(D.plan.workflow.review.summary)
          : "") +
        (D.prototype
          ? "</p><p>本次确认包含界面原型 <code>" +
            esc(D.prototype) +
            "</code>。" +
            previewLinks(D)
          : "") +
        "</p><p>在独立副本运行项目命令与浏览器验收，会消耗模型额度。仅限可信项目。</p><pre>" +
        esc(JSON.stringify(D.meta.config, null, 2)) +
        "</pre>" +
        (D.matrix?.stack
          ? "<small>全栈应用须通过容器发布流程。</small>"
          : '<label><input type="checkbox" id="autoDeploy"> 验收通过后自动部署到本机，替换该项目当前版本</label>') +
        (D.remote && S.github.connected
          ? '<label><input type="checkbox" id="publish"> 通过后自动推送分支并在 ' +
            esc(D.remote) +
            " 创建草稿 PR</label>"
          : "<small>本单仅本地交付。自动 PR 需要 GitHub 连接和仓库 origin。</small>"),
      "开始开发",
      () =>
        post("approve", {
          id,
          token: D.token,
          autoDeploy: !!$("#autoDeploy")?.checked,
          publish: $("#publish")?.checked ? D.remote : "",
        }),
    );
  if (a === "retry")
    dialog(
      "重试工单",
      "<p>开发或规格重试会再次调用模型，PR 重试会尝试推送分支并创建草稿。</p>",
      "确认重试",
      () => post("retry", { id }),
    );
  const owner = b.closest(".project")?.dataset.project;
  const project = owner ? S.projects.find((x) => x.repo === owner) : null;
  if (a === "knowledge") {
    dialog(
      "项目知识库 · " + esc(project.name),
      '<h3>长期约定</h3><p class="spec">' +
        esc(
          project.rules ||
            "尚未填写，可从「项目约定」维护产品目标、业务规则与技术规范。",
        ) +
        "</p><h3>交付沿革</h3><small>按已应用工单归档。下一单只继承能与 Git 基线匹配的历史，部署版本以项目页为准。</small>" +
        ((project.knowledge || [])
          .map(
            (k) =>
              "<details><summary>" +
              esc(k.id) +
              (project.deployment.current?.job === k.id ? " · 当前部署" : "") +
              '</summary><p class="spec">' +
              esc(k.spec) +
              "</p><small>验收覆盖 · " +
              esc(k.features.join(" / ")) +
              "</small></details>",
          )
          .join("") || "<p>暂无已应用的交付。</p>"),
      "完成",
      () => modal.close(),
    );
  }
  if (a === "projectRules") {
    dialog(
      "项目约定 · " + esc(project.name),
      '<label>长期业务规则和开发规范<textarea id="projectText" maxlength="4000" placeholder="例如：沿用真实数据源，保留自动刷新。标题中英对照，列表和详情共用分类名称。">' +
        esc(project.rules) +
        "</textarea></label>" +
        (project.versions?.length
          ? '<label>恢复历史约定<select id="previousRules"><option value="">选择版本，保存后生效</option>' +
            project.versions
              .map(
                (r, i) =>
                  '<option value="' + i + '">' + esc(r.at) + "</option>",
              )
              .reverse()
              .join("") +
            "</select></label>"
          : "") +
        (project.knowledge.length
          ? '<label>从已交付规格提取候选约定<select id="suggestRules"><option value="">选择后可编辑，须人工保存</option>' +
            project.knowledge
              .map(
                (r, i) =>
                  '<option value="' + i + '">' + esc(r.id) + "</option>",
              )
              .join("") +
            "</select></label>"
          : "") +
        "<small>用于后续规格、原型和开发。待确认的旧规格需更新。不要填写密钥或敏感信息。</small>",
      "保存约定",
      () =>
        post("saveProject", {
          repo: owner,
          rules: $("#projectText").value,
          expected: project.rules,
        }),
    );
    if ($("#previousRules"))
      $("#previousRules").onchange = (e) =>
        ($("#projectText").value =
          e.target.value === ""
            ? project.rules
            : project.versions[e.target.value].rules);
    if ($("#suggestRules"))
      $("#suggestRules").onchange = (e) => {
        const k = project.knowledge[e.target.value];
        if (k)
          $("#projectText").value =
            project.rules +
            "\n沿用 " +
            k.id +
            " 的验收约定 · " +
            k.features.join("、");
      };
  }
  if (["deploy", "revertRelease"].includes(a)) {
    const r = project ? project.deployment : D.deployment,
      expected = r.current?.version || "",
      job = project ? project.candidate : id;
    const rollback = a === "revertRelease",
      target = rollback ? r.history.find((h) => h.version === v) : null;
    dialog(
      (rollback ? "回滚本机版本" : "部署到本机") +
        (project ? " · " + esc(project.name) : ""),
      "<p>" +
        (rollback
          ? "将恢复版本 " +
            esc(target.version) +
            "，来自工单 " +
            esc(target.job) +
            " 在 " +
            esc(target.at) +
            " 的发布文件。"
          : "将从工单 " +
            esc(job) +
            " 的验收补丁重新构建并复验。仅对可信项目执行。") +
        (r.current
          ? "将替换当前工单 " + esc(r.current.job) + " 的本机版本。"
          : "") +
        "不会修改仓库或回退业务数据。</p>",
      rollback ? "确认回滚" : "确认部署",
      () => post(a, { id: job, version: v, expected }),
    );
  }
  if (a === "apply")
    dialog(
      "应用补丁",
      "<p>将更新 " +
        esc(D.meta.repo) +
        " 中的文件，不会提交。</p><pre>" +
        esc(D.diff) +
        "</pre>",
      "确认应用",
      () => post("apply", { id }),
    );
  if (a === "bench") bench();
  if (a === "compare") bench(S.suggestions[v].rule);
  if (["edit", "reset", "rollback", "candidate"].includes(a)) {
    const rule =
      a === "candidate"
        ? S.comparisons[v].rule
        : a === "reset"
          ? ""
          : a === "rollback"
            ? S.settings.rules[v].rule
            : v === ""
              ? S.settings.active
              : S.suggestions[v].rule;
    dialog(
      "审核开发规则",
      '<label>下个新工单生效，留空恢复默认<textarea id="rule">' +
        esc(rule) +
        "</textarea></label><small>仅更新开发提示词，不修改验收标准。建议先运行对照评测。</small>",
      "确认启用",
      () => post("rule", { rule: $("#rule").value }),
    );
  }
  if (a === "login") post("login");
  if (a === "save") {
    const rates = { ...S.settings.rates },
      fields = [0, 1, 2].map((i) => $("#rate" + i).value);
    if (fields.some(Boolean)) {
      if (fields.some((x) => x === "" || Number(x) < 0))
        return toast("请填写三项非负单价");
      rates[$("#rateName").value.trim()] = fields.map(Number);
    }
    post("settings", { rates, model: $("#model").value.trim() });
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "search") {
    query = e.target.value;
    filterSelection();
  }
  if (e.target.id === "rateName") rates();
});
document.addEventListener("change", (e) => {
  if (["filter", "projectFilter"].includes(e.target.id)) {
    if (e.target.id === "filter") filter = e.target.value;
    else projectFilter = e.target.value;
    filterSelection();
    render();
  }
  if (e.target.id === "type") {
    const n = e.target.value === "new";
    $("#repoLabel").textContent = n ? "项目名称" : "Git 仓库绝对路径";
    $("#repo").placeholder = n ? "my-app" : "/path/to/project";
  }
});
window.addEventListener("hashchange", () => {
  page = routeIndex();
  refresh(true);
});
refresh(true);
setInterval(() => refresh(), 3000);
