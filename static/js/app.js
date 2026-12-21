document.addEventListener("DOMContentLoaded", () => {
    inicializarAbasAutenticacao();
    inicializarToggleSenha();
    inicializarCapturaFoto();
    inicializarCountdownBloqueio();
    inicializarMarcarComoFeita();
    inicializarHistorico();
});

function obterCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
}

/* -------------------------------------------------------------------------- */
/* 1. Abas de Autenticação (Já tenho conta / Não tenho conta)                 */
/* -------------------------------------------------------------------------- */
function inicializarAbasAutenticacao() {
    const botoes = document.querySelectorAll("[data-auth-tab]");
    const painelLogin = document.getElementById("painel-login");
    const painelCadastro = document.getElementById("painel-cadastro");

    if (!botoes.length || !painelLogin || !painelCadastro) return;

    const ativarAba = (aba) => {
        const ehLogin = aba === "login";
        painelLogin.classList.toggle("hidden", !ehLogin);
        painelCadastro.classList.toggle("hidden", ehLogin);

        botoes.forEach((btn) => {
            const ativo = btn.dataset.authTab === aba;
            btn.setAttribute("aria-selected", ativo ? "true" : "false");
            btn.classList.toggle("bg-pastel-red", ativo);
            btn.classList.toggle("text-white", ativo);
            btn.classList.toggle("shadow-sm", ativo);
            btn.classList.toggle("text-pastel-muted", !ativo);
            btn.classList.toggle("hover:text-pastel-ink", !ativo);
        });
    };

    botoes.forEach((btn) => {
        btn.addEventListener("click", () => ativarAba(btn.dataset.authTab));
    });
}

function inicializarToggleSenha() {
    document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const input = document.getElementById(btn.dataset.togglePassword);
            if (!input) return;
            input.type = input.type === "password" ? "text" : "password";
        });
    });
}

/* -------------------------------------------------------------------------- */
/* 2. Captura de Foto (Câmera / Galeria) + Compressão + UX Nielsen + Cancelar */
/* -------------------------------------------------------------------------- */
async function comprimirImagemCliente(arquivo, maxDim = 640, qualidade = 0.75) {
    // Comprime fotos pesadas de celular no navegador com fallback seguro (evita travar em HEIC/Android)
    return new Promise((resolve) => {
        let finalizado = false;
        const concluir = (resultado) => {
            if (finalizado) return;
            finalizado = true;
            resolve(resultado);
        };

        const timeoutSeguranca = window.setTimeout(() => concluir(arquivo), 4000);
        const img = new Image();
        const url = URL.createObjectURL(arquivo);

        img.onload = () => {
            window.clearTimeout(timeoutSeguranca);
            URL.revokeObjectURL(url);
            let { width, height } = img;
            if (!width || !height) {
                concluir(arquivo);
                return;
            }
            if (width > maxDim || height > maxDim) {
                const escala = Math.min(maxDim / width, maxDim / height);
                width = Math.round(width * escala);
                height = Math.round(height * escala);
            }

            const canvas = document.createElement("canvas");
            canvas.width = width;
            canvas.height = height;
            const ctx = canvas.getContext("2d");
            if (!ctx) {
                concluir(arquivo);
                return;
            }
            ctx.fillStyle = "#FFFFFF";
            ctx.fillRect(0, 0, width, height);
            ctx.drawImage(img, 0, 0, width, height);

            try {
                canvas.toBlob(
                    (blob) => {
                        if (!blob || blob.size >= arquivo.size) {
                            concluir(arquivo);
                            return;
                        }
                        concluir(blob);
                    },
                    "image/jpeg",
                    qualidade
                );
            } catch {
                concluir(arquivo);
            }
        };

        img.onerror = () => {
            window.clearTimeout(timeoutSeguranca);
            URL.revokeObjectURL(url);
            concluir(arquivo);
        };

        img.src = url;
    });
}

