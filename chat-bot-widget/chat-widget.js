(function () {
  "use strict";

  const template = document.createElement("template");
  template.innerHTML = `
    <style>
      :host {
        display: block;
        width: 100%;
        height: 100%;
        box-sizing: border-box;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      }

      * {
        box-sizing: border-box;
      }

      .chat {
        display: flex;
        flex-direction: column;
        width: 100%;
        height: 100%;
        background: #ffffff;
        border: 1px solid #d9e2ec;
        border-radius: 12px;
        overflow: hidden;
        box-shadow: 0 4px 16px rgba(15, 37, 68, 0.1);
      }

      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 12px 16px;
        background: #0f2544;
        color: #ffffff;
      }

      .title {
        font-size: 15px;
        font-weight: 600;
        margin: 0;
      }

      .clear-btn {
        background: rgba(255, 255, 255, 0.15);
        color: #ffffff;
        border: none;
        border-radius: 6px;
        padding: 5px 10px;
        font-size: 12px;
        cursor: pointer;
      }

      .clear-btn:hover {
        background: rgba(255, 255, 255, 0.25);
      }

      .messages {
        flex: 1;
        overflow-y: auto;
        padding: 14px;
        background: #f4f7fb;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }

      .bubble {
        max-width: 82%;
        padding: 9px 13px;
        border-radius: 12px;
        font-size: 13.5px;
        line-height: 1.45;
        white-space: pre-wrap;
        word-wrap: break-word;
      }

      .bubble.user {
        align-self: flex-end;
        background: #1b3f73;
        color: #ffffff;
        border-bottom-right-radius: 3px;
      }

      .bubble.bot {
        align-self: flex-start;
        background: #ffffff;
        color: #1f2937;
        border: 1px solid #e2e8f0;
        border-bottom-left-radius: 3px;
      }

      .bubble.error {
        align-self: flex-start;
        background: #fef2f2;
        color: #991b1b;
        border: 1px solid #fecaca;
        border-bottom-left-radius: 3px;
      }

      .input-bar {
        display: flex;
        gap: 8px;
        padding: 10px;
        background: #ffffff;
        border-top: 1px solid #e2e8f0;
      }

      .input {
        flex: 1;
        padding: 9px 12px;
        border: 1px solid #cbd5e1;
        border-radius: 8px;
        font-size: 13.5px;
        outline: none;
      }

      .input:focus {
        border-color: #1b3f73;
      }

      .send-btn {
        background: #0f2544;
        color: #ffffff;
        border: none;
        border-radius: 8px;
        padding: 0 16px;
        font-size: 13.5px;
        font-weight: 600;
        cursor: pointer;
      }

      .send-btn:disabled {
        opacity: 0.5;
        cursor: not-allowed;
      }
    </style>

    <div class="chat">
      <div class="header">
        <h3 class="title" id="title">AI Assistant</h3>
        <button type="button" class="clear-btn" id="clearBtn">Clear</button>
      </div>
      <div class="messages" id="messages"></div>
      <form class="input-bar" id="form">
        <input
          type="text"
          class="input"
          id="input"
          placeholder="Type a message..."
          autocomplete="off"
        />
        <button type="submit" class="send-btn" id="sendBtn">Send</button>
      </form>
    </div>
  `;

  class SACChatWidget extends HTMLElement {
    static get observedAttributes() {
      return ["api-url", "title"];
    }

    constructor() {
      super();
      this._apiUrl = "http://localhost:5000/chat";
      this._title = "AI Assistant";
      this._isSending = false;

      this._shadow = this.attachShadow({ mode: "open" });
      this._shadow.appendChild(template.content.cloneNode(true));

      this._titleEl = this._shadow.getElementById("title");
      this._messagesEl = this._shadow.getElementById("messages");
      this._formEl = this._shadow.getElementById("form");
      this._inputEl = this._shadow.getElementById("input");
      this._sendBtn = this._shadow.getElementById("sendBtn");
      this._clearBtn = this._shadow.getElementById("clearBtn");

      this._onSubmit = (e) => {
        e.preventDefault();
        this.sendMessage(this._inputEl.value);
      };
      this._onClear = () => this.clearChat();
    }

    get apiUrl() {
      return this._apiUrl;
    }
    set apiUrl(val) {
      this._apiUrl = typeof val === "string" ? val.trim() : "";
    }

    get title() {
      return this._title;
    }
    set title(val) {
      this._title = typeof val === "string" && val.trim() ? val.trim() : "AI Assistant";
      if (this._titleEl) {
        this._titleEl.textContent = this._title;
      }
    }

    connectedCallback() {
      if (this.hasAttribute("api-url")) {
        this.apiUrl = this.getAttribute("api-url");
      }
      if (this.hasAttribute("title")) {
        this.title = this.getAttribute("title");
      }
      this._titleEl.textContent = this._title;
      this._formEl.addEventListener("submit", this._onSubmit);
      this._clearBtn.addEventListener("click", this._onClear);

      if (this._messagesEl.children.length === 0) {
        this._addBubble("bot", "Hi! Ask me anything.");
      }
    }

    disconnectedCallback() {
      this._formEl.removeEventListener("submit", this._onSubmit);
      this._clearBtn.removeEventListener("click", this._onClear);
    }

    attributeChangedCallback(name, _oldVal, newVal) {
      if (name === "api-url" && newVal !== null) {
        this.apiUrl = newVal;
      } else if (name === "title" && newVal !== null) {
        this.title = newVal;
      }
    }

    // SAC Custom Widget Lifecycle Methods
    onCustomWidgetBeforeUpdate(changedProperties) {
      if (!changedProperties) return;
      if (changedProperties.apiUrl !== undefined) {
        this.apiUrl = changedProperties.apiUrl;
      }
      if (changedProperties.title !== undefined) {
        this.title = changedProperties.title;
      }
    }

    onCustomWidgetAfterUpdate() {
      if (this._titleEl) {
        this._titleEl.textContent = this._title;
      }
    }

    onCustomWidgetResize(_width, _height) {
      if (this._messagesEl) {
        this._messagesEl.scrollTop = this._messagesEl.scrollHeight;
      }
    }

    onCustomWidgetDestroy() {
      this.disconnectedCallback();
    }

    async sendMessage(text) {
      const message = typeof text === "string" ? text.trim() : "";
      if (!message || this._isSending) return;

      this._isSending = true;
      this._inputEl.value = "";
      this._setBusy(true);

      this._addBubble("user", message);
      this.dispatchEvent(new CustomEvent("onMessageSent", { detail: { message } }));

      const thinkingBubble = this._addBubble("bot", "Thinking...");

      try {
        const res = await fetch(this._apiUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message }),
        });

        const data = await res.json().catch(() => ({}));

        if (!res.ok) {
          throw new Error(data.error || `Server error (HTTP ${res.status})`);
        }

        const reply = data.reply || data.response || data.message || "No reply from backend.";
        thinkingBubble.textContent = reply;
        this.dispatchEvent(
          new CustomEvent("onResponseReceived", { detail: { message, reply } })
        );
      } catch (err) {
        thinkingBubble.className = "bubble error";
        thinkingBubble.textContent = "Error: " + (err.message || "Could not connect to backend.");
        this.dispatchEvent(
          new CustomEvent("onError", { detail: { error: err.message } })
        );
      } finally {
        this._isSending = false;
        this._setBusy(false);
        this._messagesEl.scrollTop = this._messagesEl.scrollHeight;
        this._inputEl.focus();
      }
    }

    clearChat() {
      this._messagesEl.innerHTML = "";
      this._addBubble("bot", "Chat cleared. Ask me anything.");
    }

    _addBubble(role, text) {
      const div = document.createElement("div");
      div.className = "bubble " + role;
      div.textContent = text;
      this._messagesEl.appendChild(div);
      this._messagesEl.scrollTop = this._messagesEl.scrollHeight;
      return div;
    }

    _setBusy(busy) {
      this._inputEl.disabled = busy;
      this._sendBtn.disabled = busy;
      this._sendBtn.textContent = busy ? "..." : "Send";
    }
  }

  if (!customElements.get("sac-chat-widget")) {
    customElements.define("sac-chat-widget", SACChatWidget);
  }
})();
