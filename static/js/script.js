
const $ = id => document.getElementById(id);

const input = $("messageInput");
const send = $("sendButton");
const messagesBox = $("messages");
const welcome = $("welcome");
const historyBox = $("chatHistory");

let messages = [];
let chats = [];
let projects = [];
let currentChatId = null;
let isLoading = false;
let currentView = "chat";
let authMode = "login";
let selectedFiles = [];
let imageQuery = "";
let imagePage = 1;
let hasMoreImages = false;

const get = (key, fallback) => {
    try {
        return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
        return fallback;
    }
};

const put = (key, value) =>
    localStorage.setItem(key, JSON.stringify(value));

async function api(url, options = {}) {
    const response = await fetch(url, {
        credentials: "same-origin",
        ...options,
        headers: {
            ...(options.body instanceof FormData
                ? {}
                : { "Content-Type": "application/json" }),
            ...options.headers
        }
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(data.error || data.message || `Request failed (${response.status})`);
    }

    return data;
}

function showStatus(id, message, success = false) {
    const element = $(id);
    if (!element) return;

    element.textContent = message;
    element.style.color = success ? "#35c98b" : "#ff7777";
}

function showApp(loggedIn) {
    const auth = $("authScreen");
    const app = $("appShell");

    if (auth) auth.style.display = loggedIn ? "none" : "grid";
    if (app) app.style.display = loggedIn ? "" : "none";
}

function setAuthMode(mode) {
    authMode = mode;

    const nameField = $("authName");
    const submit = $("authSubmit");
    const title = $("authTitle");
    const registerTab = $("registerTab");
    const loginTab = $("loginTab");

    if (nameField) {
        nameField.style.display = mode === "register" ? "block" : "none";
    }

    if (submit) {
        submit.textContent = mode === "register" ? "Create account" : "Login";
    }

    if (title) {
        title.textContent = mode === "register" ? "Create your account" : "Welcome to JARVIS";
    }

    if (registerTab) registerTab.classList.toggle("active", mode === "register");
    if (loginTab) loginTab.classList.toggle("active", mode === "login");

    showStatus("authStatus", "");
}

async function submitAuth(event) {
    event.preventDefault();

    const name = $("authName")?.value.trim() || "";
    const email = $("authEmail")?.value.trim() || "";
    const password = $("authPassword")?.value || "";

    if (!email || !password || (authMode === "register" && !name)) {
        showStatus("authStatus", "Please fill in all required fields.");
        return;
    }

    try {
        const endpoint = authMode === "register"
            ? "/api/auth/register"
            : "/api/auth/login";

        await api(endpoint, {
            method: "POST",
            body: JSON.stringify({ name, email, password })
        });

        showApp(true);
        await initializeApp();
    } catch (error) {
        showStatus("authStatus", error.message);
    }
}

async function logout() {
    try {
        await api("/api/auth/logout", { method: "POST" });
    } catch (error) {
        console.error(error);
    }

    messages = [];
    chats = [];
    currentChatId = null;
    showApp(false);
}

async function checkLogin() {
    try {
        await api("/api/auth/me");
        showApp(true);
        await initializeApp();
    } catch {
        showApp(false);
    }
}

async function initializeApp() {
    await Promise.allSettled([
        loadChats(),
        loadMemory()
    ]);

    renderHistory();
    showView("chat");
}

function newChat() {
    currentChatId = null;
    messages = [];

    if (messagesBox) messagesBox.innerHTML = "";
    if (welcome) welcome.style.display = "";

    renderHistory();
    showView("chat");
    input?.focus();
}

async function loadChats() {
    try {
        const data = await api("/api/chats");
        chats = Array.isArray(data) ? data : (data.chats || []);
        renderHistory();
    } catch (error) {
        console.error("Chat history:", error);
    }
}

function renderHistory() {
    if (!historyBox) return;

    historyBox.innerHTML = "";

    chats.forEach(chat => {
        const item = document.createElement("button");
        item.className = "history-item";
        item.textContent = chat.title || "New chat";
        item.type = "button";

        item.addEventListener("click", () => openChat(chat.id));

        historyBox.appendChild(item);
    });
}

async function openChat(id) {
    try {
        const data = await api(`/api/chats/${encodeURIComponent(id)}`);

        currentChatId = id;
        messages = data.messages || [];

        if (messagesBox) messagesBox.innerHTML = "";
        if (welcome) welcome.style.display = "none";

        messages.forEach(message => {
            addMessage(message.role, message.content);
        });

        showView("chat");
    } catch (error) {
        alert(error.message);
    }
}

async function deleteChat(id) {
    try {
        await api(`/api/chats/${encodeURIComponent(id)}`, {
            method: "DELETE"
        });

        chats = chats.filter(chat => String(chat.id) !== String(id));

        if (String(currentChatId) === String(id)) {
            newChat();
        }

        renderHistory();
    } catch (error) {
        alert(error.message);
    }
}

function addMessage(role, content) {
    if (!messagesBox) return;

    const wrapper = document.createElement("div");
    wrapper.className = `message ${role === "user" ? "user-message" : "assistant-message"}`;

    const text = document.createElement("div");
    text.className = "message-content";
    text.textContent = content;

    wrapper.appendChild(text);
    messagesBox.appendChild(wrapper);

    messagesBox.scrollTop = messagesBox.scrollHeight;
}

function setLoading(loading) {
    isLoading = loading;

    if (send) send.disabled = loading;
    if (input) input.disabled = loading;
}

async function sendMessage() {
    const text = input?.value.trim();

    if ((!text && selectedFiles.length === 0) || isLoading) return;

    setLoading(true);

    try {
        let finalText = text || "Please analyze the attached documents.";

        // Analyze supported documents before sending the question.
        for (const file of selectedFiles) {
            const extension = file.name.split(".").pop().toLowerCase();

            if (!["txt", "pdf", "docx"].includes(extension)) {
                throw new Error(`${file.name}: Only TXT, PDF and DOCX are supported by the current analyzer.`);
            }

            const form = new FormData();
            form.append("file", file);
            form.append("question", text || "Summarize this document.");

            const result = await fetch("/api/files/analyze", {
                method: "POST",
                credentials: "same-origin",
                body: form
            });

            const data = await result.json();

            if (!result.ok) {
                throw new Error(data.error || "File analysis failed.");
            }

            finalText += `\n\nDocument: ${file.name}\nAnalysis: ${data.answer || data.result || data.analysis || JSON.stringify(data)}`;
        }

        messages.push({ role: "user", content: finalText });
        addMessage("user", text || `Attached ${selectedFiles.length} file(s)`);

        if (welcome) welcome.style.display = "none";

        input.value = "";
        clearAttachments();

        const response = await api("/api/chat", {
            method: "POST",
            body: JSON.stringify({
                messages: messages.slice(-30),
                chat_id: currentChatId
            })
        });

        const reply = response.reply || response.answer || "I couldn't generate a response.";

        if (response.chat_id) currentChatId = response.chat_id;

        messages.push({ role: "assistant", content: reply });
        addMessage("assistant", reply);

        await loadChats();

    } catch (error) {
        addMessage("assistant", `Error: ${error.message}`);
    } finally {
        setLoading(false);
        input?.focus();
    }
}

function showView(view) {
    currentView = view;

    document.querySelectorAll(".view").forEach(element => {
        element.style.display = "none";
    });

    const target = $(`${view}View`);
    if (target) target.style.display = "";

    document.querySelectorAll(".nav-item").forEach(item => {
        item.classList.toggle("active", item.dataset.view === view);
    });
}

async function loadMemory() {
    try {
        const data = await api("/api/memory");

        const memory = $("memoryText");
        if (memory) memory.value = data.memory || "";
    } catch (error) {
        console.error("Memory load:", error);
    }
}

async function saveMemory() {
    const memory = $("memoryText")?.value || "";

    try {
        await api("/api/memory", {
            method: "PUT",
            body: JSON.stringify({ memory })
        });

        showStatus("memoryStatus", "Memory saved successfully.", true);
    } catch (error) {
        showStatus("memoryStatus", error.message);
    }
}

async function searchImages(query, page = 1) {
    imageQuery = query;
    imagePage = page;

    const results = $("imageResults");
    if (!results) return;

    results.innerHTML = "<p>Searching images...</p>";

    try {
        const data = await api(
            `/api/images/search?q=${encodeURIComponent(query)}&page=${page}`
        );

        const images = data.images || [];
        hasMoreImages = Boolean(data.has_more);

        results.innerHTML = "";

        images.forEach(image => {
            const card = document.createElement("div");
            card.className = "image-card";

            const img = document.createElement("img");
            img.src = image.url || image.thumbnail || "";
            img.alt = image.title || query;
            img.loading = "lazy";

            const caption = document.createElement("p");
            caption.textContent = image.title || "Image";

            card.append(img, caption);
            results.appendChild(card);
        });

        if (!images.length) {
            results.textContent = "No images found.";
        }

        const label = $("imagePageLabel");
        if (label) label.textContent = `Page ${page}`;

        const previous = $("previousImages");
        const next = $("nextImages");

        if (previous) previous.disabled = page <= 1;
        if (next) next.disabled = !hasMoreImages;

    } catch (error) {
        results.textContent = error.message;
    }
}

function previousImagePage() {
    if (imagePage > 1) searchImages(imageQuery, imagePage - 1);
}

function nextImagePage() {
    if (hasMoreImages) searchImages(imageQuery, imagePage + 1);
}

function renderAttachments() {
    const preview = $("attachmentPreview");
    if (!preview) return;

    preview.innerHTML = "";

    selectedFiles.forEach((file, index) => {
        const chip = document.createElement("div");
        chip.className = "attachment-chip";

        const name = document.createElement("span");
        name.textContent = file.name;

        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.addEventListener("click", () => {
            selectedFiles.splice(index, 1);
            renderAttachments();
        });

        chip.append(name, remove);
        preview.appendChild(chip);
    });
}

function addAttachments(event) {
    const files = Array.from(event.target.files || []);

    for (const file of files) {
        if (file.size > 10 * 1024 * 1024) {
            alert(`${file.name} is larger than 10 MB.`);
            continue;
        }

        if (selectedFiles.length >= 5) {
            alert("Maximum 5 files allowed.");
            break;
        }

        selectedFiles.push(file);
    }

    renderAttachments();
    event.target.value = "";
}

function clearAttachments() {
    selectedFiles = [];
    renderAttachments();
}

async function performWebSearch(query) {
    const results = $("searchResults");
    if (!results) return;

    results.textContent = "Searching the web...";

    try {
        const data = await api(`/api/search?q=${encodeURIComponent(query)}`);
        const items = data.results || [];

        results.innerHTML = "";

        items.forEach(item => {
            const card = document.createElement("div");
            card.className = "search-result";

            const link = document.createElement("a");
            link.href = item.url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = item.title || item.url;

            const description = document.createElement("p");
            description.textContent = item.snippet || "";

            card.append(link, description);
            results.appendChild(card);
        });

        if (!items.length) results.textContent = "No results found.";

    } catch (error) {
        results.textContent = error.message;
    }
}

function startVoiceInput() {
    const SpeechRecognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        alert("Voice input is not supported in this browser.");
        return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = true;

    recognition.onresult = event => {
        let transcript = "";

        for (let i = event.resultIndex; i < event.results.length; i++) {
            transcript += event.results[i][0].transcript;
        }

        if (input) input.value = transcript;
    };

    recognition.onerror = event => {
        console.error("Voice input:", event.error);
    };

    recognition.start();
}

function speak(text) {
    if (!("speechSynthesis" in window)) return;

    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-IN";

    window.speechSynthesis.speak(utterance);
}

function toggleTheme() {
    document.body.classList.toggle("light");

    const theme = document.body.classList.contains("light")
        ? "light"
        : "dark";

    localStorage.setItem("jarvis-theme", theme);
}

function restoreTheme() {
    if (localStorage.getItem("jarvis-theme") === "light") {
        document.body.classList.add("light");
    }
}

function setupEvents() {
    $("authForm")?.addEventListener("submit", submitAuth);

    $("loginTab")?.addEventListener("click", () => setAuthMode("login"));
    $("registerTab")?.addEventListener("click", () => setAuthMode("register"));

    $("logoutButton")?.addEventListener("click", logout);
    $("newChatButton")?.addEventListener("click", newChat);

    send?.addEventListener("click", sendMessage);

    input?.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            sendMessage();
        }
    });

    $("saveMemory")?.addEventListener("click", saveMemory);
    $("loadMemory")?.addEventListener("click", loadMemory);

    $("previousImages")?.addEventListener("click", previousImagePage);
    $("nextImages")?.addEventListener("click", nextImagePage);

    $("attachButton")?.addEventListener("click", () => $("fileInput")?.click());
    $("fileInput")?.addEventListener("change", addAttachments);

    $("micButton")?.addEventListener("click", startVoiceInput);
    $("themeToggle")?.addEventListener("click", toggleTheme);

    document.querySelectorAll(".nav-item[data-view]").forEach(item => {
        item.addEventListener("click", () => showView(item.dataset.view));
    });

    document.querySelectorAll("[data-prompt]").forEach(item => {
        item.addEventListener("click", () => {
            if (input) input.value = item.dataset.prompt;
            sendMessage();
        });
    });
}

document.addEventListener("DOMContentLoaded", () => {
    restoreTheme();
    setupEvents();
    checkLogin();
});
