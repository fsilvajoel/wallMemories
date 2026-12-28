const CABECALHO = { "X-Parede": "1", "Content-Type": "application/json" };

function elementoErro() {
  return document.getElementById("erro");
}

function mostrarErro(mensagem) {
  const elemento = elementoErro();
  if (elemento) {
    elemento.textContent = mensagem;
    elemento.style.display = "flex";
  }
}

function esconderErro() {
  const elemento = elementoErro();
  if (elemento) {
    elemento.style.display = "none";
  }
}

async function api(caminho, corpo) {
  esconderErro();
  const resposta = await fetch(caminho, {
    method: "POST",
    headers: CABECALHO,
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  });
  if (!resposta.ok) {
    let mensagem = "falha na requisicao";
    try {
      const corpoErro = await resposta.json();
      if (corpoErro && corpoErro.erro) {
        mensagem = corpoErro.erro;
      }
    } catch {}
    throw new Error(mensagem);
  }
  return await resposta.json();
}

async function enviarAcao(caminho, corpo) {
  try {
    return await api(caminho, corpo);
  } catch (erro) {
    mostrarErro(erro.message);
    throw erro;
  }
}

function initLista() {
  document.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.addEventListener("click", async () => {
      const momento = botao.dataset.momento;
      const estado = botao.dataset.estado;
      await enviarAcao(`/momento/${momento}/estado`, { estado });
      location.reload();
    });
  });
}

function $foto(fotoId, seletor) {
  return document.querySelector(`${seletor}[data-foto-id="${fotoId}"]`);
}

function initMomento() {
  const momento = document.body.dataset.momento;

  document.querySelectorAll("button.salvar-legenda").forEach((botao) => {
    botao.addEventListener("click", async () => {
      const fotoId = botao.dataset.fotoId;
      const textarea = $foto(fotoId, "textarea.legenda");
      const texto = textarea === null ? "" : textarea.value;
      try {
        const resposta = await enviarAcao(`/momento/${momento}/legenda`, {
          foto_id: fotoId,
          texto,
        });
        const status = $foto(fotoId, ".status-salvo");
        if (status) {
          status.textContent = "Salvo";
          status.hidden = false;
          setTimeout(() => {
            status.hidden = true;
          }, 1500);
        }
        const img = $foto(fotoId, "img.foto-polaroid");
        if (img && resposta && resposta.versoes) {
          img.src = `/polaroid/${momento}/${fotoId}?v=${resposta.versoes[fotoId]}`;
        }
      } catch {
        // mensagem ja mostrada por enviarAcao; texto digitado mantido no textarea
      }
    });
  });

  document.querySelectorAll("button.tirar").forEach((botao) => {
    botao.addEventListener("click", async () => {
      await enviarAcao(`/momento/${momento}/tirar`, { foto_id: botao.dataset.fotoId });
      location.reload();
    });
  });

  document.querySelectorAll("button.incluir").forEach((botao) => {
    botao.addEventListener("click", async () => {
      await enviarAcao(`/momento/${momento}/incluir`, { foto_id: botao.dataset.fotoId });
      location.reload();
    });
  });

  document.querySelectorAll("button.trocar").forEach((botao) => {
    botao.addEventListener("click", async () => {
      await enviarAcao(`/momento/${momento}/trocar`, {
        sai: botao.dataset.sai,
        entra: botao.dataset.entra,
      });
      location.reload();
    });
  });

  document.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.addEventListener("click", async () => {
      await enviarAcao(`/momento/${momento}/estado`, { estado: botao.dataset.estado });
      location.reload();
    });
  });

  const modal = document.getElementById("modal-corte");
  const imagemCorte = document.getElementById("corte-imagem");
  const quadrado = document.getElementById("corte-quadrado");
  const entradaX = document.getElementById("corte-x");
  const entradaY = document.getElementById("corte-y");
  const entradaLado = document.getElementById("corte-lado");
  const erroCorte = document.getElementById("corte-erro");
  let fotoEmEdicao = null;

  document.querySelectorAll("button.ajustar-corte").forEach((botao) => {
    botao.addEventListener("click", () => {
      const fotoId = botao.dataset.fotoId;
      const artigo = botao.closest("article.polaroid");
      fotoEmEdicao = fotoId;
      if (imagemCorte && artigo) {
        const img = artigo.querySelector("img.foto-polaroid");
        imagemCorte.src = img === null ? "" : img.src;
      }
      if (entradaX && artigo) {
        entradaX.value = artigo.dataset.corteX ?? "0";
        entradaY.value = artigo.dataset.corteY ?? "0";
        entradaLado.value = artigo.dataset.corteLado ?? "1";
      }
      atualizarQuadrado();
      if (modal) modal.hidden = false;
      if (erroCorte) erroCorte.hidden = true;
    });
  });

  function atualizarQuadrado() {
    if (!quadrado || !imagemCorte) return;
    const x = parseFloat(entradaX.value) || 0;
    const y = parseFloat(entradaY.value) || 0;
    const lado = parseFloat(entradaLado.value) || 0;
    quadrado.style.left = `${x * 100}%`;
    quadrado.style.top = `${y * 100}%`;
    quadrado.style.width = `${lado * 100}%`;
    quadrado.style.height = `${lado * 100}%`;
  }

  [entradaX, entradaY, entradaLado].forEach((entrada) => {
    entrada.addEventListener("input", atualizarQuadrado);
  });

  if (imagemCorte) {
    imagemCorte.addEventListener("load", atualizarQuadrado);
  }

  document.getElementById("corte-fechar").addEventListener("click", () => {
    if (modal) modal.hidden = true;
    fotoEmEdicao = null;
  });

  document.getElementById("corte-salvar").addEventListener("click", async () => {
    if (!fotoEmEdicao) return;
    try {
      await enviarAcao(`/momento/${momento}/corte`, {
        foto_id: fotoEmEdicao,
        corte: [
          parseFloat(entradaX.value) || 0,
          parseFloat(entradaY.value) || 0,
          parseFloat(entradaLado.value) || 0,
        ],
      });
      if (modal) modal.hidden = true;
      location.reload();
    } catch {
      // mensagem ja mostrada
    }
    fotoEmEdicao = null;
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const pagina = document.body.dataset.pagina;
  if (pagina === "lista") {
    initLista();
  } else if (pagina === "momento") {
    initMomento();
  }
});
