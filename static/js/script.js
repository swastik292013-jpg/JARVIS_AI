const $ = (id) => document.getElementById(id);
let user = null;
let currentChatId = null;
let messages = [];
let pendingFiles = [];
let imagePage = 1;
let imageQuery = "";
let authMode = "login";

async function api(url, options = {}) {
  const config = { credentials: "same-origin", ...options, headers: { ...(options.headers || {}) } };
  if (options.body && !(options.body instanceof FormData)) config.headers["Content-Type"] = "application/json";
  const response = await fetch(url, config);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function toast(message) { const el = $("toast"); el.textContent = message; el.classList.remove("hidden"); clearTimeout(toast.timer); toast.timer = setTimeout(() => el.classList.add("hidden"), 3200); }
function setAuthMode(mode) {
  authMode = mode;
  $("loginTab").classList.toggle("active", mode === "login");
  $("registerTab").classList.toggle("active", mode === "register");
  $("nameField").classList.toggle("hidden", mode !== "register");
  $("authName").required = mode === "register";
  $("authSubmit").textContent = mode === "login" ? "Login" : "Create account";
  $("authPassword").autocomplete = mode === "login" ? "current-password" : "new-password";
  $("authError").textContent = "";
}
function showApp() { $("authScreen").classList.add("hidden"); $("appShell").classList.remove("hidden"); }
function showAuth() { $("appShell").classList.add("hidden"); $("authScreen").classList.remove("hidden"); }
function updateAccount() { $("accountName").textContent = user.name; $("accountEmail").textContent = user.email; $("avatar").textContent = (user.name || "J").charAt(0).toUpperCase(); }
function escapeHTML(value) { return String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function addTextWithBreaks(parent, text) { const lines = String(text).split("\n"); lines.forEach((line, i) => { if (i) parent.append(document.createElement("br")); parent.append(document.createTextNode(line)); }); }
function renderContent(container, content) {
  const text = typeof content === "string" ? content : Array.isArray(content) ? content.map(p => p.type === "text" ? p.text : "[Image attachment]").join("\n") : "";
  const fence = /```([\w+#.-]*)[ \t]*\n?([\s\S]*?)```/g;
  let cursor = 0, match;
  while ((match = fence.exec(text)) !== null) {
    addTextWithBreaks(container, text.slice(cursor, match.index));
    const block = document.createElement("div"); block.className = "code-block";
    const head = document.createElement("div"); head.className = "code-block-header";
    const lang = document.createElement("span"); lang.textContent = match[1] || "CODE"; lang.className = "code-language";
    const copy = document.createElement("button"); copy.className = "copy-code-button"; copy.textContent = "Copy code";
    const codeText = match[2].replace(/\n$/, "");
    copy.addEventListener("click", async () => { try { await navigator.clipboard.writeText(codeText); copy.textContent = "Copied"; } catch { const area = document.createElement("textarea"); area.value = codeText; document.body.append(area); area.select(); document.execCommand("copy"); area.remove(); copy.textContent = "Copied"; } setTimeout(() => copy.textContent = "Copy code", 1500); });
    head.append(lang, copy); const pre = document.createElement("pre"); const code = document.createElement("code"); code.textContent = codeText; pre.append(code); block.append(head, pre); container.append(block); cursor = fence.lastIndex;
  }
  addTextWithBreaks(container, text.slice(cursor));
}
function renderMessage(message) {
  const row = document.createElement("article"); row.className = `message ${message.role === "user" ? "user-message" : "assistant-message"}`;
  const avatar = document.createElement("div"); avatar.className = "message-avatar"; avatar.textContent = message.role === "user" ? (user?.name || "U").charAt(0).toUpperCase() : "J";
  const body = document.createElement("div"); body.className = "message-body";
  const label = document.createElement("div"); label.className = "message-label"; label.textContent = message.role === "user" ? "YOU" : "JARVIS";
  const content = document.createElement("div"); content.className = "message-content"; renderContent(content, message.content);
  body.append(label, content); row.append(avatar, body); $("messages").append(row);
}
function renderAllMessages() { $("messages").innerHTML = ""; if (!messages.length) { $("messages").append($("welcome")); $("welcome").classList.remove("hidden"); } else { messages.forEach(renderMessage); } scrollMessages(); }
function scrollMessages() { $("messages").scrollTop = $("messages").scrollHeight; }
function showTyping(show) { $("typingIndicator").classList.toggle("hidden", !show); }
function showView(viewId) {
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active-view", v.id === viewId));
  document.querySelectorAll(".nav-item[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === viewId));
  $("sidebar").classList.remove("sidebar-open");
}
async function loadChats() {
  const data = await api("/api/chats"); const box = $("chatHistory"); box.innerHTML = "";
  data.chats.forEach(chat => { const button = document.createElement("button"); button.className = "history-item" + (chat.id === currentChatId ? " selected" : ""); button.textContent = chat.title || "New chat"; button.title = chat.title; button.addEventListener("click", () => openChat(chat.id)); box.append(button); });
}
async function newChat() {
  const data = await api("/api/chats", { method: "POST", body: "{}" }); currentChatId = data.chat.id; messages = []; pendingFiles = []; renderAllMessages(); renderAttachments(); await loadChats(); showView("chatView"); $("messageInput").focus();
}
async function openChat(id) {
  try { const data = await api(`/api/chats/${id}`); currentChatId = id; messages = data.chat.messages || []; renderAllMessages(); await loadChats(); showView("chatView"); }
  catch (e) { toast(e.message); }
}
function fileToDataURL(file) { return new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(file); }); }
function renderAttachments() { const box = $("attachmentPreview"); box.innerHTML = ""; pendingFiles.forEach((file, index) => { const chip = document.createElement("span"); chip.className = "attachment-chip"; chip.textContent = `${file.name} `; const remove = document.createElement("button"); remove.textContent = "×"; remove.type = "button"; remove.addEventListener("click", () => { pendingFiles.splice(index, 1); renderAttachments(); }); chip.append(remove); box.append(chip); }); }
async function sendMessage(textOverride = null) {
  const text = (textOverride ?? $("messageInput").value).trim(); if (!text && !pendingFiles.length) return;
  if (!currentChatId) { await newChat(); }
  const userParts = []; if (text) userParts.push({ type: "text", text });
  for (const file of pendingFiles) {
    if (file.type.startsWith("image/")) userParts.push({ type: "image_url", image_url: { url: await fileToDataURL(file) } });
    else {
      const form = new FormData(); form.append("file", file);
      const analyzed = await api("/api/files/analyze", { method: "POST", body: form });
      userParts.push({ type: "text", text: `\n\n[File: ${analyzed.filename}]\n${analyzed.text}` });
    }
  }
  const userMessage = { role: "user", content: userParts.length === 1 && userParts[0].type === "text" ? userParts[0].text : userParts };
  messages.push(userMessage); renderAllMessages(); $("messageInput").value = ""; pendingFiles = []; renderAttachments(); showTyping(true); $("sendButton").disabled = true;
  try {
    const data = await api("/api/chat", { method: "POST", body: JSON.stringify({ chat_id: currentChatId, messages }) });
    currentChatId = data.chat_id; messages.push({ role: "assistant", content: data.reply }); renderAllMessages(); await loadChats();
    // Remove base64 image data from the browser's in-memory history after this turn.
    messages = messages.map((m, i) => i === messages.length - 2 && Array.isArray(m.content) ? { ...m, content: m.content.map(p => p.type === "image_url" ? { type: "text", text: "[Image attachment]" } : p) } : m);
  } catch (e) { messages.pop(); renderAllMessages(); toast(e.message); }
  finally { showTyping(false); $("sendButton").disabled = false; $("messageInput").focus(); }
}
async function loadMemory() { const data = await api("/api/memory"); $("memoryText").value = data.memory || ""; }
async function initialize() {
  try { const data = await api("/api/auth/me"); if (!data.user) { showAuth(); return; } user = data.user; showApp(); updateAccount(); await loadChats(); await loadMemory(); const list = await api("/api/chats"); if (list.chats.length) await openChat(list.chats[0].id); else await newChat(); }
  catch (e) { showAuth(); }
}

$("loginTab").addEventListener("click", () => setAuthMode("login"));
$("registerTab").addEventListener("click", () => setAuthMode("register"));
$("authForm").addEventListener("submit", async e => { e.preventDefault(); $("authError").textContent = ""; const payload = { email: $("authEmail").value, password: $("authPassword").value }; if (authMode === "register") payload.name = $("authName").value; try { const data = await api(authMode === "login" ? "/api/auth/login" : "/api/auth/register", { method: "POST", body: JSON.stringify(payload) }); user = data.user; showApp(); updateAccount(); await loadChats(); await loadMemory(); const list = await api("/api/chats"); if (list.chats.length) await openChat(list.chats[0].id); else await newChat(); } catch (err) { $("authError").textContent = err.message; } });
$("newChat").addEventListener("click", () => newChat().catch(e => toast(e.message)));
$("chatForm").addEventListener("submit", e => { e.preventDefault(); sendMessage().catch(e => toast(e.message)); });
$("messageInput").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("chatForm").requestSubmit(); } });
$("attachButton").addEventListener("click", () => $("fileInput").click());
$("fileInput").addEventListener("change", e => { const incoming = Array.from(e.target.files || []); for (const file of incoming) { if (file.size > 8 * 1024 * 1024) { toast(`${file.name} is larger than 8 MB.`); continue; } if (pendingFiles.length >= 5) { toast("You can attach up to 5 files per message."); break; } pendingFiles.push(file); } renderAttachments(); e.target.value = ""; });

