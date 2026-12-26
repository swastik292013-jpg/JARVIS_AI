"use strict";

const $ = id => document.getElementById(id);

const input = $("messageInput");
const send = $("sendButton");
const messagesBox = $("messages");
const welcome = $("welcome");
const historyBox = $("chatHistory");

let messages = [];
let chats = [];
let currentChatId = null;
let isLoading = false;
let currentView = "chat";
let authMode = "login";
let selectedFiles = [];
let imageQuery = "";
let imagePage = 1;
let hasMoreImages = false;
let currentUser = null;
let languageMode = "hinglish";

const get = (key, fallback) => {
    try {
        return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
        return fallback;
    }
};

const put = (key, value) => {
    localStorage.setItem(key, JSON.stringify(value));
};

languageMode = get("jarvisLanguageMode", "hinglish");

async function api(url, options = {}) {
    const isForm = options.body instanceof FormData;

    const response = await fetch(url, {
        credentials: "same-origin",
        ...options,
        headers: {
            ...(isForm ? {} : { "Content-Type": "application/json" }),
            ...options.headers
        }
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(
            data.error || data.message || `Request failed (${response.status})`
        );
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

    const isRegister = mode === "register";
    const nameField = $("authName");
    const nameLabel = $("nameLabel");
    const password = $("authPassword");
    const submit = $("authSubmit");

    if (nameField) {
        nameField.hidden = !isRegister;
        nameField.style.display = isRegister ? "block" : "none";
        nameField.required = isRegister;
    }

    if (nameLabel) nameLabel.hidden = !isRegister;

    if (password) {
        password.autocomplete = isRegister ? "new-password" : "current-password";
    }

    if (submit) {
        submit.textContent = isRegister ? "Create account" : "Login to JARVIS";
    }

    $("registerTab")?.classList.toggle("active", isRegister);
    $("loginTab")?.classList.toggle("active", !isRegister);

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

    const submit = $("authSubmit");
    if (submit) {
        submit.disabled = true;
        submit.textContent = "Please wait...";
    }

    try {
        const endpoint = authMode === "register"
            ? "/api/auth/register"
            : "/api/auth/login";

        const authData = await api(endpoint, {
            method: "POST",
            body: JSON.stringify({ name, email, password })
        });

        currentUser = authData.user || null;
        updateAccountDetails();
        configureOwnerAccess();
        showApp(true);
        await initializeApp();

    } catch (error) {
        showStatus("authStatus", error.message);
    } finally {
        if (submit) submit.disabled = false;
        setAuthMode(authMode);
    }
}

async function checkLogin() {
    try {
        const data = await api("/api/auth/me");

        if (data.logged_in === true) {
            currentUser = data.user || null;
            updateAccountDetails();
            configureOwnerAccess();
            showApp(true);
            await initializeApp();
        } else {
            currentUser = null;
            showApp(false);
            setAuthMode("login");
        }

    } catch {
        showApp(false);
        setAuthMode("login");
    }
}

async function logout() {
    try {
        await api("/api/auth/logout", { method: "POST" });
    } catch (error) {
        console.error("Logout:", error);
    }

    messages = [];
    chats = [];
    currentChatId = null;
    selectedFiles = [];
    currentUser = null;
    updateAccountDetails();
    configureOwnerAccess();
    closeAccountMenu();

    showApp(false);
    setAuthMode("login");
}

async function initializeApp() {
    await Promise.allSettled([
        loadChats(),
        loadMemory()
    ]);

    renderHistory();
    showView("chat");

    // Restore the most recently updated saved conversation after reload/login.
    if (chats.length) {
        await openChat(chats[0].id);
    } else {
        newChat();
    }
}

function newChat() {
    currentChatId = null;
    messages = [];

    if (messagesBox) messagesBox.innerHTML = "";
    if (welcome) welcome.style.display = "";

    clearAttachments();
    renderHistory();
    showView("chat");

    input?.focus();
}

async function loadChats() {
    try {
        const data = await api("/api/chats");

        chats = Array.isArray(data)
            ? data
            : (Array.isArray(data.chats) ? data.chats : []);

        renderHistory();
        renderLibrary();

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
        item.type = "button";
        item.textContent = chat.title || "New chat";

        if (String(chat.id) === String(currentChatId)) {
            item.classList.add("active");
        }

        item.addEventListener("click", () => openChat(chat.id));

        historyBox.appendChild(item);
    });
}

function renderLibrary() {
    const library = $("libraryItems");
    if (!library) return;

    library.innerHTML = "";

    if (!chats.length) {
        library.textContent = "No saved conversations yet.";
        return;
    }

    chats.forEach(chat => {
        const row = document.createElement("div");
        row.className = "search-result";

        const title = document.createElement("button");
        title.className = "secondary";
        title.type = "button";
        title.textContent = chat.title || "New chat";

        title.addEventListener("click", () => openChat(chat.id));

        row.appendChild(title);
        library.appendChild(row);
    });
}

async function openChat(id) {
    try {
        const data = await api(`/api/chats/${encodeURIComponent(id)}`);

        const chat = data.chat || data;

        currentChatId = chat.id ?? id;
        messages = Array.isArray(chat.messages)
            ? chat.messages
            : (Array.isArray(data.messages) ? data.messages : []);

        if (messagesBox) messagesBox.innerHTML = "";
        if (welcome) welcome.style.display = "none";

        messages.forEach(message => {
            addMessage(message.role, message.content);
        });

        renderHistory();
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

        chats = chats.filter(
            chat => String(chat.id) !== String(id)
        );

        if (String(currentChatId) === String(id)) {
            newChat();
        }

        renderHistory();
        renderLibrary();

    } catch (error) {
        alert(error.message);
    }
}

function getMessageText(content) {
    if (typeof content === "string") return content;
    if (!Array.isArray(content)) return String(content ?? "");

    return content
        .filter(part => part && part.type === "text")
        .map(part => part.text || "")
        .join("\n");
}

function addMessage(role, content) {
    if (!messagesBox) return;

    const wrapper = document.createElement("div");
    wrapper.className = role === "user"
        ? "message user-message"
        : "message assistant-message";

    const text = document.createElement("div");
    text.className = "message-content";
    text.textContent = getMessageText(content);

    wrapper.appendChild(text);

    // Show a small indicator for multimodal messages without exposing data URLs.
    if (Array.isArray(content) && content.some(part =>
        part && (part.type === "image_url" || part.type === "input_image")
    )) {
        const imageNote = document.createElement("div");
        imageNote.className = "attachment-note";
        imageNote.textContent = "Image attachment";
        wrapper.appendChild(imageNote);
    }

    messagesBox.appendChild(wrapper);
    messagesBox.scrollTop = messagesBox.scrollHeight;
}

function fileToDataURL(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
        reader.readAsDataURL(file);
    });
}

