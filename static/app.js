let currentSessionId = "session_" + Date.now();
let sessionsCache = [];
let uploadedDocs = [];

const CASUAL_TEXT_PATTERN =
  /^\s*(hi+|hey+|hello+|yo+|sup|what'?s up|whats up|watsup|wassup|how are you|how r u|gm|good morning|good evening|thanks|thank you|ok+|okay+|k|cool|just checking)\b[.!?]*$/i;

function isCasualText(text) {
  const cleaned = (text || "").trim();
  if (!cleaned) return false;
  return cleaned.split(/\s+/).length <= 6 && CASUAL_TEXT_PATTERN.test(cleaned);
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2400);
}

function formatNowTime(dateObj = new Date()) {
  return dateObj.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  });
}

function updateClock() {
  const now = new Date();
  const formatted =
    now.toLocaleDateString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    }) +
    ", " +
    now.toLocaleTimeString("en-US", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    });
  document.getElementById("headerDateTime").textContent = formatted;
}

function toggleTheme() {
  const isDark = document.body.classList.toggle("dark");
  document.getElementById("themeToggleBtn").textContent = isDark
    ? "Light mode"
    : "Dark mode";
}

function cleanTextForDisplay(raw) {
  if (!raw) return "";
  return raw
    .replace(/\\\[|\\\]/g, "")
    .replace(/\\text\{([^}]*)\}/g, "$1")
    .replace(/\*\*(.*?)\*\*/g, "$1")
    .replace(/`([^`]*)`/g, "$1")
    .trim();
}

function deriveTopic(messages) {
  const firstUser = messages.find(
    (m) => m.role === "user" && m.content && !isCasualText(m.content)
  );
  if (!firstUser) return "New Conversation";
  const line = firstUser.content.trim().split("\n")[0];
  return line.length > 68 ? line.slice(0, 68).trim() + "..." : line;
}

function extractSimpleSources(toolContent) {
  try {
    const parsed = JSON.parse(toolContent);
    const items = parsed.results || [];
    const names = [];
    for (const r of items) {
      const doc = (r.source_file || "").replace(/_/g, " ").trim();
      const page = r.page_number ? `Page ${r.page_number}` : "";
      const label = page ? `${doc} (${page})` : doc;
      if (label && !names.includes(label)) names.push(label);
    }
    return names.slice(0, 3);
  } catch {
    return [];
  }
}

function renderMessages(messages) {
  const area = document.getElementById("chatArea");
  area.innerHTML = "";
  document.getElementById("topicTitle").textContent = deriveTopic(messages);

  let pendingSources = [];
  let skipNextCasualAssistant = false;

  for (const m of messages) {
    if (m.role === "user" && m.content) {
      if (isCasualText(m.content)) {
        skipNextCasualAssistant = true;
        continue;
      }
      skipNextCasualAssistant = false;

      const turn = document.createElement("div");
      turn.className = "user-turn";

      const div = document.createElement("div");
      div.className = "msg-user";
      div.textContent = m.content;
      turn.appendChild(div);

      const timeEl = document.createElement("div");
      timeEl.className = "msg-time";
      timeEl.textContent = m.created_at ? `Sent at ${m.created_at}` : "Sent";
      turn.appendChild(timeEl);

      area.appendChild(turn);
    } else if (m.role === "tool" && m.content) {
      if (!skipNextCasualAssistant) {
        pendingSources = extractSimpleSources(m.content);
      }
    } else if (m.role === "assistant" && m.content) {
      if (skipNextCasualAssistant) {
        skipNextCasualAssistant = false;
        pendingSources = [];
        continue;
      }

      const wrap = document.createElement("div");
      wrap.className = "msg-assistant";

      const bodyText = document.createElement("div");
      bodyText.textContent = cleanTextForDisplay(m.content);
      wrap.appendChild(bodyText);

      if (pendingSources.length > 0) {
        const note = document.createElement("div");
        note.className = "source-note";
        note.textContent = "Sources: " + pendingSources.join(", ");
        wrap.appendChild(note);
        pendingSources = [];
      }

      const genTime = document.createElement("div");
      genTime.className = "msg-time";
      genTime.textContent = m.created_at
        ? `Generated at ${m.created_at}`
        : "Generated";
      wrap.appendChild(genTime);

      area.appendChild(wrap);
    }
  }
  area.scrollTop = area.scrollHeight;
}

async function loadSessions() {
  try {
    const res = await fetch("/sessions");
    if (!res.ok) return;
    const data = await res.json();
    sessionsCache = data.sessions || [];
    renderHistoryList();
  } catch {}
}

function renderHistoryList() {
  const q = (document.getElementById("searchInput").value || "").toLowerCase();
  const list = document.getElementById("historyList");
  list.innerHTML = "";

  const filtered = sessionsCache.filter((s) =>
    (s.title || "").toLowerCase().includes(q)
  );

  for (const s of filtered) {
    const btn = document.createElement("button");
    btn.className =
      "history-item" + (s.session_id === currentSessionId ? " active" : "");
    btn.addEventListener("click", () => selectSession(s.session_id));

    const t = document.createElement("div");
    t.className = "history-title";
    t.textContent = s.title || "Conversation";

    const d = document.createElement("div");
    d.className = "history-time";
    d.textContent = s.updated_at || "";

    btn.appendChild(t);
    btn.appendChild(d);
    list.appendChild(btn);
  }
}

async function selectSession(sid) {
  currentSessionId = sid;
  renderHistoryList();
  const res = await fetch(`/sessions/${encodeURIComponent(sid)}/history`);
  if (res.ok) {
    const data = await res.json();
    renderMessages(data.messages || []);
  }
}

function startNewChat() {
  currentSessionId = "session_" + Date.now();
  document.getElementById("topicTitle").textContent = "New Conversation";
  document.getElementById("chatArea").innerHTML = "";
  renderHistoryList();
}

function createThinkingIndicator(casual = false) {
  const box = document.createElement("div");
  box.className = "thinking-box";

  const dots = document.createElement("span");
  dots.className = "dots";
  dots.innerHTML = "<span></span><span></span><span></span>";

  const label = document.createElement("span");
  label.textContent = casual ? "Replying... 0s" : "Thinking... 0s";

  box.appendChild(dots);
  box.appendChild(label);

  const searchLines = [
    "Wait, searching in documents...",
    "Scanning your notes for relevant points...",
    "Checking document sections for an exact match...",
    "Looking through indexed files right now...",
  ];

  const formatLines = [
    "Wait, just I got things — I am formatting for you...",
    "Found solid details, putting the answer together...",
    "Organizing the points cleanly on your screen...",
    "Almost there, polishing the response...",
  ];

  let seconds = 0;
  let lastPool = "";
  let lastLine = "";

  function pickRandomFrom(poolKey, pool) {
    let candidates = pool;
    if (poolKey === lastPool && pool.length > 1) {
      candidates = pool.filter((item) => item !== lastLine);
    }
    const chosen = candidates[Math.floor(Math.random() * candidates.length)];
    lastPool = poolKey;
    lastLine = chosen;
    return chosen;
  }

  const intervalId = setInterval(() => {
    seconds += 1;

    if (casual) {
      label.textContent = `Replying... ${seconds}s`;
      return;
    }

    if (seconds < 3) {
      label.textContent = `Thinking... ${seconds}s`;
      return;
    }

    if (seconds % 2 === 1 || !lastLine) {
      if (seconds >= 8) {
        lastLine = pickRandomFrom("format", formatLines);
      } else {
        lastLine = pickRandomFrom("search", searchLines);
      }
    }

    label.textContent = `${lastLine} (${seconds}s)`;
  }, 1000);

  return {
    element: box,
    stop: () => clearInterval(intervalId),
    getElapsed: () => seconds,
  };
}

async function sendMessage() {
  const input = document.getElementById("messageInput");
  const sendBtn = document.getElementById("sendBtn");
  const text = input.value.trim();
  if (!text) return;

  const casualTurn = isCasualText(text);

  input.value = "";
  input.disabled = true;
  sendBtn.disabled = true;

  const area = document.getElementById("chatArea");
  if (!casualTurn && area.children.length === 0) {
    document.getElementById("topicTitle").textContent =
      text.length > 68 ? text.slice(0, 68).trim() + "..." : text;
  }

  const sentTimeStr = formatNowTime(new Date());

  let userTurn = null;
  if (!casualTurn) {
    userTurn = document.createElement("div");
    userTurn.className = "user-turn";

    const userDiv = document.createElement("div");
    userDiv.className = "msg-user";
    userDiv.textContent = text;
    userTurn.appendChild(userDiv);

    const sentTimeEl = document.createElement("div");
    sentTimeEl.className = "msg-time";
    sentTimeEl.textContent = `Sent at ${sentTimeStr}`;
    userTurn.appendChild(sentTimeEl);

    area.appendChild(userTurn);
  }

  const assistantWrap = document.createElement("div");
  assistantWrap.className = "msg-assistant";

  const thinking = createThinkingIndicator(casualTurn);
  assistantWrap.appendChild(thinking.element);
  area.appendChild(assistantWrap);
  area.scrollTop = area.scrollHeight;

  try {
    const res = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: currentSessionId,
        message: text,
        model: "qwen2.5:7b",
      }),
    });

    thinking.stop();
    const elapsed = thinking.getElapsed();
    const genTimeStr = formatNowTime(new Date());

    const data = await res.json();

    if (casualTurn) {
      assistantWrap.remove();
      if (!res.ok) {
        showToast(data.detail || "Unable to reply right now.");
      } else {
        showToast(cleanTextForDisplay(data.answer || "") || "Hey!");
      }
      await loadSessions();
      return;
    }

    assistantWrap.innerHTML = "";
    const answerText = document.createElement("div");
    if (!res.ok) {
      answerText.textContent =
        data.detail || "Unable to get a response right now.";
    } else {
      answerText.textContent =
        cleanTextForDisplay(data.answer || "") || "No response returned.";
    }
    assistantWrap.appendChild(answerText);

    const genMeta = document.createElement("div");
    genMeta.className = "msg-time";
    genMeta.textContent = `Generated at ${genTimeStr} (${elapsed}s)`;
    assistantWrap.appendChild(genMeta);

    await loadSessions();
  } catch {
    thinking.stop();
    if (casualTurn) {
      assistantWrap.remove();
      showToast("Connection error.");
    } else {
      assistantWrap.innerHTML = "";
      const errText = document.createElement("div");
      errText.textContent =
        "Connection error. Please check if the server is running.";
      assistantWrap.appendChild(errText);
    }
  } finally {
    input.disabled = false;
    sendBtn.disabled = false;
    input.focus();
    area.scrollTop = area.scrollHeight;
  }
}

async function uploadPdf(event) {
  const file = event.target.files[0];
  if (!file) return;
  const formData = new FormData();
  formData.append("file", file);
  showToast("Uploading document...");
  const res = await fetch("/ingest", { method: "POST", body: formData });
  if (res.ok) {
    if (!uploadedDocs.includes(file.name)) uploadedDocs.push(file.name);
    document.getElementById("docNames").textContent = uploadedDocs.join(", ");
    showToast("Document ready");
  } else {
    showToast("Upload failed");
  }
  event.target.value = "";
}

function shareChat() {
  const topic = document.getElementById("topicTitle").textContent;
  const blocks = [...document.querySelectorAll("#chatArea > div")].map((el) =>
    el.innerText.trim()
  );
  const transcript = `RaisingSky Tech — ${topic}\n\n` + blocks.join("\n\n");
  navigator.clipboard.writeText(transcript).then(() => {
    showToast("Conversation copied to clipboard");
  });
}

function downloadExport(fmt) {
  document.getElementById("downloadDropdown").classList.remove("open");
  const topic = encodeURIComponent(
    document.getElementById("topicTitle").textContent || "Conversation"
  );
  window.location.href = `/sessions/${encodeURIComponent(
    currentSessionId
  )}/export/${fmt}?topic=${topic}`;
}

async function deleteCurrentChat() {
  const res = await fetch(`/sessions/${encodeURIComponent(currentSessionId)}`, {
    method: "DELETE",
  });
  if (res.ok) {
    showToast("Conversation deleted");
    startNewChat();
    loadSessions();
  }
}

/* Variable Right Sidebar Width Dragging */
(function initSidebarResize() {
  const resizer = document.getElementById("sidebarResizer");
  const sidebar = document.getElementById("rightSidebar");
  let isResizing = false;

  resizer.addEventListener("mousedown", () => {
    isResizing = true;
    resizer.classList.add("active");
    document.body.style.cursor = "col-resize";
  });

  document.addEventListener("mousemove", (e) => {
    if (!isResizing) return;
    const newWidth = window.innerWidth - e.clientX;
    const clamped = Math.max(220, Math.min(520, newWidth));
    sidebar.style.width = `${clamped}px`;
  });

  document.addEventListener("mouseup", () => {
    if (!isResizing) return;
    isResizing = false;
    resizer.classList.remove("active");
    document.body.style.cursor = "";
  });
})();

document.getElementById("newChatBtn").addEventListener("click", startNewChat);
document.getElementById("searchInput").addEventListener("input", renderHistoryList);
document.getElementById("uploadPdfBtn").addEventListener("click", () => {
  document.getElementById("pdfFileInput").click();
});
document.getElementById("pdfFileInput").addEventListener("change", uploadPdf);
document.getElementById("themeToggleBtn").addEventListener("click", toggleTheme);
document.getElementById("shareBtn").addEventListener("click", shareChat);
document.getElementById("deleteBtn").addEventListener("click", deleteCurrentChat);
document.getElementById("sendBtn").addEventListener("click", sendMessage);
document.getElementById("messageInput").addEventListener("keydown", (event) => {
  if (event.key === "Enter") sendMessage();
});
document.getElementById("downloadBtn").addEventListener("click", (event) => {
  event.stopPropagation();
  document.getElementById("downloadDropdown").classList.toggle("open");
});
document.querySelectorAll("#downloadMenu .dropdown-item").forEach((item) => {
  item.addEventListener("click", () => downloadExport(item.dataset.format));
});
document.addEventListener("click", () => {
  document.getElementById("downloadDropdown").classList.remove("open");
});

updateClock();
setInterval(updateClock, 30000);
loadSessions();