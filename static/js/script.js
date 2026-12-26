
"use strict";

/* =========================================================
   JARVIS AI — MAIN FRONTEND
   ========================================================= */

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
let recognition = null;

/* =========================================================
   STORAGE AND API
   ========================================================= */

function get(key, fallback) {
    try {
        return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
        return fallback;
    }
}

function put(key, value) {
    try {
        localStorage.setItem(key, JSON.stringify(value));
    } catch (error) {
        console.warn("Storage unavailable:", error);
    }
}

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

/* =========================================================
   AUTHENTICATION
   ========================================================= */

function showApp(loggedIn) {
    if ($("authScreen")) {
        $("authScreen").style.display = loggedIn ? "none" : "grid";
    }

    if ($("appShell")) {
        $("appShell").style.display = loggedIn ? "" : "none";
    }
}

function setAuthMode(mode) {
    authMode = mode;

    const register = mode === "register";
    const name = $("authName");
    const nameLabel = $("nameLabel");
    const password = $("authPassword");
    const submit = $("authSubmit");

    if (name) {
        name.hidden = !register;
        name.style.display = register ? "block" : "none";
        name.required = register;
    }

    if (nameLabel) nameLabel.hidden = !register;

    if (password) {
        password.autocomplete = register ? "new-password" : "current-password";
    }

    if (submit) {
        submit.textContent = register ? "Create account" : "Login to JARVIS";
    }

    $("registerTab")?.classList.toggle("active", register);
    $("loginTab")?.classList.toggle("active", !register);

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

    const button = $("authSubmit");

    if (button) {
        button.disabled = true;
        button.textContent = "Please wait...";
    }

    try {
        const endpoint = authMode === "register"
            ? "/api/auth/register"
            : "/api/auth/login";

        const data = await api(endpoint, {
            method: "POST",
            body: JSON.stringify({ name, email, password })
        });

        currentUser = data.user || null;

        updateAccountDetails();
        configureOwnerAccess();
        showApp(true);

        await initializeApp();

    } catch (error) {
        showStatus("authStatus", error.message);
    } finally {
        if (button) button.disabled = false;
        setAuthMode(authMode);
    }
}

async function checkLogin() {
    try {
        const data = await api("/api/auth/me");

        if (data.logged_in) {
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
        await api("/api/auth/logout", {
            method: "POST"
        });
    } catch (error) {
        console.error("Logout:", error);
    }

    messages = [];
    chats = [];
    currentChatId = null;
    selectedFiles = [];
    currentUser = null;

    closeAccountMenu();
    updateAccountDetails();
    configureOwnerAccess();

    showApp(false);
    setAuthMode("login");
}

/* =========================================================
   INITIALIZATION
   ========================================================= */

async function initializeApp() {
    await Promise.allSettled([
        loadChats(),
        loadMemory()
    ]);

    renderHistory();

    if (chats.length) {
        await openChat(chats[0].id);
    } else {
        newChat();
    }

    showView("chat");
}

function newChat() {
    currentChatId = null;
    messages = [];

    if (messagesBox) messagesBox.replaceChildren();
    if (welcome) welcome.style.display = "";

    clearAttachments();
    renderHistory();
    showView("chat");

    input?.focus();
}

/* =========================================================
   CHAT HISTORY
   ========================================================= */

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

    historyBox.replaceChildren();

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

    library.replaceChildren();

    if (!chats.length) {
        library.textContent = "No saved conversations yet.";
        return;
    }

    chats.forEach(chat => {
        const row = document.createElement("div");
        row.className = "search-result";

        const button = document.createElement("button");
        button.className = "secondary";
        button.type = "button";
        button.textContent = chat.title || "New chat";

        button.addEventListener("click", () => openChat(chat.id));

        row.appendChild(button);
        library.appendChild(row);
    });
}

