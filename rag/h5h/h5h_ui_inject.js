(async () => {
  const citations = [
    {n: 1, title: "2021 source 1", url: "http://example.test/1", text: "source 1", pub_date: "2021-09-06", date_source: "P1:pubdate", date_confidence: "high", validity: "valid"},
    {n: 2, title: "2021 source 2", url: "http://example.test/2", text: "source 2", pub_date: "2021-09-06", date_source: "P1:pubdate", date_confidence: "high", validity: "valid"},
    {n: 3, title: "2021 source 3", url: "http://example.test/3", text: "source 3", pub_date: "2021-09-06", date_source: "P1:pubdate", date_confidence: "high", validity: "valid"},
    {n: 4, title: "2014 source 4", url: "http://example.test/4", text: "source 4", pub_date: "2014-09-19", date_source: "P1:pubdate", date_confidence: "high", validity: "valid"},
    {n: 5, title: "2021 source 5", url: "http://example.test/5", text: "source 5", pub_date: "2021-09-06", date_source: "P1:pubdate", date_confidence: "high", validity: "valid"}
  ];
  const search = [
    {rank: 1, sha1: "valid", url: "http://example.test/1", title: "正常日期", pub_date: "2021-09-06", validity: "valid"},
    {rank: 2, sha1: "future", url: "http://example.test/2", title: "2029 标题", pub_date: "2030-01-01", validity: "suspect_future"},
    {rank: 3, sha1: "none", url: "http://example.test/3", title: "2021 回退", pub_date: null, validity: "none"},
    {rank: 4, sha1: "old", url: "http://example.test/4", title: "1999 旧页", pub_date: null, validity: "none"},
    {rank: 5, sha1: "bounded", url: "http://example.test/5", title: "2027 越界", pub_date: null, validity: "none"}
  ];

  showAnswered({status: "answered", answer: "申报截止至2021年9月30日。[1]", citations, evidence_count: 5, took_ms: 1, verification: {citation_support_rate: 1}});
  const sourceStale = Array.from(document.querySelectorAll("#answerSources .stale")).map(x => x.textContent);
  renderResults({results: search, took_ms: 0}, "H5h badge 测试");
  const searchYears = Array.from(document.querySelectorAll("#resultsList .year")).map(x => x.textContent);
  const searchInvalid = Array.from(document.querySelectorAll("#resultsList .date-invalid")).map(x => x.textContent);
  const maxYearChecks = {
    valid2026: maxYear({title: "2026 通知"}),
    old1999: maxYear({title: "1999 通知"}),
    future2027: maxYear({title: "2027 通知"}),
    embedded: maxYear({title: "编号12026"}),
    trailing: maxYear({title: "20261"}),
    valid2021: maxYear({title: "2021 通知"})
  };

  showAnswered({status: "answered", answer: "可核验答案。[1]", citations, evidence_count: 5, took_ms: 1, verification: {citation_support_rate: 1}});
  const answeredOk = !document.getElementById("answerPanel").hidden && document.getElementById("answerSources").querySelectorAll(".source-card").length === 5;
  const chip = document.querySelector("#answerText .cite-chip");
  if (chip) chip.click();
  const jumpOk = Boolean(document.getElementById("source-1") && document.getElementById("source-1").classList.contains("flash"));

  showRefused({status: "refused", reason: "generator_insufficient", citations, took_ms: 1});
  const refusedOk = document.getElementById("answerHeading").textContent === "未回答" && !document.getElementById("refusedSearch").hidden;
  document.getElementById("queryInput").value = "中国人民大学";
  document.getElementById("refusedSearch").click();
  const refusedSearchUrl = location.search;
  const refusedSearchOk = refusedSearchUrl.includes("mode=search") && refusedSearchUrl.includes("q=");

  await showDegraded({status: "degraded", reason: "model_unavailable", citations: []}, "中国人民大学");
  const degradedOk = document.getElementById("answerHeading").textContent === "生成服务不可用" && document.querySelectorAll("#resultsList .result-card").length > 0;

  document.querySelector('[data-mode="search"]').click();
  const searchModeOk = document.querySelector('[data-mode="search"]').getAttribute("aria-selected") === "true" && document.getElementById("submitButton").textContent === "搜索";
  document.querySelector('[data-mode="ask"]').click();
  const askModeOk = document.querySelector('[data-mode="ask"]').getAttribute("aria-selected") === "true" && document.getElementById("submitButton").textContent === "提问";
  const askNoteOk = document.getElementById("pageSubtitle").textContent.includes("最坏约 2 分钟");

  return JSON.stringify({
    sourceYears: Array.from(document.querySelectorAll("#answerSources .year")).map(x => x.textContent),
    sourceStale,
    stale5: sourceStale.filter(x => x.includes("5 年前")).length,
    stale12: sourceStale.filter(x => x.includes("12 年前")).length,
    searchYears,
    searchInvalid,
    maxYearChecks,
    answeredOk,
    jumpOk,
    refusedOk,
    refusedSearchUrl,
    refusedSearchOk,
    degradedOk,
    searchModeOk,
    askModeOk,
    askNoteOk
  });
})()