function inicializarCapturaFoto() {
    const form = document.getElementById("form-identificar");
    const inputCamera = document.getElementById("input-camera");
    const inputGaleria = document.getElementById("input-galeria");
    const btnCamera = document.getElementById("btn-abrir-camera");
    const btnGaleria = document.getElementById("btn-abrir-galeria");
    const btnTrocar = document.getElementById("btn-trocar-foto");
    const btnTirarOutra = document.getElementById("btn-tirar-outra");
    const btnEnviar = document.getElementById("btn-enviar-analise");
    const btnCancelar = document.getElementById("btn-cancelar-analise");
    const areaCaptura = document.getElementById("area-captura");
    const areaPreview = document.getElementById("area-preview");
    const imgPreview = document.getElementById("img-preview");
    const previewMeta = document.getElementById("preview-meta");
    const loadingOverlay = document.getElementById("loading-overlay");
    const loadingStatus = document.getElementById("loading-status-text");
    const loadingTimer = document.getElementById("loading-timer");
    const loadingSteps = document.getElementById("loading-steps");

    if (!form || !inputCamera || !inputGaleria) return;

    let previewObjectUrl = null;
    let arquivoAtual = null;
    let abortController = null;
    let timerInterval = null;
    let etapaTimeout = null;

    const atualizarEtapaVisual = (etapaAtiva) => {
        if (!loadingSteps) return;
        loadingSteps.querySelectorAll("li[data-step]").forEach((li) => {
            const num = Number(li.dataset.step);
            const dot = li.querySelector(".step-dot");
            if (num < etapaAtiva) {
                li.className = "flex items-center gap-2.5 font-semibold text-pastel-sageText";
                if (dot) {
                    dot.className =
                        "step-dot w-5 h-5 rounded-full bg-pastel-sageText text-white font-bold flex items-center justify-center text-[10px] shrink-0";
                    dot.textContent = "✓";
                }
            } else if (num === etapaAtiva) {
                li.className = "flex items-center gap-2.5 font-bold text-pastel-ink";
                if (dot) {
                    dot.className =
                        "step-dot w-5 h-5 rounded-full bg-pastel-red text-white ring-2 ring-pastel-blushBorder flex items-center justify-center text-[10px] shrink-0";
                    dot.textContent = String(num);
                }
            } else {
                li.className = "flex items-center gap-2.5 font-medium text-pastel-dim";
                if (dot) {
                    dot.className =
                        "step-dot w-5 h-5 rounded-full bg-white border border-pastel-border text-pastel-dim flex items-center justify-center text-[10px] shrink-0";
                    dot.textContent = String(num);
                }
            }
        });
    };

    const encerrarLoading = () => {
        if (timerInterval) {
            window.clearInterval(timerInterval);
            timerInterval = null;
        }
        if (etapaTimeout) {
            window.clearTimeout(etapaTimeout);
            etapaTimeout = null;
        }
        loadingOverlay?.classList.add("hidden");
        if (btnEnviar) btnEnviar.disabled = false;
    };

    const resetarCaptura = () => {
        arquivoAtual = null;
        inputCamera.value = "";
        inputGaleria.value = "";
        inputCamera.removeAttribute("name");
        inputGaleria.removeAttribute("name");
        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = null;
        }
        imgPreview.src = "";
        areaPreview.classList.add("hidden");
        areaCaptura.classList.remove("hidden");
    };

    const exibirPreview = (inputAtivo, inputInativo) => {
        const arquivo = inputAtivo.files && inputAtivo.files[0];
        if (!arquivo) return;

        // No Android, fotos da galeria podem vir sem MIME ou como application/octet-stream
        if (
            arquivo.type &&
            !arquivo.type.startsWith("image/") &&
            arquivo.type !== "application/octet-stream"
        ) {
            mostrarToast("Escolha uma foto em JPG, PNG ou WEBP.", "erro");
            resetarCaptura();
            return;
        }

        inputAtivo.setAttribute("name", "foto");
        inputInativo.removeAttribute("name");
        try {
            inputInativo.value = "";
        } catch {
            // Ignora em navegadores que restringem limpar input file
        }
        arquivoAtual = arquivo;

        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
        }
        previewObjectUrl = URL.createObjectURL(arquivo);
        imgPreview.onerror = () => {
            const reader = new FileReader();
            reader.onload = () => {
                if (typeof reader.result === "string") {
                    imgPreview.src = reader.result;
                }
            };
            reader.readAsDataURL(arquivo);
        };
        imgPreview.src = previewObjectUrl;

        const tamanhoKB = Math.max(1, Math.round(arquivo.size / 1024));
        const tamanhoFmt = tamanhoKB >= 1024 ? `${(tamanhoKB / 1024).toFixed(2)} MB` : `${tamanhoKB} KB`;
        previewMeta.textContent = `${arquivo.name || "Foto"} · ${tamanhoFmt}`;

        areaCaptura.classList.add("hidden");
        areaPreview.classList.remove("hidden");
    };

    // Acessibilidade por teclado nos labels nativos (click já é nativo do HTML <label for="...">)
    [btnCamera, btnGaleria].forEach((lbl) => {
        lbl?.addEventListener("keydown", (event) => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                lbl.click();
            }
        });
    });
    btnTrocar?.addEventListener("click", resetarCaptura);
    btnTirarOutra?.addEventListener("click", () => {
        resetarCaptura();
        inputCamera.click();
    });

    btnCancelar?.addEventListener("click", () => {
        if (abortController) {
            abortController.abort();
            abortController = null;
        }
        encerrarLoading();
        mostrarToast("Análise cancelada.", "erro");
    });

    inputCamera.addEventListener("change", () => exibirPreview(inputCamera, inputGaleria));
    inputGaleria.addEventListener("change", () => exibirPreview(inputGaleria, inputCamera));

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (!arquivoAtual) {
            mostrarToast("Escolha ou tire uma foto primeiro.", "erro");
            return;
        }

        if (btnEnviar) btnEnviar.disabled = true;
        loadingOverlay?.classList.remove("hidden");
        atualizarEtapaVisual(1);

        let segundos = 0;
        if (loadingTimer) loadingTimer.textContent = "0s";
        if (loadingStatus) loadingStatus.textContent = "Só alguns segundos.";

        timerInterval = window.setInterval(() => {
            segundos += 1;
            if (loadingTimer) loadingTimer.textContent = `${segundos}s`;
            if (segundos === 12 && loadingStatus) {
                loadingStatus.textContent = "Quase pronto, só mais um instante...";
            }
        }, 1000);

        abortController = new AbortController();

        try {
            // Etapa 1: Comprimir imagem no navegador antes do upload (640px = envio ultra-rápido)
            const arquivoOtimizado = await comprimirImagemCliente(arquivoAtual, 640, 0.75);
            if (abortController.signal.aborted) return;

            // Etapa 2: Enviar para a IA
            atualizarEtapaVisual(2);
            etapaTimeout = window.setTimeout(() => atualizarEtapaVisual(3), 2600);

            const formData = new FormData();
            const nomeEnvio =
                arquivoOtimizado instanceof File && arquivoOtimizado.name
                    ? arquivoOtimizado.name
                    : "ingredientes.jpg";
            formData.append("foto", arquivoOtimizado, nomeEnvio);
            const csrfToken = obterCsrfToken();
            if (csrfToken) {
                formData.append("csrf_token", csrfToken);
            }

            const resposta = await fetch(form.action, {
                method: "POST",
                headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {},
                body: formData,
                signal: abortController.signal,
            });

            const html = await resposta.text();
            const doc = new DOMParser().parseFromString(html, "text/html");
            const novoCsrfMeta = doc.querySelector('meta[name="csrf-token"]');
            const csrfMetaAtual = document.querySelector('meta[name="csrf-token"]');
            if (novoCsrfMeta && csrfMetaAtual) {
                csrfMetaAtual.setAttribute("content", novoCsrfMeta.getAttribute("content") || "");
            }
            const novoMain = doc.querySelector("main");
            const mainAtual = document.querySelector("main");

            encerrarLoading();

            if (novoMain && mainAtual) {
                mainAtual.innerHTML = novoMain.innerHTML;
                window.scrollTo({ top: 0, behavior: "smooth" });
                // Re-vincula eventos para a nova tela (Marcar como feita, nova captura ou countdown de bloqueio)
                inicializarCapturaFoto();
                inicializarCountdownBloqueio();
                inicializarMarcarComoFeita();
            } else {
                window.location.reload();
            }
        } catch (erro) {
            encerrarLoading();
            if (erro && erro.name === "AbortError") {
                return;
            }
            mostrarToast(
                "Algo deu errado. Confira sua conexão e tente de novo.",
                "erro"
            );
        }
    });
}