async function openChat(id) {
    try {
        const data = await api(
            `/api/chats/${encodeURIComponent(id)}`
        );

        const chat = data.chat || data;

        currentChatId = chat.id ?? id;

        messages = Array.isArray(chat.messages)
            ? chat.messages
            : (Array.isArray(data.messages) ? data.messages : []);

        if (messagesBox) messagesBox.replaceChildren();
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

/* =========================================================
   MESSAGE DISPLAY
   ========================================================= */

function getMessageText(content) {
    if (typeof content === "string") return content;

    if (!Array.isArray(content)) {
        return String(content ?? "");
    }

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

    if (Array.isArray(content)) {
        content
            .filter(part => part?.type === "image_url")
            .forEach(part => {
                const url = part.image_url?.url;

                if (!url) return;

                const image = document.createElement("img");
                image.src = url;
                image.alt = "Attached image";
                image.loading = "lazy";
                image.style.maxWidth = "220px";
                image.style.maxHeight = "180px";
                image.style.objectFit = "contain";
                image.style.display = "block";
                image.style.marginTop = "10px";
                image.style.borderRadius = "10px";

                wrapper.appendChild(image);
            });
    }

    messagesBox.appendChild(wrapper);
    messagesBox.scrollTop = messagesBox.scrollHeight;
}

/* =========================================================
   IMAGE SEARCH INTENT IN CHAT
   ========================================================= */

function detectImageSearchIntent(text) {
    const value = text.trim();

    if (!value || value.length > 180) return false;

    return (
        /\b(show|find|search|display|get|send)\b.*\b(images?|pictures?|photos?)\b/i.test(value) ||
        /\b(images?|pictures?|photos?)\b.*\b(of|for|about)\b/i.test(value) ||
        /\bgoogle images?\b/i.test(value) ||
        /\bimage search\b/i.test(value)
    );
}

async function searchImagesInChat(query) {
    const wrapper = document.createElement("div");
    wrapper.className = "message assistant-message";

    const heading = document.createElement("div");
    heading.className = "message-content";
    heading.textContent = `Searching images for: ${query}`;

    const grid = document.createElement("div");
    grid.className = "chat-image-grid";

    wrapper.append(heading, grid);
    messagesBox.appendChild(wrapper);

    messagesBox.scrollTop = messagesBox.scrollHeight;

    try {
        const data = await api(
            `/api/images/search?q=${encodeURIComponent(query)}&page=1`
        );

        const images = Array.isArray(data.images) ? data.images : [];

        grid.replaceChildren();

        images.slice(0, 8).forEach(image => {
            renderChatImage(grid, image);
        });

        if (!grid.children.length) {
            heading.textContent =
                "No images were found. Try a different search phrase.";
        } else {
            heading.textContent = `Image results for: ${query}`;
        }

    } catch (error) {
        heading.textContent = `Image search failed: ${error.message}`;
    }

    messagesBox.scrollTop = messagesBox.scrollHeight;
}

function renderChatImage(container, image) {
    if (!image || !image.url) return;

    const card = document.createElement("div");
    card.className = "chat-image-card";

    const preview = document.createElement("img");
    preview.src = image.thumbnail || image.url;
    preview.alt = image.title || "Image result";
    preview.loading = "lazy";

    preview.onerror = () => {
        preview.style.display = "none";
    };

    const title = document.createElement("b");
    title.textContent = image.title || "Image";

    const source = document.createElement("small");
    source.textContent = image.source || "Image source";

    const links = document.createElement("div");
    links.className = "image-links";

    const open = document.createElement("a");
    open.href = image.url;
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    open.textContent = "Open image";

    links.appendChild(open);

    if (image.license_url) {
        const license = document.createElement("a");
        license.href = image.license_url;
        license.target = "_blank";
        license.rel = "noopener noreferrer";
        license.textContent = "License";
        links.appendChild(license);
    }

    if (image.url.startsWith("https://") || image.url.startsWith("http://")) {
        const download = document.createElement("a");
        download.href = image.url;
        download.target = "_blank";
        download.rel = "noopener noreferrer";
        download.textContent = "Open to save";
        links.appendChild(download);
    }

    card.append(preview, title, source, links);
    container.appendChild(card);
}

/* =========================================================
   FILE ATTACHMENTS
   ========================================================= */

function fileToDataURL(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();

        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(
            new Error(`Could not read ${file.name}.`)
        );

        reader.readAsDataURL(file);
    });
}

function renderAttachments() {
    const preview = $("attachmentPreview");
    if (!preview) return;

    preview.replaceChildren();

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

        const duplicate = selectedFiles.some(existing =>
            existing.name === file.name &&
            existing.size === file.size
        );

        if (!duplicate) selectedFiles.push(file);
    }

    renderAttachments();
    event.target.value = "";
}

function clearAttachments() {
    selectedFiles = [];
    renderAttachments();
}

/* =========================================================
   CHAT REQUEST
   ========================================================= */

function setLoading(loading) {
    isLoading = loading;

    if (send) {
        send.disabled = loading;
        send.textContent = loading ? "…" : "↑";
    }

    if (input) input.disabled = loading;
}

