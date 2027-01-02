const corpo = document.body;
const base = corpo.dataset.base;
const nome = corpo.dataset.nome;

const input = document.getElementById("chave");
const erro = document.getElementById("erro");
const botao = document.getElementById("salvar");

botao.addEventListener("click", async () => {
  const chave = input.value;
  erro.hidden = true;
  botao.disabled = true;
  try {
    const resposta = await fetch(`${base}/chave`, {
      method: "POST",
      headers: {
        "X-Parede": "1",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ chave }),
    });
    if (!resposta.ok) {
      let mensagem = "falha na requisição";
      try {
        const corpoErro = await resposta.json();
        if (corpoErro && corpoErro.erro) {
          mensagem = corpoErro.erro;
        }
      } catch {}
      erro.textContent = mensagem;
      erro.hidden = false;
      return;
    }
    location.href = `${base}/`;
  } finally {
    botao.disabled = false;
  }
});
