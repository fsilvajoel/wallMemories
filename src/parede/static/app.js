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

function atualizarContagem(estado, delta) {
  const seletor = {
    novo: ".filtro[href*='estado=novo']",
    aprovado: ".filtro[href*='estado=aprovado']",
    descartado: ".filtro[href*='estado=descartado']",
  }[estado];
  const el = document.querySelector(seletor);
  if (!el) return;
  const texto = el.textContent;
  const novo = (texto.match(/\((\d+)\)/)?.[1] || 0) + delta;
  el.textContent = texto.replace(/\(\d+\)/, `(${novo})`);
}

function initLista() {
  document.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.addEventListener("click", async () => {
      const momento = botao.dataset.momento;
      const estado = botao.dataset.estado;
      try {
        await enviarAcao(`/momento/${momento}/estado`, { estado });
        const card = botao.closest(".card");
        if (card) card.style.opacity = "0.5";
        if (estado === "aprovado") {
          atualizarContagem("aprovado", 1);
          atualizarContagem("novo", -1);
        } else if (estado === "descartado") {
          atualizarContagem("descartado", 1);
          atualizarContagem("novo", -1);
        }
      } catch {
        // erro ja mostrado
      }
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
      const sai = botao.dataset.sai;
      const jaAberta = document.querySelector(".tira-selecao");
      if (jaAberta) {
        jaAberta.remove();
        return;
      }
      const div = document.createElement("div");
      div.className = "tira-selecao";
      div.style.position = "fixed";
      div.style.inset = "0";
      div.style.background = "rgba(0,0,0,0.6)";
      div.style.display = "flex";
      div.style.flexDirection = "column";
      div.style.zIndex = "40";
      const fechar = document.createElement("button");
      fechar.textContent = "Fechar";
      fechar.style.alignSelf = "flex-end";
      fechar.style.margin = "12px";
      fechar.addEventListener("click", () => div.remove());
      div.appendChild(fechar);
      const lista = document.createElement("div");
      lista.style.padding = "12px";
      lista.style.overflowY = "auto";
      lista.style.flex = "1";
      const t = document.createElement("p");
      t.textContent = "Toque na reserva que entra";
      t.style.margin = "0 0 8px 0";
      t.style.fontWeight = "bold";
      lista.appendChild(t);
      document.querySelectorAll(".reserva img").forEach((img) => {
        const copia = document.createElement("img");
        copia.src = img.src;
        copia.style.width = "90px";
        copia.style.height = "90px";
        copia.style.objectFit = "cover";
        copia.style.margin = "6px";
        copia.style.borderRadius = "4px";
        copia.dataset.fotoId = img.dataset.fotoId;
        copia.addEventListener("click", async () => {
          try {
            await enviarAcao(`/momento/${momento}/trocar`, { sai, entra: copia.dataset.fotoId });
            div.remove();
            location.reload();
          } catch {
            // erro ja mostrado
          }
        });
        lista.appendChild(copia);
      });
      div.appendChild(lista);
      div.addEventListener("click", (ev) => {
        if (ev.target === div) div.remove();
      });
      document.body.appendChild(div);
    });
  });

  document.querySelectorAll("button[data-estado]").forEach((botao) => {
    botao.addEventListener("click", async () => {
      try {
        await enviarAcao(`/momento/${momento}/estado`, { estado: botao.dataset.estado });
        location.reload();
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
  const imagemCorte = document.getElementById("corte-imagem");
  const quadrado = document.getElementById("corte-quadrado");
  const entradaTamanho = document.getElementById("corte-tamanho");
  const erroCorte = document.getElementById("corte-erro");
  let fotoEmEdicao = null;
  let escalaCorte = 1;
  let offsetXCorte = 0;
  let offsetYCorte = 0;
  let larguraImgCorte = 0;
  let alturaImgCorte = 0;

  document.querySelectorAll("button.ajustar-corte").forEach((botao) => {
    botao.addEventListener("click", () => {
      const fotoId = botao.dataset.fotoId;
      const artigo = botao.closest("article.polaroid");
      fotoEmEdicao = fotoId;
      if (imagemCorte && artigo) {
        const img = artigo.querySelector("img.foto-polaroid");
        if (img) {
          imagemCorte.src = `/foto/${fotoId}`;
        }
      }
      if (entradaTamanho && artigo) {
        entradaTamanho.value = artigo.dataset.corteLado ? Math.round(parseFloat(artigo.dataset.corteLado) * 100) : 100;
      }
      if (modal) modal.hidden = false;
      if (erroCorte) erroCorte.hidden = true;
    });
  });

  function atualizarQuadrado() {
    if (!quadrado || !imagemCorte || !entradaTamanho) return;
    const rect = imagemCorte.getBoundingClientRect();
    const lado = parseFloat(entradaTamanho.value) / 100;
    const ladoPx = Math.min(larguraImgCorte, alturaImgCorte) * lado * escalaCorte;
    quadrado.style.left = `${offsetXCorte}px`;
    quadrado.style.top = `${offsetYCorte}px`;
    quadrado.style.width = `${ladoPx}px`;
    quadrado.style.height = `${ladoPx}px`;
  }

  if (imagemCorte) {
    imagemCorte.addEventListener("load", () => {
      const rect = imagemCorte.getBoundingClientRect();
      larguraImgCorte = imagemCorte.naturalWidth || imagemCorte.clientWidth;
      alturaImgCorte = imagemCorte.naturalHeight || imagemCorte.clientHeight;
      const escalaX = rect.width / larguraImgCorte;
      const escalaY = rect.height / alturaImgCorte;
      escalaCorte = Math.min(escalaX, escalaY);
      offsetXCorte = (rect.width - larguraImgCorte * escalaCorte) / 2;
      offsetYCorte = (rect.height - alturaImgCorte * escalaCorte) / 2;
      atualizarQuadrado();
    });

    imagemCorte.addEventListener("pointerdown", (e) => {
      if (!fotoEmEdicao) return;
      const rect = imagemCorte.getBoundingClientRect();
      const lado = parseFloat(entradaTamanho.value) / 100;
      const ladoPx = Math.min(larguraImgCorte, alturaImgCorte) * lado * escalaCorte;
      const maxX = rect.width - ladoPx;
      const maxY = rect.height - ladoPx;
      let xAtual = Math.max(0, Math.min(maxX, parseFloat(quadrado.style.left) || 0));
      let yAtual = Math.max(0, Math.min(maxY, parseFloat(quadrado.style.top) || 0));

      const mover = (ev) => {
        let x = ev.clientX - rect.left - ladoPx / 2;
        let y = ev.clientY - rect.top - ladoPx / 2;
        x = Math.max(0, Math.min(maxX, x));
        y = Math.max(0, Math.min(maxY, y));
        xAtual = x;
        yAtual = y;
        quadrado.style.left = `${x}px`;
        quadrado.style.top = `${y}px`;
      };

      const parar = () => {
        document.removeEventListener("pointermove", mover);
        document.removeEventListener("pointerup", parar);
        document.removeEventListener("pointercancel", parar);
        quadrado.style.left = `${xAtual}px`;
        quadrado.style.top = `${yAtual}px`;
      };

      document.addEventListener("pointermove", mover);
      document.addEventListener("pointerup", parar);
      document.addEventListener("pointercancel", parar);
    });
  }

  document.getElementById("corte-fechar").addEventListener("click", () => {
    if (modal) modal.hidden = true;
    fotoEmEdicao = null;
  });

  document.getElementById("corte-salvar").addEventListener("click", async () => {
    if (!fotoEmEdicao) return;
    try {
      const x = parseFloat(quadrado.style.left) / (larguraImgCorte * escalaCorte);
      const y = parseFloat(quadrado.style.top) / (alturaImgCorte * escalaCorte);
      const lado = parseFloat(entradaTamanho.value) / 100;
      await enviarAcao(`/momento/${momento}/corte`, {
        foto_id: fotoEmEdicao,
        corte: [x, y, lado],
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
