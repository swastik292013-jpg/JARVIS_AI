const messageInput = document.getElementById("messageInput");
const sendButton = document.getElementById("sendButton");
const messagesBox = document.getElementById("messages");
const welcome = document.getElementById("welcome");
const chatHistory = document.getElementById("chatHistory");

let messages = [];
let chats = [];
let currentChatId = null;
let isLoading = false;

function createId() { return Date.now().toString(); }

function scrollToBottom() {
    const area = document.getElementById("chatArea");
    area.scrollTop = area.scrollHeight;
}

function addMessage(role, content, model = "") {
    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}`;

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = role === "user" ? "👤" : "✦";

    const contentBox = document.createElement("div");
    contentBox.className = "message-content";

    const label = document.createElement("div");
    label.className = "message-label";
    label.textContent = role === "user" ? "YOU" : "JARVIS";

    const text = document.createElement("div");
    text.textContent = content;

    contentBox.append(label, text);

    if (model) {
        const info = document.createElement("div");
        info.className = "model-info";
        info.textContent = "Model: " + model;
        contentBox.appendChild(info);
    }

    wrapper.append(avatar, contentBox);
    messagesBox.appendChild(wrapper);
    scrollToBottom();
    return wrapper;
}

function saveCurrentChat() {
    if (!messages.length) return;

    let chat = chats.find(item => item.id === currentChatId);
    if (!chat) {
        chat = {
            id: currentChatId,
            title: messages[0].content.slice(0, 35),
            messages: []
        };
        chats.unshift(chat);
    }

    chat.messages = [...messages];

    try {
        localStorage.setItem("jarvisChats", JSON.stringify(chats));
    } catch (error) {
        console.error("Could not save chat:", error);
    }
    renderHistory();
}

function renderHistory() {
    chatHistory.replaceChildren();

    if (!chats.length) {
        const empty = document.createElement("div");
        empty.className = "empty-history";
        empty.textContent = "Your chats will appear here.";
        chatHistory.appendChild(empty);
        return;
    }

    chats.forEach(chat => {
        const item = document.createElement("div");
        item.className = "history-item";
        item.textContent = chat.title || "New Chat";
        item.addEventListener("click", () => loadChat(chat.id));
        chatHistory.appendChild(item);
    });
}

function loadSavedChats() {
    try {
        const saved = JSON.parse(localStorage.getItem("jarvisChats") || "[]");
        chats = Array.isArray(saved) ? saved : [];
    } catch {
        chats = [];
    }
    renderHistory();
}

function loadChat(id) {
    const chat = chats.find(item => item.id === id);
    if (!chat) return;

    currentChatId = id;
    messages = [...chat.messages];
    messagesBox.replaceChildren();

    messages.forEach(message => addMessage(message.role, message.content));
    welcome.style.display = "none";
    closeSidebar();
}

function newChat() {
    currentChatId = createId();
    messages = [];
    messagesBox.replaceChildren();
    welcome.style.display = "block";
    messageInput.value = "";
    messageInput.focus();
    closeSidebar();
}

function showTyping() {
    const element = document.createElement("div");
    element.className = "message";

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = "✦";

    const content = document.createElement("div");
    content.className = "message-content typing";
    content.textContent = "JARVIS is thinking...";

    element.append(avatar, content);
    messagesBox.appendChild(element);
    scrollToBottom();
    return element;
}

async function sendMessage(customText = null) {
    if (isLoading) return;

    const text = (customText ?? messageInput.value).trim();
    if (!text || text.length > 12000) return;

    if (!currentChatId) currentChatId = createId();

    isLoading = true;
    sendButton.disabled = true;
    welcome.style.display = "none";
    messageInput.value = "";
    messageInput.style.height = "auto";

    messages.push({ role: "user", content: text });
    addMessage("user", text);

    const typing = showTyping();

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ messages: messages.slice(-30) })
        });

        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.error || "JARVIS could not respond.");
        }

        typing.remove();
        messages.push({ role: "assistant", content: data.reply });
        addMessage("assistant", data.reply, data.model || "Hybrid AI");
        saveCurrentChat();

    } catch (error) {
        typing.remove();
        addMessage("assistant", "Sorry, something went wrong: " + error.message);
    } finally {
        isLoading = false;
        sendButton.disabled = false;
        messageInput.focus();
    }
}

sendButton.addEventListener("click", () => sendMessage());

messageInput.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
});

messageInput.addEventListener("input", () => {
    messageInput.style.height = "auto";
    messageInput.style.height = Math.min(messageInput.scrollHeight, 150) + "px";
});

document.getElementById("newChat").addEventListener("click", newChat);

document.querySelectorAll(".suggestion").forEach(button => {
    button.addEventListener("click", () => sendMessage(button.dataset.prompt));
});

const sidebar = document.getElementById("sidebar");
const overlay = document.getElementById("mobileOverlay");

document.getElementById("menuButton").addEventListener("click", () => {
    sidebar.classList.add("open");
    overlay.classList.add("show");
});

function closeSidebar() {
    sidebar.classList.remove("open");
    overlay.classList.remove("show");
}

overlay.addEventListener("click", closeSidebar);

loadSavedChats();
newChat();
