const CABECALHO = { "X-Parede": "1", "Content-Type": "application/json" };
const BASE = document.body.dataset.base || "";

function comBase(caminho) {
  return BASE + caminho;
}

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
  const resposta = await fetch(comBase(caminho), {
    method: "POST",
    headers: CABECALHO,
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  });
  if (!resposta.ok) {
    let mensagem = "falha na requisição";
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

function filtroSeletor(estado) {
  return {
    novo: ".filtro[href*='estado=novo']",
    aprovado: ".filtro[href*='estado=aprovado']",
    descartado: ".filtro[href*='estado=descartado']",
  }[estado];
}

function textoEstado(estado) {
  return { novo: "Novo", aprovado: "Aprovado", descartado: "Descartado" }[estado] ?? estado;
}

function atualizarNumero(el, delta) {
  const texto = el.textContent;
  const atual = parseInt(texto.match(/\((\d+)\)/)?.[1] || 0, 10);
  el.textContent = texto.replace(/\(\d+\)/, `(${atual + delta})`);
}

function atualizarContagem(anterior, seguinte) {
  if (anterior) {
    const el = document.querySelector(filtroSeletor(anterior));
    if (el) atualizarNumero(el, -1);
  }
  const el = document.querySelector(filtroSeletor(seguinte));
  if (el) atualizarNumero(el, +1);
}

function sincronizarBotoesEstado(card, estadoAtual) {
  if (!card) return;
  card.dataset.estadoAtual = estadoAtual;
  const texto = card.querySelector(".estado-texto");
  if (texto) texto.textContent = textoEstado(estadoAtual);
  card.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.classList.toggle("ativo", botao.dataset.estado === estadoAtual);
  });
}

function initLista() {
  document.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.addEventListener("click", async () => {
      const momento = botao.dataset.momento;
      const estadoSeguinte = botao.dataset.estado;
      const card = botao.closest(".card");
      const estadoAnterior = card ? card.dataset.estadoAtual : null;
      if (estadoAnterior === estadoSeguinte) {
        return;
      }
      try {
        await enviarAcao(`/momento/${momento}/estado`, { estado: estadoSeguinte });
        if (card) {
          sincronizarBotoesEstado(card, estadoSeguinte);
        }
        atualizarContagem(estadoAnterior, estadoSeguinte);
      } catch {
        // erro ja mostrado
      }
    });
  });
}

function $foto(fotoId, seletor) {
  return document.querySelector(`${seletor}[data-foto-id="${fotoId}"]`);
}