function setLoading(loading) {
    isLoading = loading;

    if (send) send.disabled = loading;
    if (input) input.disabled = loading;

    if (send) {
        send.textContent = loading ? "…" : "↑";
    }
}

async function sendMessage() {
    const text = input?.value.trim() || "";
    const files = [...selectedFiles];

    if ((!text && files.length === 0) || isLoading) return;

    const documentExtensions = ["txt", "pdf", "docx"];
    const imageExtensions = ["png", "jpg", "jpeg", "webp"];
    const unsupported = files.find(file => {
        const extension = file.name.split(".").pop().toLowerCase();
        return !documentExtensions.includes(extension) &&
            !imageExtensions.includes(extension);
    });

    if (unsupported) {
        addMessage("assistant",
            `Unsupported file: ${unsupported.name}. Supported formats: TXT, PDF, DOCX, PNG, JPG, JPEG and WEBP.`);
        return;
    }

    setLoading(true);

    try {
        let finalText = text || (files.some(file =>
            imageExtensions.includes(file.name.split(".").pop().toLowerCase())
        ) ? "Please analyze the attached image(s)." : "Please analyze the attached document(s).");

        const imageParts = [];

        for (const file of files) {
            const extension = file.name.split(".").pop().toLowerCase();

            if (documentExtensions.includes(extension)) {
                const form = new FormData();
                form.append("file", file);
                form.append("question", text || "Summarize this document.");

                const result = await fetch("/api/files/analyze", {
                    method: "POST",
                    credentials: "same-origin",
                    body: form
                });

                const data = await result.json().catch(() => ({}));

                if (!result.ok) {
                    throw new Error(data.error || `${file.name}: document analysis failed.`);
                }

                const analysis = data.answer || data.result || data.analysis;
                if (!analysis) {
                    throw new Error(`${file.name}: the document analyzer returned no answer.`);
                }

                finalText += `\n\nDocument: ${file.name}\nAnalysis:\n${analysis}`;
                continue;
            }

            // Images must NOT be sent to /api/files/analyze.
            if (!file.type.startsWith("image/")) {
                throw new Error(`${file.name}: this file is not a supported image.`);
            }

            if (file.size > 5 * 1024 * 1024) {
                throw new Error(`${file.name}: images must be 5 MB or smaller.`);
            }

            const dataURL = await fileToDataURL(file);
            imageParts.push({
                type: "image_url",
                image_url: { url: dataURL }
            });
        }

        const userContent = imageParts.length
            ? [{ type: "text", text: finalText }, ...imageParts]
            : finalText;

        messages.push({
            role: "user",
            content: userContent
        });

        addMessage("user", userContent);

        if (welcome) welcome.style.display = "none";
        if (input) input.value = "";
        clearAttachments();

        const response = await api("/api/chat", {
            method: "POST",
            body: JSON.stringify({
                messages: messages.slice(-30),
                chat_id: currentChatId,
                language_mode: languageMode
            })
        });

        const reply = response.reply || response.answer;
        if (!reply) {
            throw new Error("JARVIS returned an empty response.");
        }

        if (response.chat_id) currentChatId = response.chat_id;

        messages.push({
            role: "assistant",
            content: reply
        });

        addMessage("assistant", reply);
        if (response.warning) {
            addMessage("assistant", `Notice: ${response.warning}`);
        }
        loadChats();

    } catch (error) {
        addMessage("assistant", `Error: ${error.message}`);
    } finally {
        setLoading(false);
        input?.focus();
    }
}

