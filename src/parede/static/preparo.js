const BASE = document.body.dataset.base || "";

const barra = document.getElementById("barra");
const etapa = document.getElementById("etapa");
const percentual = document.getElementById("percentual");
const contador = document.getElementById("contador");
const mensagem = document.getElementById("mensagem");
const botaoTentar = document.getElementById("tentar-novamente");

let timerId = null;

function nomeEtapa(fase) {
  return {
    parado: "Parado",
    lendo: "Lendo suas fotos",
    medindo: "Avaliando as fotos",
    escolhendo: "Escolhendo as melhores",
    pronto: "Pronto",
    erro: "Erro no preparo",
  }[fase] || fase;
}

function atualizar(situacao) {
  const fase = situacao.fase;
  const feitas = situacao.feitas;
  const total = situacao.total;
  const pct = situacao.percentual;

  if (barra) barra.style.width = `${pct}%`;
  if (etapa) etapa.textContent = nomeEtapa(fase);
  if (percentual) percentual.textContent = `${pct}%`;
  if (contador) {
    if (total === 0) {
      contador.textContent = String(feitas);
    } else {
      const faltam = Math.max(0, total - feitas);
      contador.textContent = `${feitas} de ${total} (faltam ${faltam})`;
    }
  }
  if (mensagem) mensagem.textContent = situacao.mensagem;
  if (botaoTentar) botaoTentar.hidden = fase !== "erro";
}

async function consultar() {
  let resposta;
  try {
    resposta = await fetch(`${BASE}/preparo/status`);
  } catch {
    // Continua consultando se uma consulta falhar.
    return;
  }
  if (!resposta.ok) {
    // Continua consultando se uma consulta falhar.
    return;
  }
  const dados = await resposta.json();
  atualizar(dados);
  if (dados.fase === "pronto" && BASE) {
    location.href = BASE + "/";
  }
}

function iniciarConsulta() {
  if (timerId !== null) {
    clearInterval(timerId);
  }
  consultar();
  timerId = setInterval(consultar, 2000);
}

if (botaoTentar) {
  botaoTentar.addEventListener("click", () => {
    fetch(`${BASE}/preparo/iniciar`, {
      method: "POST",
      headers: { "X-Parede": "1" },
    }).catch(() => {
      // Continua consultando mesmo se o pedido falhar.
    });
  });
}

document.addEventListener("DOMContentLoaded", iniciarConsulta);