async function analyzeAttachedDocument(file, question) {
    const form = new FormData();

    form.append("file", file);
    form.append("question", question || "Summarize this document.");

    const response = await fetch("/api/files/analyze", {
        method: "POST",
        credentials: "same-origin",
        body: form
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(
            data.error || `${file.name}: document analysis failed.`
        );
    }

    const answer = data.answer || data.result || data.analysis;

    if (!answer) {
        throw new Error(`${file.name}: no analysis was returned.`);
    }

    return answer;
}

async function sendMessage() {
    const text = input?.value.trim() || "";
    const files = [...selectedFiles];

    if ((!text && !files.length) || isLoading) return;

    // A direct image-search request displays results in the chat.
    if (!files.length && detectImageSearchIntent(text)) {
        input.value = "";
        messages.push({ role: "user", content: text });
        addMessage("user", text);
        setLoading(true);

        try {
            const query = text
                .replace(/^(please\s+)?(show|find|search|display|get|send)\s+/i, "")
                .replace(/\b(images?|pictures?|photos?)\b/ig, "")
                .replace(/\b(google|of|for|about|me|some|the|a)\b/ig, "")
                .trim();

            await searchImagesInChat(query || text);
        } finally {
            setLoading(false);
        }

        return;
    }

    setLoading(true);

    try {
        let finalText = text || "Please analyze the attached file(s).";
        const imageParts = [];

        for (const file of files) {
            const extension = file.name.split(".").pop().toLowerCase();

            if (["txt", "pdf", "docx"].includes(extension)) {
                const analysis = await analyzeAttachedDocument(file, text);

                finalText += (
                    `\n\nDocument: ${file.name}\n` +
                    `Analysis:\n${analysis}`
                );

                continue;
            }

            if (!["png", "jpg", "jpeg", "webp"].includes(extension)) {
                throw new Error(`Unsupported file: ${file.name}`);
            }

            if (file.size > 5 * 1024 * 1024) {
                throw new Error(`${file.name}: image limit is 5 MB.`);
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

        if (response.chat_id) {
            currentChatId = response.chat_id;
        }

        messages.push({
            role: "assistant",
            content: reply
        });

        addMessage("assistant", reply);

        if (response.warning) {
            addMessage("assistant", `Notice: ${response.warning}`);
        }

        await loadChats();

    } catch (error) {
        addMessage("assistant", `Error: ${error.message}`);
    } finally {
        setLoading(false);
        input?.focus();
    }
}

/* =========================================================
   NAVIGATION
   ========================================================= */

function showView(view) {
    const allowed = [
        "chat", "images", "library",
        "plugins", "memory", "more"
    ];

    if (!allowed.includes(view)) return;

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
        item.classList.toggle(
            "active",
            item.dataset.view === view
        );
    });

    const titles = {
        chat: "JARVIS Assistant",
        images: "Image Search",
        library: "Library",
        plugins: "JARVIS Tools",
        memory: "JARVIS Memory",
        more: "More"
    };

    if ($("topTitle")) {
        $("topTitle").textContent = titles[view];
    }

    if ($("composerSection")) {
        $("composerSection").style.display =
            view === "chat" ? "" : "none";
    }

    closeMobileMenu();
}

/* =========================================================
   MEMORY
   ========================================================= */

async function loadMemory() {
    try {
        const data = await api("/api/memory");

        if ($("memoryText")) {
            $("memoryText").value = data.memory || "";
        }

        showStatus("memoryStatus", "");

    } catch (error) {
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

/* =========================================================
   LANGUAGE
   ========================================================= */

function configureLanguageMode() {
    const selector = $("languageMode");
    if (!selector) return;

    const valid = ["auto", "hinglish", "hindi", "english"];

    if (!valid.includes(languageMode)) {
        languageMode = "hinglish";
    }

    selector.value = languageMode;

    selector.addEventListener("change", () => {
        languageMode = valid.includes(selector.value)
            ? selector.value
            : "auto";

        put("jarvisLanguageMode", languageMode);
    });
}

/* =========================================================
   IMAGE SEARCH PAGE
   ========================================================= */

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

        const images = Array.isArray(data.images) ? data.images : [];
        hasMoreImages = Boolean(data.has_more);

        results.replaceChildren();

        images.forEach(image => {
            if (!image.url) return;

            const card = document.createElement("div");
            card.className = "image-card";

            const img = document.createElement("img");
            img.src = image.thumbnail || image.url;
            img.alt = image.title || query;
            img.loading = "lazy";

            img.onerror = () => {
                img.style.display = "none";
            };

            const title = document.createElement("p");
            title.textContent = image.title || "Image";

            const source = document.createElement("small");
            source.textContent = image.source || "Image source";

            const links = document.createElement("div");
            links.className = "image-links";

            const open = document.createElement("a");
            open.href = image.url;
            open.target = "_blank";
            open.rel = "noopener noreferrer";
            open.textContent = "Open image";

            links.appendChild(open);

            if (image.license_url) {
                const license = document.createElement("a");
                license.href = image.license_url;
                license.target = "_blank";
                license.rel = "noopener noreferrer";
                license.textContent = "License";
                links.appendChild(license);
            }

            card.append(img, title, source, links);
            results.appendChild(card);
        });

        if (!results.children.length) {
            const empty = document.createElement("div");
            empty.className = "image-empty-state";

            const message = document.createElement("p");
            message.textContent = "No matching images found.";

            const link = document.createElement("a");
            link.href =
                `https://commons.wikimedia.org/wiki/Special:MediaSearch?type=image&search=${encodeURIComponent(query)}`;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = "Search Wikimedia Commons";

            empty.append(message, link);
            results.appendChild(empty);
        }

        if ($("imagePageLabel")) {
            $("imagePageLabel").textContent = `Page ${page}`;
        }

        if ($("previousImages")) {
            $("previousImages").disabled = page <= 1;
        }

        if ($("nextImages")) {
            $("nextImages").disabled = !hasMoreImages;
        }

        showStatus("imageNotice", `${images.length} image results found.`, true);

    } catch (error) {
        results.textContent = error.message;
        showStatus("imageNotice", "Image search failed.");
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

/* =========================================================
   WEB SEARCH
   ========================================================= */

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

        results.replaceChildren();

        const items = Array.isArray(data.results)
            ? data.results
            : [];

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

/* =========================================================
   VOICE
   ========================================================= */

function startVoiceInput() {
    const SpeechRecognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        showStatus(
            "voiceStatus",
            "Voice input is not supported in this browser."
        );
        return;
    }

    if (recognition) {
        try {
            recognition.stop();
        } catch {}
    }

    recognition = new SpeechRecognition();

    recognition.lang = languageMode === "hindi"
        ? "hi-IN"
        : "en-IN";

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
        recognition = null;
    };

    try {
        recognition.start();
    } catch (error) {
        showStatus("voiceStatus", error.message);
    }
}

function speak(text) {
    if (!("speechSynthesis" in window)) {
        showStatus("voiceStatus", "Speech is not supported.");
        return;
    }

    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text);

    utterance.lang = languageMode === "hindi"
        ? "hi-IN"
        : "en-IN";

    window.speechSynthesis.speak(utterance);
}