document.querySelectorAll(".nav-item[data-view]").forEach(button => button.addEventListener("click", () => { showView(button.dataset.view); if (button.dataset.view === "memoryView") loadMemory().catch(e => toast(e.message)); }));
document.querySelectorAll("[data-prompt]").forEach(button => button.addEventListener("click", () => sendMessage(button.dataset.prompt).catch(e => toast(e.message))));
$("saveMemory").addEventListener("click", async () => { try { await api("/api/memory", { method: "PUT", body: JSON.stringify({ memory: $("memoryText").value }) }); $("memoryStatus").textContent = "Saved."; toast("Memory saved."); } catch (e) { toast(e.message); } });
$("accountButton").addEventListener("click", () => $("accountMenu").classList.toggle("hidden"));
document.addEventListener("click", e => { if (!e.target.closest(".account-wrap")) $("accountMenu").classList.add("hidden"); });
$("logoutButton").addEventListener("click", async () => { try { await api("/api/auth/logout", { method: "POST", body: "{}" }); } finally { user = null; currentChatId = null; messages = []; showAuth(); } });
$("editProfile").addEventListener("click", async () => { const name = prompt("Enter your display name:", user.name); if (!name || !name.trim()) return; try { const data = await api("/api/profile", { method: "PUT", body: JSON.stringify({ name }) }); user = data.user; updateAccount(); toast("Profile updated."); } catch (e) { toast(e.message); } });
$("themeButton").addEventListener("click", () => { document.body.classList.toggle("light-theme"); localStorage.setItem("jarvis-theme", document.body.classList.contains("light-theme") ? "light" : "dark"); });
$("openSidebar").addEventListener("click", () => $("sidebar").classList.add("sidebar-open")); $("closeSidebar").addEventListener("click", () => $("sidebar").classList.remove("sidebar-open"));