/* -------------------------------------------------------------------------- */
/* 3. Botão "Marcar como feita" via AJAX                                      */
/* -------------------------------------------------------------------------- */
function criarConteudoBotaoSpinner(texto) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "w-4 h-4 animate-spin");
    svg.setAttribute("fill", "none");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");

    const circle = document.createElementNS(ns, "circle");
    circle.setAttribute("class", "opacity-25");
    circle.setAttribute("cx", "12");
    circle.setAttribute("cy", "12");
    circle.setAttribute("r", "10");
    circle.setAttribute("stroke", "currentColor");
    circle.setAttribute("stroke-width", "4");

    const path = document.createElementNS(ns, "path");
    path.setAttribute("class", "opacity-75");
    path.setAttribute("fill", "currentColor");
    path.setAttribute("d", "M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z");

    svg.append(circle, path);
    const span = document.createElement("span");
    span.textContent = texto;
    return [svg, span];
}

function criarConteudoBotaoCheck(texto) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "w-5 h-5");
    svg.setAttribute("fill", "none");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2.5");
    svg.setAttribute("aria-hidden", "true");

    const path = document.createElementNS(ns, "path");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    path.setAttribute("d", "M5 13l4 4L19 7");

    svg.appendChild(path);
    const span = document.createElement("span");
    span.textContent = texto;
    return [svg, span];
}