/* =========================================================
   DOCUMENT ANALYSIS
   ========================================================= */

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
        const response = await fetch("/api/files/analyze", {
            method: "POST",
            credentials: "same-origin",
            body: form
        });

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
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

/* =========================================================
   THEME
   ========================================================= */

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

/* =========================================================
   MOBILE SIDEBAR
   ========================================================= */

function openMobileMenu() {
    $("sidebar")?.classList.add("open");
    $("mobileOverlay")?.classList.add("active");
}

function closeMobileMenu() {
    $("sidebar")?.classList.remove("open");
    $("mobileOverlay")?.classList.remove("active");
}

/* =========================================================
   PROFILE
   ========================================================= */

function updateAccountDetails() {
    const name = currentUser?.name || "JARVIS User";
    const email = currentUser?.email || "Personal workspace";
    const initial = name.trim().charAt(0).toUpperCase() || "J";

    ["profileName", "menuProfileName"].forEach(id => {
        if ($(id)) $(id).textContent = name;
    });

    ["profileEmail", "menuProfileEmail"].forEach(id => {
        if ($(id)) $(id).textContent = email;
    });

    if ($("profileAvatar")) {
        $("profileAvatar").textContent = initial;
    }

    if ($("profileSummary")) {
        $("profileSummary").textContent = `${name} · ${email}`;
    }
}

function configureOwnerAccess() {
    const card = $("ownerAccessCard");

    if (card) {
        card.hidden =
            (currentUser?.email || "").toLowerCase() !==
            "swastik292013@gmail.com";
    }
}