function showView(view) {
    const allowedViews = [
        "chat", "images", "library",
        "plugins", "memory", "more"
    ];

    if (!allowedViews.includes(view)) return;

    currentView = view;

    document.querySelectorAll(".view").forEach(element => {
        element.style.display = "none";
        element.classList.remove("active");
    });

    const target = $(`${view}View`);

    if (target) {
        target.style.display = "";
        target.classList.add("active");
    }

    document.querySelectorAll(".nav-item").forEach(item => {
        item.classList.toggle("active", item.dataset.view === view);
    });

    const titles = {
        chat: "JARVIS Assistant",
        images: "Image Search",
        library: "Library",
        plugins: "JARVIS Tools",
        memory: "JARVIS Memory",
        more: "More"
    };

    const title = $("topTitle");
    if (title) title.textContent = titles[view];

    const composer = $("composerSection");

    if (composer) {
        composer.style.display = view === "chat" ? "" : "none";
    }

    closeMobileMenu();
}

async function loadMemory() {
    try {
        const data = await api("/api/memory");

        const memory = $("memoryText");
        if (memory) memory.value = data.memory || "";

    } catch (error) {
        console.error("Memory load:", error);
        showStatus("memoryStatus", error.message);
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

function configureLanguageMode() {
    const selector = $("languageMode");
    if (!selector) return;
    selector.value = languageMode;
    selector.addEventListener("change", () => {
        languageMode = ["auto", "hinglish", "hindi", "english"].includes(selector.value)
            ? selector.value : "auto";
        put("jarvisLanguageMode", languageMode);
    });
}

async function searchImages(query, page = 1) {
    query = query.trim();

    if (!query) {
        showStatus("imageNotice", "Enter an image search query.");
        return;
    }

    imageQuery = query;
    imagePage = page;

    const results = $("imageResults");
    if (!results) return;

    results.textContent = "Searching images...";
    showStatus("imageNotice", "");

    try {
        const data = await api(
            `/api/images/search?q=${encodeURIComponent(query)}&page=${page}`
        );

        const images = data.images || [];
        hasMoreImages = Boolean(data.has_more);

        results.innerHTML = "";

        images.forEach(image => {
            const url = image.thumbnail || image.url;

            if (!url) return;

            const card = document.createElement("div");
            card.className = "image-card";

            const img = document.createElement("img");
            img.src = url;
            img.alt = image.title || query;
            img.loading = "lazy";

            img.onerror = () => {
                img.style.display = "none";
            };

            const caption = document.createElement("p");
            caption.textContent = image.title || "Image";

            card.append(img, caption);
            results.appendChild(card);
        });

        if (!results.children.length) {
            const empty = document.createElement("div");
            empty.className = "image-empty-state";
            const message = document.createElement("p");
            message.textContent = "No matching images were returned. Try a shorter or more general search.";
            const link = document.createElement("a");
            link.href = `https://commons.wikimedia.org/wiki/Special:MediaSearch?type=image&search=${encodeURIComponent(query)}`;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = "Open Wikimedia image results";
            empty.append(message, link);
            results.appendChild(empty);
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
    if (imagePage > 1) {
        searchImages(imageQuery, imagePage - 1);
    }
}

function nextImagePage() {
    if (hasMoreImages) {
        searchImages(imageQuery, imagePage + 1);
    }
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
        remove.setAttribute("aria-label", `Remove ${file.name}`);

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

        if (selectedFiles.some(existing => (
            existing.name === file.name &&
            existing.size === file.size
        ))) {
            continue;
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
    const results = $("webResults");
    if (!results) return;

    query = query.trim();

    if (!query) {
        results.textContent = "Enter something to search.";
        return;
    }

    results.textContent = "Searching the web...";

    try {
        const data = await api(
            `/api/search?q=${encodeURIComponent(query)}`
        );

        const items = data.results || [];

        results.innerHTML = "";

        items.forEach(item => {
            if (!item.url) return;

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

        if (!results.children.length) {
            results.textContent = "No results found.";
        }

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
    recognition.continuous = false;

    showStatus("voiceStatus", "Listening...");

    recognition.onresult = event => {
        let transcript = "";

        for (let i = event.resultIndex; i < event.results.length; i++) {
            transcript += event.results[i][0].transcript;
        }

        if (input) input.value = transcript;
    };

    recognition.onerror = event => {
        showStatus("voiceStatus", `Voice error: ${event.error}`);
    };

    recognition.onend = () => {
        showStatus("voiceStatus", "Voice input finished.", true);
    };

    try {
        recognition.start();
    } catch (error) {
        showStatus("voiceStatus", error.message);
    }
}

function speak(text) {
    if (!("speechSynthesis" in window)) {
        showStatus("voiceStatus", "Speech is not supported in this browser.");
        return;
    }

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

function openMobileMenu() {
    $("sidebar")?.classList.add("open");
    $("mobileOverlay")?.classList.add("active");
}

function closeMobileMenu() {
    $("sidebar")?.classList.remove("open");
    $("mobileOverlay")?.classList.remove("active");
}

async function analyzeDocument() {
    const file = $("documentFile")?.files?.[0];
    const question = $("fileQuestion")?.value.trim()
        || "Summarize this document.";

    if (!file) {
        showStatus("fileStatus", "Please select a document.");
        return;
    }

    const extension = file.name.split(".").pop().toLowerCase();

    if (!["txt", "pdf", "docx"].includes(extension)) {
        showStatus("fileStatus", "Only TXT, PDF and DOCX are supported.");
        return;
    }

    const form = new FormData();
    form.append("file", file);
    form.append("question", question);

    showStatus("fileStatus", "Analyzing document...");

    try {
        const result = await fetch("/api/files/analyze", {
            method: "POST",
            credentials: "same-origin",
            body: form
        });

        const data = await result.json().catch(() => ({}));

        if (!result.ok) {
            throw new Error(data.error || "Document analysis failed.");
        }

        const answer = data.answer || data.result || data.analysis;

        if (!answer) {
            throw new Error("No analysis was returned.");
        }

        showStatus("fileStatus", answer, true);

    } catch (error) {
        showStatus("fileStatus", error.message);
    }
}

async function clearAllChats() {
    if (!confirm("Delete all your conversations? This cannot be undone.")) {
        return;
    }

    try {
        for (const chat of [...chats]) {
            await api(`/api/chats/${encodeURIComponent(chat.id)}`, {
                method: "DELETE"
            });
        }

        chats = [];
        newChat();
        renderHistory();
        renderLibrary();

        alert("Chat history cleared.");

    } catch (error) {
        alert(`Could not clear all chats: ${error.message}`);
        await loadChats();
    }
}

async function checkHealth() {
    const result = $("healthResult");
    if (!result) return;

    result.textContent = "Checking...";

    try {
        const data = await api("/api/health");

        result.textContent = data.status
            ? `Status: ${data.status}`
            : "JARVIS server is responding.";

    } catch (error) {
        result.textContent = `Server error: ${error.message}`;
    }
}

function editDisplayName() {
    alert("Display-name editing is not available in the current backend.");
}

function updateAccountDetails() {
    const name = currentUser?.name || "JARVIS User";
    const email = currentUser?.email || "Personal workspace";
    const initial = name.trim().charAt(0).toUpperCase() || "J";

    ["profileName", "menuProfileName"].forEach(id => {
        const element = $(id);
        if (element) element.textContent = name;
    });
    ["profileEmail", "menuProfileEmail"].forEach(id => {
        const element = $(id);
        if (element) element.textContent = email;
    });
    const avatar = $("profileAvatar");
    if (avatar) avatar.textContent = initial;
    const summary = $("profileSummary");
    if (summary) summary.textContent = `${name} · ${email}`;
}

function configureOwnerAccess() {
    const card = $("ownerAccessCard");
    if (card) card.hidden = (currentUser?.email || "").toLowerCase() !== "swastik292013@gmail.com";
}

async function loadOwnerRecords() {
    const output = $("ownerRecords");
    const status = $("ownerStatus");
    const button = $("loadOwnerRecords");
    if (!output) return;

    output.replaceChildren();
    output.textContent = "Loading secure owner records...";
    if (status) status.textContent = "";
    if (button) { button.disabled = true; button.textContent = "Loading..."; }

    try {
        const data = await api("/api/owner/records");
        output.replaceChildren();

        const users = Array.isArray(data.users) ? data.users : [];
        const logins = Array.isArray(data.logins) ? data.logins : [];
        const summary = document.createElement("div");
        summary.className = "owner-stats";
        [[users.length, "Registered accounts"], [logins.length, "Successful sign-ins"]].forEach(([value, label]) => {
            const stat = document.createElement("div");
            stat.className = "owner-stat";
            const number = document.createElement("strong");
            number.textContent = String(value);
            const caption = document.createElement("span");
            caption.textContent = label;
            stat.append(number, caption);
            summary.appendChild(stat);
        });
        output.appendChild(summary);

        const makeSection = (title, rows, formatter, emptyText) => {
            const section = document.createElement("section");
            section.className = "owner-record-section";
            const heading = document.createElement("h3");
            heading.textContent = title;
            section.appendChild(heading);
            if (!rows.length) {
                const empty = document.createElement("p");
                empty.className = "owner-empty";
                empty.textContent = emptyText;
                section.appendChild(empty);
            } else {
                rows.forEach(record => {
                    const item = document.createElement("div");
                    item.className = "owner-record-row";
                    const primary = document.createElement("strong");
                    const secondary = document.createElement("span");
                    const meta = document.createElement("small");
                    const values = formatter(record);
                    primary.textContent = values[0];
                    secondary.textContent = values[1];
                    meta.textContent = values[2];
                    item.append(primary, secondary, meta);
                    section.appendChild(item);
                });
            }
            output.appendChild(section);
        };

        makeSection("Registered accounts", users, user => [
            user.name || "Unnamed account",
            user.email || "No email",
            `${user.chat_count || 0} chats · Joined ${user.created_at ? new Date(user.created_at).toLocaleString() : "date unavailable"}`
        ], "No registered accounts found.");

        makeSection("Successful sign-ins", logins, event => [
            event.email || "Unknown account",
            "Successful login",
            event.logged_in_at ? new Date(event.logged_in_at).toLocaleString() : "Time unavailable"
        ], "No successful sign-ins recorded yet. New sign-ins appear after this feature is deployed.");

        if (status) status.textContent = "Owner records loaded securely.";
    } catch (error) {
        output.textContent = error.message;
        if (status) status.textContent = "Could not load owner records.";
    } finally {
        if (button) { button.disabled = false; button.textContent = "Refresh records"; }
    }
}

function toggleAccountMenu() {
    const menu = $("accountMenu");
    const button = $("profileButton");
    if (!menu || !button) return;
    const opening = menu.hidden;
    menu.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
}

function closeAccountMenu() {
    const menu = $("accountMenu");
    const button = $("profileButton");
    if (menu) menu.hidden = true;
    if (button) button.setAttribute("aria-expanded", "false");
}

async function handleAccountAction(action) {
    closeAccountMenu();

    if (action === "logout") {
        await logout();
        return;
    }
    if (action === "personalization") {
        showView("memory");
        return;
    }
    if (action === "settings") {
        showView("more");
        return;
    }
    if (action === "profile") {
        const currentName = currentUser?.name || "";
        const newName = prompt("Enter your display name:", currentName);
        if (newName === null) return;
        const cleanName = newName.trim();
        if (cleanName.length < 2 || cleanName.length > 60) {
            alert("Name must be between 2 and 60 characters.");
            return;
        }
        try {
            const data = await api("/api/profile", {
                method: "PUT",
                body: JSON.stringify({ name: cleanName })
            });
            currentUser = data.user || { ...currentUser, name: cleanName };
            updateAccountDetails();
            alert("Profile updated.");
        } catch (error) {
            alert(error.message);
        }
        return;
    }
    if (action === "upgrade") {
        alert("Upgrade plans are not configured yet. Your current account remains on the free plan.");
        return;
    }
    if (action === "help") {
        alert("JARVIS AI Help\n\nUse New chat to start a conversation. Your recent chats are saved to your account and restored after you sign in again. For technical support, contact the website owner.");
    }
}

function setupEvents() {
    $("authForm")?.addEventListener("submit", submitAuth);

    $("loginTab")?.addEventListener("click", () => setAuthMode("login"));
    $("registerTab")?.addEventListener("click", () => setAuthMode("register"));

    $("logoutButton")?.addEventListener("click", logout);
    $("profileButton")?.addEventListener("click", toggleAccountMenu);
    document.querySelectorAll("[data-account-action]").forEach(item => {
        item.addEventListener("click", () => handleAccountAction(item.dataset.accountAction));
    });
    document.addEventListener("click", event => {
        if (!event.target.closest(".account-area")) closeAccountMenu();
    });
    document.addEventListener("keydown", event => {
        if (event.key === "Escape") closeAccountMenu();
    });

    // Correct HTML ID: newChat
    $("newChat")?.addEventListener("click", newChat);

    configureLanguageMode();
    send?.addEventListener("click", sendMessage);

    input?.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            sendMessage();
        }
    });

    $("saveMemory")?.addEventListener("click", saveMemory);
    $("loadMemory")?.addEventListener("click", loadMemory);

    $("searchImages")?.addEventListener("click", () => {
        searchImages($("imagePrompt")?.value || "", 1);
    });

    $("imagePrompt")?.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            searchImages(event.target.value, 1);
        }
    });

    $("previousImages")?.addEventListener("click", previousImagePage);
    $("nextImages")?.addEventListener("click", nextImagePage);

    $("attachButton")?.addEventListener("click", () => {
        $("fileInput")?.click();
    });

    $("fileInput")?.addEventListener("change", addAttachments);

    $("micButton")?.addEventListener("click", startVoiceInput);

    // Correct HTML ID: themeButton
    $("themeButton")?.addEventListener("click", toggleTheme);
    $("moreTheme")?.addEventListener("click", toggleTheme);

    $("webSearchButton")?.addEventListener("click", () => {
        performWebSearch($("webQuery")?.value || "");
    });

    $("webQuery")?.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            performWebSearch(event.target.value);
        }
    });

    $("openImageSearch")?.addEventListener("click", () => {
        showView("images");
    });

    $("analyzeFile")?.addEventListener("click", analyzeDocument);

    $("voiceTest")?.addEventListener("click", () => {
        speak("Hello. JARVIS voice system is ready.");
    });

    $("menuButton")?.addEventListener("click", openMobileMenu);
    $("closeSide")?.addEventListener("click", closeMobileMenu);
    $("mobileOverlay")?.addEventListener("click", closeMobileMenu);

    $("clearChats")?.addEventListener("click", clearAllChats);
    $("loadOwnerRecords")?.addEventListener("click", loadOwnerRecords);
    $("checkHealth")?.addEventListener("click", checkHealth);
    $("editProfile")?.addEventListener("click", editDisplayName);

    $("pinInfo")?.addEventListener("click", () => {
        alert("Chat pinning is not available in the current backend.");
    });

    $("addProject")?.addEventListener("click", () => {
        alert("Project creation is not available in the current backend.");
    });

    document.querySelectorAll(".nav-item[data-view]").forEach(item => {
        item.addEventListener("click", () => {
            showView(item.dataset.view);
        });
    });

    document.querySelectorAll("[data-prompt]").forEach(item => {
        item.addEventListener("click", () => {
            if (!input) return;

            input.value = item.dataset.prompt;
            sendMessage();
        });
    });
}

document.addEventListener("DOMContentLoaded", () => {
    restoreTheme();
    setupEvents();
    setAuthMode("login");
    showApp(false);
    checkLogin();
});