function inicializarMarcarComoFeita() {
    const payloadScript = document.getElementById("receitas-payload-map");
    if (!payloadScript) return;

    let dados;
    try {
        dados = JSON.parse(payloadScript.textContent || "{}");
    } catch {
        return;
    }

    const botoes = document.querySelectorAll("[data-marcar-feita]");
    botoes.forEach((btn) => {
        btn.addEventListener("click", async () => {
            const chave = btn.dataset.marcarFeita;
            const receita = dados.mapa && dados.mapa[chave];
            if (!receita || btn.dataset.salva === "true") return;

            const nosOriginais = Array.from(btn.childNodes).map((node) => node.cloneNode(true));
            btn.disabled = true;
            btn.replaceChildren(...criarConteudoBotaoSpinner("Salvando..."));

            try {
                const headers = { "Content-Type": "application/json" };
                const csrfToken = obterCsrfToken();
                if (csrfToken) {
                    headers["X-CSRF-Token"] = csrfToken;
                }

                const resposta = await fetch("/api/receitas/marcar-feita", {
                    method: "POST",
                    headers,
                    body: JSON.stringify({
                        ...receita,
                        itens_identificados: dados.itens_identificados || [],
                    }),
                });
                const json = await resposta.json();

                if (!resposta.ok || !json.ok) {
                    throw new Error(json.erro || "Erro ao salvar receita.");
                }

                btn.dataset.salva = "true";
                btn.className =
                    "w-full min-h-[48px] py-3 px-5 rounded-xl bg-pastel-sageBg text-pastel-sageText border border-pastel-sageBorder font-bold text-sm flex items-center justify-center gap-2 cursor-default";
                btn.replaceChildren(...criarConteudoBotaoCheck("Salva no histórico"));
                mostrarToast(json.mensagem || "Receita salva no histórico!", "sucesso");
            } catch (erro) {
                btn.disabled = false;
                btn.replaceChildren(...nosOriginais);
                mostrarToast(erro.message || "Não foi possível salvar agora.", "erro");
            }
        });
    });
}

