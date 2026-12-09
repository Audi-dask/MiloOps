"use strict";

const messages = document.getElementById("messages");
const form = document.getElementById("chat-form");
const question = document.getElementById("question");
const send = document.getElementById("send");

function bubble(label, text) {
  const article = document.createElement("article");
  article.className = "chat-message";
  const title = document.createElement("strong");
  title.textContent = label;
  const body = document.createElement("div");
  body.className = "message-body";
  body.textContent = text;
  article.append(title, body);
  messages.append(article);
  return {article, body};
}

// Some compatible models still emit Markdown despite the plain-text instruction.
function renderAnswer(body, answer) {
  body.replaceChildren();
  for (const line of answer.split(/\r?\n/)) {
    const heading = /^#{1,6}\s+/.test(line);
    const row = document.createElement(heading ? "h3" : "p");
    const content = line.replace(/^#{1,6}\s+/, "").replace(/^[-*]\s+/, "• ");
    for (const part of content.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
      const bold = part.startsWith("**") && part.endsWith("**") && part.length > 4;
      const code = part.startsWith("`") && part.endsWith("`") && part.length > 2;
      if (bold || code) {
        const span = document.createElement(bold ? "strong" : "code");
        span.textContent = bold ? part.slice(2, -2) : part.slice(1, -1);
        row.append(span);
      } else {
        row.append(document.createTextNode(part));
      }
    }
    if (content.trim()) body.append(row);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = question.value.trim();
  if (!text || send.disabled) return;
  bubble("你", text);
  const reply = bubble("MiloOps", "正在查询并分析证据…");
  question.value = "";
  send.disabled = true;
  try {
    const response = await fetch("/api/chat", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question: text}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "诊断失败");
    renderAnswer(reply.body, result.answer);
    for (const item of result.evidence) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "查询 " + item.id + " · " + item.tool;
      const data = document.createElement("pre");
      data.textContent = JSON.stringify({参数: item.arguments, 结果: item.data}, null, 2);
      details.append(summary, data);
      reply.article.append(details);
    }
  } catch (error) {
    reply.body.textContent = error.message;
  } finally {
    send.disabled = false;
    question.focus();
  }
});
