// A copy button on every shell block. Without JavaScript the block is still plain, selectable
// text, so the button is only added here. The "$ " prompts are left out of what is copied.
for (const pre of document.querySelectorAll("pre.shell")) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy";
  button.textContent = "Copy";
  const status = document.createElement("span");
  status.className = "visually-hidden";
  status.setAttribute("role", "status");
  const text = () =>
    [...pre.querySelectorAll("code")].map((code) => {
      const clone = code.cloneNode(true);
      clone.querySelectorAll(".p").forEach((prompt) => prompt.remove());
      return clone.textContent;
    }).join("\n");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text());
      button.textContent = "Copied";
      status.textContent = "Commands copied";
    } catch {
      button.textContent = "Select and copy";
      status.textContent = "Copy is not allowed here; select the text instead";
    }
    setTimeout(() => { button.textContent = "Copy"; status.textContent = ""; }, 2000);
  });
  const frame = document.createElement("div");
  frame.className = "shell-frame";
  pre.replaceWith(frame);
  frame.append(button, pre, status);
}
