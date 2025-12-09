document.addEventListener("DOMContentLoaded", function () {
    const toggle = document.getElementById("chatbot-toggle");
    const windowEl = document.getElementById("chatbot-window");
    const closeBtn = document.getElementById("chatbot-close");
    const form = document.getElementById("chatbot-form");
    const input = document.getElementById("chatbot-input");
    const messages = document.getElementById("chatbot-messages");

    if (!toggle || !windowEl || !form || !input || !messages) {
        return;
    }

    function appendMessage(text, type) {
        const div = document.createElement("div");
        div.className = "chatbot-message " + type;
        div.textContent = text;
        messages.appendChild(div);
        messages.scrollTop = messages.scrollHeight;
    }

    toggle.addEventListener("click", function () {
        windowEl.style.display = "block";
        input.focus();
    });

    closeBtn.addEventListener("click", function () {
        windowEl.style.display = "none";
    });

    form.addEventListener("submit", function (e) {
        e.preventDefault();
        const text = input.value.trim();
        if (!text) return;
        appendMessage(text, "user");
        input.value = "";

        fetch("/chatbot", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({message: text})
        })
            .then(res => res.json())
            .then(data => {
                appendMessage(data.reply || "Sorry, I could not understand that.", "bot");
            })
            .catch(() => {
                appendMessage("Error talking to chatbot. Please try again.", "bot");
            });
    });
});