/* -------------------------------------------------------------------------- */
/* 4. Histórico: Filtro instantâneo + Modal com Modo de Preparo Completo      */
/* -------------------------------------------------------------------------- */
function inicializarHistorico() {
    const buscaInput = document.getElementById("busca-historico");
    const cards = document.querySelectorAll(".card-historico");
    const semResultado = document.getElementById("sem-resultado-busca");

    if (buscaInput && cards.length) {
        buscaInput.addEventListener("input", () => {
            const termo = buscaInput.value.trim().toLowerCase();
            let visiveis = 0;
            cards.forEach((card) => {
                const texto = card.dataset.search || "";
                const mostrar = !termo || texto.includes(termo);
                card.classList.toggle("hidden", !mostrar);
                if (mostrar) visiveis += 1;
            });
            semResultado?.classList.toggle("hidden", visiveis > 0);
        });
    }

    const dadosEl = document.getElementById("historico-receitas-json");
    const modal = document.getElementById("modal-receita");
    const btnFechar = document.getElementById("btn-fechar-modal");

    if (!dadosEl || !modal) return;

    let listaReceitas = [];
    try {
        listaReceitas = JSON.parse(dadosEl.textContent || "[]");
    } catch {
        return;
    }

    const mapaReceitas = new Map(listaReceitas.map((r) => [String(r.id), r]));

    const tituloEl = document.getElementById("modal-receita-titulo");
    const dataEl = document.getElementById("modal-receita-data");
    const metaEl = document.getElementById("modal-receita-meta");
    const faltantesWrap = document.getElementById("modal-receita-faltantes-wrap");
    const faltantesEl = document.getElementById("modal-receita-faltantes");
    const ingredientesEl = document.getElementById("modal-receita-ingredientes");
    const passosEl = document.getElementById("modal-receita-passos");

    const fecharModal = () => {
        modal.classList.add("hidden");
        document.body.classList.remove("overflow-hidden");
    };

    const abrirModal = (receita) => {
        tituloEl.textContent = receita.titulo;
        dataEl.textContent = `Feita em ${receita.data_preparo}`;

        metaEl.replaceChildren();
        [receita.tempo_preparo, receita.porcoes, receita.dificuldade].forEach((valor) => {
            if (!valor) return;
            const span = document.createElement("span");
            span.className = "bg-pastel-inset border border-pastel-border text-pastel-muted px-3 py-1 rounded-lg";
            span.textContent = valor;
            metaEl.appendChild(span);
        });

        faltantesEl.replaceChildren();
        if (Array.isArray(receita.ingredientes_faltantes) && receita.ingredientes_faltantes.length > 0) {
            faltantesWrap.classList.remove("hidden");
            receita.ingredientes_faltantes.forEach((item) => {
                const badge = document.createElement("span");
                badge.className =
                    "px-2.5 py-1 rounded-lg bg-white border border-pastel-blushBorder text-pastel-redText text-xs font-bold";
                badge.textContent = item;
                faltantesEl.appendChild(badge);
            });
        } else {
            faltantesWrap.classList.add("hidden");
        }

        ingredientesEl.replaceChildren();
        (receita.ingredientes || []).forEach((ing) => {
            const li = document.createElement("li");
            const label = document.createElement("label");
            label.className =
                "flex items-start gap-3 min-h-[44px] p-2.5 rounded-xl bg-pastel-inset hover:bg-pastel-hover border border-pastel-border cursor-pointer select-none transition-colors";

            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.className =
                "mt-0.5 w-4 h-4 rounded border-pastel-borderStrong bg-white accent-[#C93B3B] shrink-0";

            const texto = document.createElement("span");
            texto.className = "text-pastel-ink";
            texto.textContent = ing;

            checkbox.addEventListener("change", () => {
                texto.classList.toggle("line-through", checkbox.checked);
                texto.classList.toggle("text-pastel-dim", checkbox.checked);
                texto.classList.toggle("text-pastel-ink", !checkbox.checked);
            });

            label.append(checkbox, texto);
            li.appendChild(label);
            ingredientesEl.appendChild(li);
        });

        passosEl.replaceChildren();
        (receita.modo_preparo || []).forEach((passo, idx) => {
            const li = document.createElement("li");
            li.className = "flex items-start gap-3";

            const numero = document.createElement("span");
            numero.className =
                "w-6 h-6 rounded-lg bg-pastel-blush border border-pastel-blushBorder text-pastel-redText font-bold text-xs flex items-center justify-center shrink-0 mt-0.5";
            numero.textContent = String(idx + 1);

            const texto = document.createElement("span");
            texto.className = "leading-relaxed text-pastel-ink";
            texto.textContent = passo;

            li.append(numero, texto);
            passosEl.appendChild(li);
        });

        modal.classList.remove("hidden");
        document.body.classList.add("overflow-hidden");
    };

    document.querySelectorAll("[data-abrir-receita]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const receita = mapaReceitas.get(btn.dataset.abrirReceita);
            if (receita) abrirModal(receita);
        });
    });

    btnFechar?.addEventListener("click", fecharModal);
    modal.addEventListener("click", (event) => {
        if (event.target === modal) fecharModal();
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !modal.classList.contains("hidden")) {
            fecharModal();
        }
    });
}

