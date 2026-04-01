(function () {
  const form = document.getElementById("form");
  const input = document.getElementById("url");
  const msg = document.getElementById("msg");
  const result = document.getElementById("result");
  const shortLink = document.getElementById("short-link");
  const longMeta = document.getElementById("long-meta");
  const copyBtn = document.getElementById("copy");

  function setMsg(text, isError) {
    msg.textContent = text || "";
    msg.className = "msg" + (isError ? " error" : "");
  }

  function showResult(data) {
    shortLink.href = data.short_url;
    shortLink.textContent = data.short_url;
    longMeta.textContent = "Original: " + data.long_url;
    result.classList.add("visible");
    copyBtn.classList.remove("copied");
    copyBtn.textContent = "Copiar";
  }

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    const url = input.value.trim();
    if (!url) {
      setMsg("Digite uma URL.", true);
      return;
    }

    setMsg("");
    const submitBtn = form.querySelector('button[type="submit"]');
    submitBtn.disabled = true;

    try {
      const res = await fetch("/urls", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const data = await res.json().catch(function () {
        return {};
      });

      if (!res.ok) {
        const detail = data.detail;
        const text =
          typeof detail === "string"
            ? detail
            : Array.isArray(detail)
              ? detail.map(function (d) {
                  return d.msg || d;
                }).join(" ")
              : "Não foi possível encurtar.";
        setMsg(text, true);
        result.classList.remove("visible");
        return;
      }

      showResult(data);
      setMsg("Pronto. Use o link abaixo ou copie para compartilhar.");
    } catch (err) {
      setMsg("Erro de rede. Verifique se a API está no ar.", true);
      result.classList.remove("visible");
    } finally {
      submitBtn.disabled = false;
    }
  });

  copyBtn.addEventListener("click", async function () {
    const text = shortLink.href;
    try {
      await navigator.clipboard.writeText(text);
      copyBtn.textContent = "Copiado!";
      copyBtn.classList.add("copied");
      setTimeout(function () {
        copyBtn.textContent = "Copiar";
        copyBtn.classList.remove("copied");
      }, 2000);
    } catch {
      setMsg("Não foi possível copiar. Selecione o link manualmente.", true);
    }
  });
})();