async function loadOwnerRecords() {
    const output = $("ownerRecords");
    const status = $("ownerStatus");
    const button = $("loadOwnerRecords");

    if (!output) return;

    output.replaceChildren();
    output.textContent = "Loading secure owner records...";

    if (status) status.textContent = "";

    if (button) {
        button.disabled = true;
        button.textContent = "Loading...";
    }

    try {
        const data = await api("/api/owner/records");

        output.replaceChildren();

        const users = Array.isArray(data.users) ? data.users : [];
        const logins = Array.isArray(data.logins) ? data.logins : [];

        const stats = document.createElement("div");
        stats.className = "owner-stats";

        [
            [users.length, "Registered accounts"],
            [logins.length, "Successful sign-ins"]
        ].forEach(([value, label]) => {
            const stat = document.createElement("div");
            stat.className = "owner-stat";

            const number = document.createElement("strong");
            number.textContent = String(value);

            const caption = document.createElement("span");
            caption.textContent = label;

            stat.append(number, caption);
            stats.appendChild(stat);
        });

        output.appendChild(stats);

        function makeSection(title, rows, formatter, emptyText) {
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
        }

        makeSection(
            "Registered accounts",
            users,
            user => [
                user.name || "Unnamed account",
                user.email || "No email",
                `${user.chat_count || 0} chats · Joined ${
                    user.created_at
                        ? new Date(user.created_at).toLocaleString()
                        : "date unavailable"
                }`
            ],
            "No registered accounts found."
        );

        makeSection(
            "Successful sign-ins",
            logins,
            event => [
                event.email || "Unknown account",
                "Successful login",
                event.logged_in_at
                    ? new Date(event.logged_in_at).toLocaleString()
                    : "Time unavailable"
            ],
            "No successful sign-ins recorded yet."
        );

        if (status) {
            status.textContent = "Owner records loaded securely.";
        }

    } catch (error) {
        output.textContent = error.message;

        if (status) {
            status.textContent = "Could not load owner records.";
        }
    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = "Refresh records";
        }
    }
}

/* =========================================================
   ACCOUNT MENU
   ========================================================= */

function toggleAccountMenu() {
    const menu = $("accountMenu");
    const button = $("profileButton");

    if (!menu || !button) return;

    const opening = menu.hidden;

    menu.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
}

function closeAccountMenu() {
    if ($("accountMenu")) {
        $("accountMenu").hidden = true;
    }

    $("profileButton")?.setAttribute("aria-expanded", "false");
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

        const newName = prompt(
            "Enter your display name:",
            currentName
        );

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

            currentUser = data.user || {
                ...currentUser,
                name: cleanName
            };

            updateAccountDetails();
            alert("Profile updated.");

        } catch (error) {
            alert(error.message);
        }

        return;
    }

    if (action === "upgrade") {
        alert(
            "Upgrade plans are not configured yet. " +
            "Your account remains on the free plan."
        );
        return;
    }

    if (action === "help") {
        alert(
            "JARVIS AI Help\n\n" +
            "Use New chat to start a conversation.\n" +
            "Your recent chats are saved to your account.\n" +
            "Use Images to search online images.\n" +
            "Use Memory to manage saved information."
        );
    }
}

/* =========================================================
   CLEAR CHAT HISTORY
   ========================================================= */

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

/* =========================================================
   HEALTH
   ========================================================= */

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

/* =========================================================
   EVENT HANDLERS
   ========================================================= */

function setupEvents() {
    $("authForm")?.addEventListener("submit", submitAuth);

    $("loginTab")?.addEventListener("click", () => {
        setAuthMode("login");
    });

    $("registerTab")?.addEventListener("click", () => {
        setAuthMode("register");
    });

    $("profileButton")?.addEventListener("click", toggleAccountMenu);

    document.querySelectorAll("[data-account-action]").forEach(item => {
        item.addEventListener("click", () => {
            handleAccountAction(item.dataset.accountAction);
        });
    });

    document.addEventListener("click", event => {
        if (!event.target.closest(".account-area")) {
            closeAccountMenu();
        }
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            closeAccountMenu();
            closeMobileMenu();
        }
    });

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

    $("editProfile")?.addEventListener("click", () => {
        handleAccountAction("profile");
    });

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

/* =========================================================
   START JARVIS
   ========================================================= */

document.addEventListener("DOMContentLoaded", () => {
    restoreTheme();
    setupEvents();
    setAuthMode("login");
    showApp(false);
    checkLogin();
});