function initTrocar(momento, sai) {
  const jaAberta = document.querySelector(".troca-panel");
  if (jaAberta) {
    jaAberta.remove();
    return;
  }
  const panel = document.createElement("div");
  panel.className = "troca-panel";
  panel.setAttribute("aria-modal", "true");
  panel.setAttribute("role", "dialog");

  const fechar = document.createElement("button");
  fechar.type = "button";
  fechar.className = "fechar";
  fechar.textContent = "Fechar";
  fechar.addEventListener("click", () => panel.remove());
  panel.appendChild(fechar);

  const titulo = document.createElement("p");
  titulo.className = "titulo";
  titulo.textContent = "Toque na foto que entra";
  panel.appendChild(titulo);

  const lista = document.createElement("div");
  lista.className = "lista";
  document.querySelectorAll(".reserva img").forEach((img) => {
    const copia = document.createElement("img");
    copia.src = img.src;
    copia.alt = img.alt ?? "";
    copia.dataset.fotoId = img.dataset.fotoId;
    copia.addEventListener("click", async () => {
      try {
        await enviarAcao(`/momento/${momento}/trocar`, { sai, entra: copia.dataset.fotoId });
        panel.remove();
        location.reload();
      } catch {
        // erro ja mostrado
      }
    });
    lista.appendChild(copia);
  });
  panel.appendChild(lista);

  panel.addEventListener("click", (ev) => {
    if (ev.target === panel) panel.remove();
  });
  document.body.appendChild(panel);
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
          img.src = comBase(`/polaroid/${momento}/${fotoId}?v=${resposta.versoes[fotoId]}`);
        }
        const artigo = $foto(fotoId, "article.polaroid");
        const semLocal = Array.isArray(resposta?.sem_local) ? resposta.sem_local : [];
        if (!semLocal.includes(fotoId)) {
          const aviso = artigo ? artigo.querySelector(".falta-local") : null;
          if (aviso) aviso.remove();
          if (artigo) artigo.classList.remove("sem-local");
        }
      } catch {
        // mensagem ja mostrada por enviarAcao; texto digitado mantido no textarea
      }
    });
  });

  document.querySelectorAll("button.tirar").forEach((botao) => {
    botao.addEventListener("click", async () => {
      try {
        await enviarAcao(`/momento/${momento}/tirar`, { foto_id: botao.dataset.fotoId });
        location.reload();
      } catch {
        // erro ja mostrado
      }
    });
  });

  document.querySelectorAll("button.incluir").forEach((botao) => {
    botao.addEventListener("click", async () => {
      try {
        await enviarAcao(`/momento/${momento}/incluir`, { foto_id: botao.dataset.fotoId });
        location.reload();
      } catch {
        // erro ja mostrado
      }
    });
  });

  document.querySelectorAll("button.trocar").forEach((botao) => {
    botao.addEventListener("click", (e) => {
      e.stopPropagation();
      initTrocar(momento, botao.dataset.sai);
    });
  });

  document.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.addEventListener("click", async () => {
      try {
        const resposta = await enviarAcao(`/momento/${momento}/estado`, {
          estado: botao.dataset.estado,
        });
        if (resposta && resposta.proximo) {
          location.href = comBase(`/momento/${resposta.proximo}`);
        } else {
          location.href = comBase("/");
        }
      } catch {
        // erro ja mostrado
      }
    });
  });

  const botaoEditar = document.querySelector("button.editar-titulo");
  const editor = document.getElementById("titulo-editor");
  const inputTitulo = document.getElementById("input-titulo");
  const botaoSalvar = document.querySelector("button.salvar-titulo");
  const botaoCancelar = document.querySelector("button.cancelar-titulo");

  if (botaoEditar && editor) {
    botaoEditar.addEventListener("click", () => {
      editor.hidden = false;
      botaoEditar.hidden = true;
      if (inputTitulo) inputTitulo.focus();
    });
  }

  if (botaoCancelar && editor && botaoEditar) {
    botaoCancelar.addEventListener("click", () => {
      editor.hidden = true;
      botaoEditar.hidden = false;
    });
  }

  if (botaoSalvar && editor && botaoEditar && inputTitulo) {
    botaoSalvar.addEventListener("click", async () => {
      const texto = inputTitulo.value.trim();
      if (!texto) {
        mostrarErro("título não pode ficar vazio");
        return;
      }
      try {
        await enviarAcao(`/momento/${momento}/titulo`, { titulo: texto });
        const h1 = document.getElementById("titulo-momento");
        if (h1) h1.textContent = texto;
        editor.hidden = true;
        botaoEditar.hidden = false;
      } catch {
        // erro ja mostrado
      }
    });
  }

  const modal = document.getElementById("modal-corte");
  const containerCorte = document.getElementById("corte-imagem");
  const fotoCorte = document.getElementById("corte-foto");
  const quadrado = document.getElementById("corte-quadrado");
  const entradaTamanho = document.getElementById("corte-tamanho");
  const erroCorte = document.getElementById("corte-erro");
  let fotoEmEdicao = null;
  let estadoCorte = null;

  function desenhar() {
    if (!estadoCorte || !quadrado || !containerCorte) return;
    const rect = containerCorte.getBoundingClientRect();
    const L = rect.width;
    const A = rect.height;
    const minDim = Math.min(L, A);
    const { x, y, lado } = estadoCorte;
    const S = lado * minDim;
    const maxX = Math.max(0, 1 - S / L);
    const maxY = Math.max(0, 1 - S / A);
    const xClamped = Math.max(0, Math.min(maxX, x));
    const yClamped = Math.max(0, Math.min(maxY, y));
    estadoCorte.x = xClamped;
    estadoCorte.y = yClamped;
    quadrado.style.position = "absolute";
    quadrado.style.left = `${xClamped * L}px`;
    quadrado.style.top = `${yClamped * A}px`;
    quadrado.style.width = `${S}px`;
    quadrado.style.height = `${S}px`;
  }

  function redesenharAjustandoCentro() {
    if (!estadoCorte || !quadrado || !containerCorte) return;
    const rect = containerCorte.getBoundingClientRect();
    const L = rect.width;
    const A = rect.height;
    const minDim = Math.min(L, A);
    const SAtual = estadoCorte.lado * minDim;
    const cx = estadoCorte.x + SAtual / (2 * L);
    const cy = estadoCorte.y + SAtual / (2 * A);
    const ladoNovo = parseFloat(entradaTamanho.value) / 100;
    const SNovo = ladoNovo * minDim;
    estadoCorte.lado = ladoNovo;
    estadoCorte.x = Math.max(0, Math.min(1 - SNovo / L, cx - SNovo / (2 * L)));
    estadoCorte.y = Math.max(0, Math.min(1 - SNovo / A, cy - SNovo / (2 * A)));
    desenhar();
  }

  document.querySelectorAll("button.ajustar-corte").forEach((botao) => {
    botao.addEventListener("click", () => {
      const fotoId = botao.dataset.fotoId;
      const artigo = botao.closest("article.polaroid");
      fotoEmEdicao = fotoId;
      estadoCorte = null;
      if (imagemCorteDisponivel() && artigo) {
        const x = parseFloat(artigo.dataset.corteX ?? "0");
        const y = parseFloat(artigo.dataset.corteY ?? "0");
        const lado = parseFloat(artigo.dataset.corteLado ?? "1");
        estadoCorte = { x, y, lado };
        fotoCorte.src = comBase(`/foto/${fotoId}`);
      }
      if (entradaTamanho && estadoCorte) {
        entradaTamanho.value = Math.round(estadoCorte.lado * 100);
      }
      if (modal) modal.hidden = false;
      if (erroCorte) erroCorte.hidden = true;
      if (estadoCorte && fotoCorte && fotoCorte.complete) {
        desenhar();
      }
    });
  });

  if (fotoCorte) {
    fotoCorte.addEventListener("load", () => {
      desenhar();
    });
  }

  const areaCorte = document.querySelector(".corte-visual");
  if (areaCorte && quadrado) {
    areaCorte.addEventListener("pointerdown", (e) => {
      if (!estadoCorte) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      e.preventDefault();
      const qRect = quadrado.getBoundingClientRect();
      const offsetX = e.clientX - qRect.left;
      const offsetY = e.clientY - qRect.top;

      const mover = (ev) => {
        const cr = containerCorte.getBoundingClientRect();
        const L = cr.width;
        const A = cr.height;
        const S = quadrado.offsetWidth || 0;
        let x = ev.clientX - cr.left - offsetX;
        let y = ev.clientY - cr.top - offsetY;
        x = Math.max(0, Math.min(cr.width - S, x));
        y = Math.max(0, Math.min(cr.height - S, y));
        estadoCorte.x = x / L;
        estadoCorte.y = y / A;
        desenhar();
      };

      const parar = () => {
        document.removeEventListener("pointermove", mover);
        document.removeEventListener("pointerup", parar);
        document.removeEventListener("pointercancel", parar);
      };

      document.addEventListener("pointermove", mover);
      document.addEventListener("pointerup", parar);
      document.addEventListener("pointercancel", parar);
    });
  }

  if (entradaTamanho) {
    entradaTamanho.addEventListener("input", () => {
      redesenharAjustandoCentro();
      desenhar();
    });
  }

  window.addEventListener("resize", desenhar);

  document.getElementById("corte-fechar").addEventListener("click", () => {
    if (modal) modal.hidden = true;
    fotoEmEdicao = null;
    estadoCorte = null;
  });

  document.getElementById("corte-salvar").addEventListener("click", async () => {
    if (!fotoEmEdicao || !estadoCorte || !quadrado || !containerCorte) return;
    try {
      const rect = containerCorte.getBoundingClientRect();
      const L = rect.width;
      const A = rect.height;
      const S = quadrado.offsetWidth || 0;
      const x = parseFloat(quadrado.style.left) / L;
      const y = parseFloat(quadrado.style.top) / A;
      const lado = S / Math.min(L, A);
      const resposta = await enviarAcao(`/momento/${momento}/corte`, {
        foto_id: fotoEmEdicao,
        corte: [x, y, lado],
      });
      if (modal) modal.hidden = true;
      const img = $foto(fotoEmEdicao, "img.foto-polaroid");
      if (img && resposta && resposta.versoes) {
        img.src = comBase(`/polaroid/${momento}/${fotoEmEdicao}?v=${resposta.versoes[fotoEmEdicao]}`);
      }
      const artigo = $foto(fotoEmEdicao, "article.polaroid");
      if (artigo) {
        artigo.dataset.corteX = String(x);
        artigo.dataset.corteY = String(y);
        artigo.dataset.corteLado = String(lado);
      }
    } catch {
      // mensagem ja mostrada
    }
    fotoEmEdicao = null;
    estadoCorte = null;
  });
}

function imagemCorteDisponivel() {
  return document.getElementById("corte-foto") !== null;
}

document.addEventListener("DOMContentLoaded", () => {
  const pagina = document.body.dataset.pagina;
  if (pagina === "lista") {
    initLista();
  } else if (pagina === "momento") {
    initMomento();
  }
});