$("imageSearchForm").addEventListener("submit", async e => { e.preventDefault(); imageQuery = $("imageQuery").value.trim(); imagePage = 1; $("imageResults").innerHTML = ""; await searchImages(false); });
async function searchImages(append) { if (!imageQuery) return; $("imageStatus").textContent = "Searching..."; $("loadMoreImages").classList.add("hidden"); try { const data = await api(`/api/images/search?q=${encodeURIComponent(imageQuery)}&page=${imagePage}`); data.images.forEach(image => { const card = document.createElement("article"); card.className = "image-card"; const link = document.createElement("a"); link.href = image.source || image.url; link.target = "_blank"; link.rel = "noopener noreferrer"; const img = document.createElement("img"); img.loading = "lazy"; img.src = image.thumbnail || image.url; img.alt = image.title || "Image result"; img.onerror = () => img.classList.add("image-failed"); link.append(img); const meta = document.createElement("div"); meta.className = "image-meta"; const title = document.createElement("b"); title.textContent = image.title || "Untitled"; const credit = document.createElement("small"); credit.textContent = `${image.creator || "Creator unknown"} · ${image.license || "License details"}`; meta.append(title, credit); card.append(link, meta); $("imageResults").append(card); }); $("imageStatus").textContent = `${data.images.length} results · ${data.provider}`; if (data.has_more && data.images.length) $("loadMoreImages").classList.remove("hidden"); } catch (e) { $("imageStatus").textContent = e.message; } }
$("loadMoreImages").addEventListener("click", () => { imagePage++; searchImages(true); });

$("webSearchForm").addEventListener("submit", async e => { e.preventDefault(); const q = $("webQuery").value.trim(); $("webStatus").textContent = "Searching..."; $("webResults").innerHTML = ""; try { const data = await api(`/api/search?q=${encodeURIComponent(q)}`); data.results.forEach(item => { const card = document.createElement("article"); card.className = "web-result"; const a = document.createElement("a"); a.href = item.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = item.title; const p = document.createElement("p"); p.textContent = item.snippet; const url = document.createElement("small"); url.textContent = item.url; card.append(a, p, url); $("webResults").append(card); }); $("webStatus").textContent = `${data.results.length} results found.`; } catch (err) { $("webStatus").textContent = err.message; } });

$("analyzeFileButton").addEventListener("click", async () => { const file = $("documentInput").files[0]; if (!file) { toast("Choose a document first."); return; } const form = new FormData(); form.append("file", file); $("fileStatus").textContent = "Analyzing..."; try { const data = await api("/api/files/analyze", { method: "POST", body: form }); $("fileOutput").textContent = data.text; $("fileOutput").classList.remove("hidden"); $("fileStatus").textContent = `Extracted text from ${data.filename}`; } catch (e) { $("fileStatus").textContent = e.message; } });

$("voiceButton").addEventListener("click", () => { const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition; if (!SpeechRecognition) { toast("Voice input is not supported in this browser."); return; } const recognition = new SpeechRecognition(); recognition.lang = "en-IN"; recognition.interimResults = false; recognition.onresult = e => { $("messageInput").value = `${$("messageInput").value} ${e.results[0][0].transcript}`.trim(); }; recognition.onerror = () => toast("Voice input failed. Check microphone permission."); recognition.start(); });

if (localStorage.getItem("jarvis-theme") === "light") document.body.classList.add("light-theme");
setAuthMode("login"); initialize();