/* -------------------------------------------------------------------------- */
/* Contador regressivo de timeout (5 min por foto aleatória)                  */
/* -------------------------------------------------------------------------- */
function inicializarCountdownBloqueio() {
    const el = document.getElementById("countdown-bloqueio");
    const acaoLiberada = document.getElementById("acao-bloqueio-liberado");
    if (!el) return;

    let restantes = Number.parseInt(el.dataset.segundos || "0", 10);
    if (Number.isNaN(restantes) || restantes < 0) restantes = 0;

    const formatar = (seg) => {
        const m = String(Math.floor(seg / 60)).padStart(2, "0");
        const s = String(seg % 60).padStart(2, "0");
        return `${m}:${s}`;
    };

    el.textContent = formatar(restantes);
    if (restantes === 0) {
        acaoLiberada?.classList.remove("hidden");
        return;
    }

    const intervalo = window.setInterval(() => {
        restantes -= 1;
        if (restantes <= 0) {
            el.textContent = "00:00";
            window.clearInterval(intervalo);
            acaoLiberada?.classList.remove("hidden");
            return;
        }
        el.textContent = formatar(restantes);
    }, 1000);
}

/* -------------------------------------------------------------------------- */
/* Utilitário de Toast                                                        */
/* -------------------------------------------------------------------------- */
function mostrarToast(mensagem, tipo = "sucesso") {
    const container = document.getElementById("toast-container");
    if (!container) return;

    const cores =
        tipo === "erro"
            ? "bg-pastel-blush border-pastel-blushBorder text-pastel-redText"
            : "bg-pastel-sageBg border-pastel-sageBorder text-pastel-sageText";

    const toast = document.createElement("div");
    toast.className = `pointer-events-auto px-4 py-3 rounded-xl border shadow-lg text-xs sm:text-sm font-semibold flex items-center justify-between gap-3 animate-fade-in ${cores}`;

    const span = document.createElement("span");
    span.textContent = mensagem;

    const fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "min-w-[36px] min-h-[36px] px-2 rounded-lg bg-white/80 hover:bg-white border border-pastel-border text-pastel-ink text-xs font-bold transition-colors";
    fechar.textContent = "OK";
    fechar.addEventListener("click", () => toast.remove());

    toast.append(span, fechar);
    container.appendChild(toast);

    window.setTimeout(() => {
        toast.remove();
    }, 4500);
}
