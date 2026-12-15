/* ===========================================================================
   RADAR DE VAGAS - comportamento do painel
   ---------------------------------------------------------------------------
   Embutido no HTML gerado por radar/report.py. Sem dependencias.

   Premissa de robustez: o conteudo e os graficos sao gerados no servidor
   (Python) e ja vem prontos no HTML. Este arquivo so acrescenta interacao.
   Com o JavaScript desligado o relatorio continua legivel: as abas viram
   secoes empilhadas (ver o <noscript> no final do documento).
   =========================================================================== */

(function () {
  "use strict";

  var raiz = document.documentElement;
  var semMovimento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function todos(sel, ctx) {
    return Array.prototype.slice.call((ctx || document).querySelectorAll(sel));
  }

  /* ------------------------------------------------------------------ tema */

  function iniciarTema() {
    var guardado = null;
    try { guardado = localStorage.getItem("radar-tema"); } catch (e) { /* modo privado */ }
    if (guardado === "claro" || guardado === "escuro") {
      raiz.setAttribute("data-tema", guardado);
    }
    var botao = document.getElementById("alternar-tema");
    if (!botao) return;

    function rotular() {
      var escuroAgora = raiz.getAttribute("data-tema") === "escuro" ||
        (!raiz.hasAttribute("data-tema") &&
          window.matchMedia("(prefers-color-scheme: dark)").matches);
      botao.setAttribute("aria-label", escuroAgora ? "Mudar para o tema claro"
                                                   : "Mudar para o tema escuro");
      botao.setAttribute("title", botao.getAttribute("aria-label"));
    }
    rotular();

    botao.addEventListener("click", function () {
      var escuroAgora = raiz.getAttribute("data-tema") === "escuro" ||
        (!raiz.hasAttribute("data-tema") &&
          window.matchMedia("(prefers-color-scheme: dark)").matches);
      var novo = escuroAgora ? "claro" : "escuro";
      raiz.setAttribute("data-tema", novo);
      try { localStorage.setItem("radar-tema", novo); } catch (e) { /* ignora */ }
      rotular();
    });
  }

  /* ------------------------------------------------------------------ abas */

  function iniciarAbas() {
    var abas = todos(".aba");
    var paineis = todos(".painel");
    if (!abas.length) return;

    function mostrar(id, mexerFoco) {
      abas.forEach(function (a) {
        var ativa = a.getAttribute("data-painel") === id;
        a.setAttribute("aria-selected", ativa ? "true" : "false");
        a.setAttribute("tabindex", ativa ? "0" : "-1");
      });
      paineis.forEach(function (p) { p.hidden = p.id !== id; });
      if (mexerFoco) {
        var atual = abas.filter(function (a) { return a.getAttribute("data-painel") === id; })[0];
        if (atual) atual.focus();
      }
      if (history.replaceState) history.replaceState(null, "", "#" + id);
      // Reinicia a animacao de entrada do painel que acabou de aparecer.
      var alvo = document.getElementById(id);
      if (alvo && !semMovimento) {
        todos(":scope > *", alvo).forEach(function (filho) {
          filho.style.animation = "none";
          void filho.offsetWidth;
          filho.style.animation = "";
        });
      }
    }

    abas.forEach(function (aba, i) {
      aba.addEventListener("click", function () {
        mostrar(aba.getAttribute("data-painel"), false);
      });
      aba.addEventListener("keydown", function (ev) {
        var passo = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
        if (passo) {
          ev.preventDefault();
          var alvo = abas[(i + passo + abas.length) % abas.length];
          mostrar(alvo.getAttribute("data-painel"), true);
        } else if (ev.key === "Home") {
          ev.preventDefault(); mostrar(abas[0].getAttribute("data-painel"), true);
        } else if (ev.key === "End") {
          ev.preventDefault();
          mostrar(abas[abas.length - 1].getAttribute("data-painel"), true);
        }
      });
    });

    /* A URL manda; sem ancora vale a aba padrao que o HTML indica
       (data-aba-padrao, escrito pelo report.py a partir de ABA_INICIAL), e so
       em ultimo caso o primeiro painel do documento. Assim o endereco sem
       ancora ja abre na tela de trabalho, e nao no resumo. */
    var inicial = (location.hash || "").replace("#", "");
    var lista = todos(".abas")[0];
    var padrao = (lista && lista.getAttribute("data-aba-padrao")) || "";
    var vale = function (id) {
      return id && paineis.some(function (p) { return p.id === id; });
    };
    mostrar(vale(inicial) ? inicial : (vale(padrao) ? padrao : paineis[0].id),
            false);
  }

  /* --------------------------------------------------------------- filtros */

  /* Cada dimensao tem o seu jeito de comparar: regiao e igualdade, nota e
     "pelo menos", situacao tem um grupo ("pendentes" = sem pacote + com
     pacote, ou seja, o que ainda nao foi tratado). O valor "todas" sempre
     passa, em qualquer dimensao. */
  var TESTES = {
    regiao: function (el, v) { return el.dataset.regiao === v; },
    /* Cidade e independente da regiao: uma vaga de Betim esta na regiao
       "local" E na cidade "betim", e os dois filtros podem valer juntos. */
    cidade: function (el, v) { return el.dataset.cidade === v; },
    modalidade: function (el, v) { return el.dataset.modalidade === v; },
    categoria: function (el, v) { return el.dataset.categoria === v; },
    nota: function (el, v) {
      return parseInt(el.dataset.nota, 10) >= parseInt(v, 10);
    },
    novas: function (el) { return el.dataset.nova === "1"; },
    /* "informado" = a vaga diz algo sobre dinheiro, mesmo em formato que o
       leitor nao conseguiu virar numero. Os cortes comparam o piso anual, que
       o relatorio ja calculou em data-salario (0 = nao interpretado). */
    salario: function (el, v) {
      if (v === "informado") return el.dataset.temSalario === "1";
      return parseInt(el.dataset.salario || "0", 10) >= parseInt(v, 10);
    },
    situacao: function (el, v) {
      var s = el.dataset.situacao;
      if (v === "pendentes") return s === "nova" || s === "pacote_gerado";
      return s === v;
    }
  };

  function estadoLimpo() {
    return {
      regiao: "todas", cidade: "todas", categoria: "todas", modalidade: "todas",
      situacao: "todas", nota: "todas", novas: "todas", salario: "todas",
      texto: ""
    };
  }

  function iniciarFiltros() {
    var zona = document.getElementById("filtros");
    if (!zona) return;

    var cartoes = todos(".vaga[data-busca]");
    var campo = document.getElementById("busca");
    var contador = document.getElementById("resultado-contagem");
    var limpar = document.getElementById("limpar-filtros");
    var estado = estadoLimpo();

    function filtrando() {
      for (var k in estado) {
        if (k === "texto" ? estado.texto : estado[k] !== "todas") return true;
      }
      return false;
    }

    function passaTexto(el) {
      return !estado.texto || (el.dataset.busca || "").indexOf(estado.texto) >= 0;
    }

    /* Passa por todos os filtros, menos por UMA dimensao. E assim que se
       conta quanto cada opcao traria se fosse escolhida agora: a dimensao do
       proprio chip sai da conta, senao toda opcao nao escolhida daria zero.
       Com fora = null, e o teste normal: passa por tudo. */
    function passaExceto(el, fora) {
      for (var dim in TESTES) {
        var valor = estado[dim];
        if (dim !== fora && valor && valor !== "todas" && !TESTES[dim](el, valor)) {
          return false;
        }
      }
      return passaTexto(el);
    }

    /* Os numeros dos chips acompanham a selecao: cada um diz quantas vagas
       restariam se voce clicasse NELE agora, ja com os outros filtros
       valendo. Opcao que daria zero fica desabilitada - menos a que estiver
       escolhida, senao nao daria para voltar atras. */
    function recontarChips() {
      todos(".chip-f", zona).forEach(function (botao) {
        var marcador = botao.querySelector(".qt");
        if (!marcador) return;            /* o chip "Todas" nao tem numero */
        var dim = botao.dataset.dim;
        var valor = botao.dataset.valor;
        var n = 0;
        cartoes.forEach(function (el) {
          if (passaExceto(el, dim) && TESTES[dim](el, valor)) n++;
        });
        marcador.textContent = n;
        var escolhido = botao.getAttribute("aria-pressed") === "true";
        botao.disabled = n === 0 && !escolhido;
        /* O titulo comeca pelo rotulo do proprio chip: em alguns leitores o
           title vira o nome do botao, e "nenhuma vaga..." sozinho esconderia
           de qual opcao se trata. */
        botao.title = n === 0
          ? botao.textContent.trim().replace(/\s+/g, " ")
            + ": nenhuma vaga passa por aqui com os filtros de agora"
          : "";
      });
    }

    function aplicar() {
      var visiveis = 0;
      cartoes.forEach(function (el) {
        var ok = passaExceto(el, null);
        el.hidden = !ok;
        if (ok) visiveis++;
      });

      todos("section[data-grupo]").forEach(function (sec) {
        var n = todos(".vaga:not([hidden])", sec).length;
        var selo = sec.querySelector(".contador");
        if (selo) selo.textContent = n + (n === 1 ? " vaga" : " vagas");
        var vazio = sec.querySelector(".sem-resultado");
        if (vazio) vazio.hidden = n > 0 || !sec.querySelector(".vaga");
        var lista = sec.querySelector(".lista-vagas");
        if (lista) lista.hidden = n === 0;
      });

      if (contador) {
        contador.textContent = filtrando()
          ? visiveis + " de " + cartoes.length + " vagas"
          : cartoes.length + (cartoes.length === 1 ? " vaga" : " vagas");
      }
      if (limpar) limpar.hidden = !filtrando();
      recontarChips();
      atualizarResumo();
    }

    /* ----------------------------------------------- salario digitado */

    var campoSal = document.getElementById("salario-min");
    var lidoSal = document.getElementById("salario-lido");

    /* "80k", "80 mil", "80.000" e "80000" dao no mesmo. Sem sufixo, o numero
       vale como foi escrito: nao adivinhamos milhar. Para nao restar duvida,
       o que foi lido aparece ao lado do campo. */
    function lerMinimo(texto) {
      var t = String(texto).toLowerCase().trim();
      if (!t) return 0;
      var milhar = /\d\s*(k|mil)\b/.test(t);
      var limpo = t.replace(/[^\d.,]/g, "")
                   .replace(/\.(?=\d{3}(\D|$))/g, "")
                   .replace(",", ".");
      var n = parseFloat(limpo);
      if (!isFinite(n) || n <= 0) return 0;
      return Math.round(milhar ? n * 1000 : n);
    }

    function comPonto(n) {
      return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    }

    function mostrarLido(n) {
      if (lidoSal) lidoSal.textContent = n ? "≥ " + comPonto(n) + "/ano" : "";
    }

    /* Chip e campo sao a MESMA escolha. Clicar num corte escreve o numero no
       campo; digitar solta os chips (ou acende o corte igual ao valor). */
    function escolherSalario(valor, doCampo) {
      estado.salario = valor;
      todos('.chip-f[data-dim="salario"]', zona).forEach(function (o) {
        o.setAttribute("aria-pressed", o.dataset.valor === valor ? "true" : "false");
      });
      if (campoSal && !doCampo) {
        var numero = /^\d+$/.test(valor) ? parseInt(valor, 10) : 0;
        campoSal.value = numero ? comPonto(numero) : "";
        mostrarLido(numero);
      }
      aplicar();
    }

    if (campoSal) {
      var atrasoSal;
      campoSal.addEventListener("input", function () {
        clearTimeout(atrasoSal);
        atrasoSal = setTimeout(function () {
          var n = lerMinimo(campoSal.value);
          mostrarLido(n);
          escolherSalario(n ? String(n) : "todas", true);
        }, 140);
      });
      /* Enter nao envia nada: o filtro ja e ao vivo. */
      campoSal.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") ev.preventDefault();
      });
      /* O navegador devolve o que estava digitado quando a pagina recarrega.
         Sem isto, o campo mostraria um valor que nao esta valendo. */
      if (campoSal.value.trim()) {
        var inicial = lerMinimo(campoSal.value);
        mostrarLido(inicial);
        escolherSalario(inicial ? String(inicial) : "todas", true);
      }
    }

    todos(".chip-f", zona).forEach(function (botao) {
      botao.addEventListener("click", function () {
        var dim = botao.dataset.dim;
        if (dim === "salario") { escolherSalario(botao.dataset.valor, false); return; }
        if (botao.dataset.alterna) {
          // Chip que liga e desliga sozinho ("Só as novas").
          var ligado = botao.getAttribute("aria-pressed") !== "true";
          botao.setAttribute("aria-pressed", ligado ? "true" : "false");
          estado[dim] = ligado ? botao.dataset.valor : "todas";
        } else {
          todos('.chip-f[data-dim="' + dim + '"]', zona).forEach(function (o) {
            o.setAttribute("aria-pressed", o === botao ? "true" : "false");
          });
          estado[dim] = botao.dataset.valor;
        }
        aplicar();
      });
    });

    if (campo) {
      var atraso;
      campo.addEventListener("input", function () {
        clearTimeout(atraso);
        atraso = setTimeout(function () {
          estado.texto = campo.value.trim().toLowerCase();
          aplicar();
        }, 110);
      });
    }

    if (limpar) {
      limpar.addEventListener("click", function () {
        estado = estadoLimpo();
        if (campo) campo.value = "";
        if (campoSal) { campoSal.value = ""; mostrarLido(0); }
        todos(".chip-f", zona).forEach(function (o) {
          o.setAttribute("aria-pressed", o.dataset.valor === "todas" ? "true" : "false");
        });
        aplicar();
        zona.scrollIntoView({ block: "nearest" });
      });
    }

    /* ------------------------------------- menus e resumo dos filtros */

    var ativos = document.getElementById("filtros-ativos");
    var listaAtivos = document.getElementById("ativos-lista");
    var ORDEM_ATIVOS = ["regiao", "cidade", "situacao", "nota", "salario",
                        "modalidade", "novas", "texto"];

    /* O rotulo do chip sem o numero: o numero muda a cada clique e nao faz
       sentido dentro de "Filtrando por". */
    function semContagem(chip) {
      var copia = chip.cloneNode(true);
      var qt = copia.querySelector(".qt");
      if (qt) qt.parentNode.removeChild(qt);
      return copia.textContent.replace(/\s+/g, " ").trim();
    }

    function nomeDaDim(dim) {
      var menu = zona.querySelector('.filtro-menu[data-menu="' + dim + '"]');
      var nome = menu && menu.querySelector(".filtro-nome");
      return nome ? nome.textContent.trim() : dim;
    }

    /* O que esta valendo nesta dimensao, em palavras. "" quer dizer sem
       filtro. O texto sai do proprio chip escolhido, para rotulo e resumo
       nunca divergirem do que esta na tela. */
    function valorDaDim(dim) {
      if (dim === "texto") {
        return estado.texto ? '"' + (campo ? campo.value.trim() : estado.texto) + '"' : "";
      }
      if (estado[dim] === "todas" || !estado[dim]) return "";
      var chip = zona.querySelector(
        '.chip-f[data-dim="' + dim + '"][aria-pressed="true"]');
      if (chip) return semContagem(chip);
      /* Minimo digitado no campo nao acende chip nenhum. */
      if (dim === "salario" && lidoSal && lidoSal.textContent) {
        return lidoSal.textContent;
      }
      return String(estado[dim]);
    }

    /* Tira UM filtro, sem mexer nos outros. */
    function limparDim(dim) {
      if (dim === "texto") {
        if (campo) campo.value = "";
        estado.texto = "";
      } else if (dim === "salario") {
        escolherSalario("todas", false);
        return;
      } else {
        todos('.chip-f[data-dim="' + dim + '"]', zona).forEach(function (o) {
          o.setAttribute("aria-pressed",
                         o.dataset.valor === "todas" ? "true" : "false");
        });
        estado[dim] = "todas";
      }
      aplicar();
    }

    /* "Região: Região de BH" diz duas vezes a mesma palavra. Quando a
       resposta ja comeca pelo nome da pergunta, o nome sai. */
    function repete(nome, valor) {
      return valor.toLowerCase().indexOf(nome.toLowerCase()) === 0;
    }

    function atualizarResumo() {
      todos(".filtro-menu", zona).forEach(function (menu) {
        var texto = valorDaDim(menu.dataset.menu);
        var alvo = menu.querySelector(".filtro-valor");
        var nome = menu.querySelector(".filtro-nome");
        if (alvo) alvo.textContent = texto || "Todas";
        if (nome) nome.hidden = !!texto && repete(nome.textContent.trim(), texto);
        menu.classList.toggle("ativo", !!texto);
      });

      if (!listaAtivos || !ativos) return;
      listaAtivos.textContent = "";
      ORDEM_ATIVOS.forEach(function (dim) {
        var texto = valorDaDim(dim);
        if (!texto) return;
        var nome = nomeDaDim(dim);
        var etiqueta = dim === "texto" ? "Busca: " + texto
                     : dim === "novas" ? texto
                     : repete(nome, texto) ? texto
                     : nome + ": " + texto;
        var botao = document.createElement("button");
        botao.type = "button";
        botao.className = "pill-ativo";
        botao.title = "Tirar este filtro";
        botao.appendChild(document.createTextNode(etiqueta));
        var x = document.createElement("span");
        x.className = "x";
        x.textContent = "×";
        x.setAttribute("aria-hidden", "true");
        botao.appendChild(x);
        botao.addEventListener("click", function () { limparDim(dim); });
        listaAtivos.appendChild(botao);
      });
      ativos.hidden = !filtrando();
    }

    function fecharMenus(exceto) {
      todos(".filtro-menu", zona).forEach(function (menu) {
        if (menu === exceto) return;
        var painel = menu.querySelector(".filtro-opcoes");
        var botao = menu.querySelector(".filtro-botao");
        menu.classList.remove("aberto");
        if (painel) painel.hidden = true;
        if (botao) botao.setAttribute("aria-expanded", "false");
      });
    }

    todos(".filtro-menu", zona).forEach(function (menu) {
      var botao = menu.querySelector(".filtro-botao");
      var painel = menu.querySelector(".filtro-opcoes");
      if (!botao || !painel) return;
      botao.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var abrir = painel.hidden;
        fecharMenus(menu);
        painel.hidden = !abrir;
        menu.classList.toggle("aberto", abrir);
        botao.setAttribute("aria-expanded", abrir ? "true" : "false");
      });
      /* Escolher fecha o menu e mostra o resultado. No de salario nao: ali
         ainda se pode digitar um minimo depois de clicar num corte. */
      if (menu.dataset.menu !== "salario") {
        painel.addEventListener("click", function (ev) {
          if (ev.target.closest && ev.target.closest(".chip-f")) fecharMenus(null);
        });
      }
    });

    document.addEventListener("click", function (ev) {
      if (!(ev.target.closest && ev.target.closest(".filtro-menu"))) fecharMenus(null);
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") fecharMenus(null);
    });

    aplicar();
  }

  /* ------------------------------------------------- dicas dos graficos */

  /* Todo alvo de dica carrega data-rot (rotulo) e, opcionalmente,
     data-linhas com um JSON [{n: nome, v: valor, c: cor}]. Foco pelo teclado
     mostra o mesmo que o mouse, e o valor tambem esta na tabela equivalente:
     a dica nunca e o unico caminho para o numero. */
  function iniciarDicas() {
    todos(".grafico-corpo, .composicao").forEach(function (corpo) {
      var alvos = todos("[data-rot]", corpo);
      if (!alvos.length) return;

      var dica = document.createElement("div");
      dica.className = "dica";
      dica.setAttribute("role", "status");
      corpo.appendChild(dica);

      function montar(el) {
        var linhas = [];
        try { linhas = JSON.parse(el.getAttribute("data-linhas") || "[]"); }
        catch (e) { linhas = []; }
        var html = '<b style="font-weight:650">' + el.getAttribute("data-rot") + "</b>";
        linhas.forEach(function (l) {
          html += '<div><span class="dica-chave" style="background:' +
            (l.c || "var(--tinta-3)") + '"></span>' +
            (l.n ? l.n + ": " : "") + "<b>" + l.v + "</b></div>";
        });
        dica.innerHTML = html;
      }

      function posicionar(el, ev) {
        var cx = corpo.getBoundingClientRect();
        var alvo = el.getBoundingClientRect();
        var x = (ev && ev.clientX ? ev.clientX : alvo.left + alvo.width / 2) - cx.left;
        var y = alvo.top - cx.top;
        dica.style.left = "0px";
        dica.style.top = "0px";
        var larg = dica.offsetWidth;
        var alt = dica.offsetHeight;
        var xf = Math.max(2, Math.min(cx.width - larg - 2, x - larg / 2));
        var yf = y - alt - 10;
        if (yf < 0) yf = y + alvo.height + 10;
        dica.style.left = xf + "px";
        dica.style.top = yf + "px";
      }

      function abrir(el, ev) {
        montar(el);
        dica.classList.add("on");
        posicionar(el, ev);
        if (el.classList) el.classList.add("ativa");
      }
      function fechar(el) {
        dica.classList.remove("on");
        if (el && el.classList) el.classList.remove("ativa");
      }

      alvos.forEach(function (el) {
        el.addEventListener("mouseenter", function (ev) { abrir(el, ev); });
        el.addEventListener("mousemove", function (ev) { posicionar(el, ev); });
        el.addEventListener("mouseleave", function () { fechar(el); });
        el.addEventListener("focus", function () { abrir(el, null); });
        el.addEventListener("blur", function () { fechar(el); });
      });
      corpo.addEventListener("mouseleave", function () { fechar(null); });
    });
  }

  /* ------------------------------------------------- figura do hero (contagem) */

  function iniciarContagem() {
    var el = document.querySelector("[data-contar]");
    if (!el) return;
    var alvo = parseInt(el.getAttribute("data-contar"), 10);
    if (isNaN(alvo) || semMovimento || alvo === 0) { el.textContent = String(alvo || 0); return; }
    var inicio = null;
    var dur = Math.min(900, 260 + alvo * 9);
    function passo(t) {
      if (inicio === null) inicio = t;
      var p = Math.min(1, (t - inicio) / dur);
      var suave = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(alvo * suave));
      if (p < 1) requestAnimationFrame(passo);
    }
    requestAnimationFrame(passo);
    /* Rede de seguranca: ha ambientes em que requestAnimationFrame nunca
       entrega um quadro (aba em segundo plano, visualizador embutido, a
       janela de impressao). O numero principal do painel nao pode ficar
       parado no meio do caminho por causa de um enfeite. */
    setTimeout(function () {
      if (el.textContent.trim() !== String(alvo)) el.textContent = String(alvo);
    }, dur + 400);
  }

  /* ------------------------------------------------ copiar comando / torrada */

  function torrada(texto, erro) {
    var t = document.createElement("div");
    t.className = "torrada" + (erro ? " erro" : "");
    t.setAttribute("role", "status");
    t.textContent = texto;
    document.body.appendChild(t);
    requestAnimationFrame(function () { t.classList.add("on"); });
    setTimeout(function () {
      t.classList.remove("on");
      setTimeout(function () { t.remove(); }, 300);
    }, 2600);
  }

  function copiarTexto(texto, aviso) {
    function manual() {
      var area = document.createElement("textarea");
      area.value = texto;
      area.setAttribute("readonly", "");
      area.style.cssText = "position:fixed;top:-1000px;opacity:0";
      document.body.appendChild(area);
      area.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      area.remove();
      torrada(ok ? aviso : "Não foi possível copiar. O comando é: " + texto, !ok);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(texto)
        .then(function () { torrada(aviso); })
        .catch(manual);
    } else {
      manual();
    }
  }

  function iniciarCopia() {
    todos("[data-copiar]").forEach(function (botao) {
      botao.addEventListener("click", function () {
        copiarTexto(botao.getAttribute("data-copiar"),
          botao.getAttribute("data-aviso") || "Comando copiado");
      });
    });
  }

  /* ------------------------------------------------- botao "Rodar a busca" */

  /* Dois comportamentos, cada um honesto sobre o que pode fazer:

     servido por 'python radar.py servir'  -> dispara a busca de verdade e
       acompanha o progresso ate o fim, recarregando o painel no final;
     aberto como arquivo (file://)         -> copia o comando. Uma pagina
       aberta como arquivo nao pode iniciar um programa, e isso e o navegador
       protegendo o usuario: fingir que roda seria mentira na interface. */
  function iniciarRodar() {
    var botao = document.getElementById("rodar-busca");
    if (!botao) return;
    var rotulo = botao.querySelector(".rotulo");
    var comando = "python radar.py";
    var servido = window.RADAR_SERVIDO === true &&
      typeof window.RADAR_TOKEN === "string";

    if (!servido) {
      rotulo.textContent = "Copiar comando de busca";
      botao.classList.remove("primario");
      botao.title = "Esta página foi aberta como arquivo, e uma página assim " +
        "não pode iniciar um programa. Clique para copiar o comando — ou rode " +
        "'python radar.py servir' para ter o botão funcionando aqui.";
      botao.addEventListener("click", function () {
        copiarTexto(comando,
          "Comando copiado. Cole no PowerShell, dentro de C:\\radar-vagas.");
      });
      return;
    }

    botao.title = "Executa a busca agora, nesta máquina";

    var caixa, log, pe, timer;

    function abrirCaixa() {
      if (caixa) { caixa.hidden = false; return; }
      caixa = document.createElement("section");
      caixa.className = "exec";
      caixa.setAttribute("role", "log");
      caixa.setAttribute("aria-live", "polite");
      caixa.innerHTML =
        '<div class="exec-topo"><span class="giro" aria-hidden="true"></span>' +
        '<b class="exec-titulo">Rodando a busca</b>' +
        '<button type="button" class="exec-fechar" aria-label="Fechar o acompanhamento">' +
        "&times;</button></div><pre class=\"exec-log\"></pre>" +
        '<div class="exec-pe">Pode levar um ou dois minutos. Dá para fechar ' +
        "esta caixa: a busca continua.</div>";
      document.body.appendChild(caixa);
      log = caixa.querySelector(".exec-log");
      pe = caixa.querySelector(".exec-pe");
      caixa.querySelector(".exec-fechar").addEventListener("click", function () {
        caixa.hidden = true;
      });
    }

    function terminar(texto, erro) {
      clearInterval(timer);
      botao.disabled = false;
      botao.classList.remove("rodando");
      rotulo.textContent = "Rodar a busca";
      if (caixa) {
        caixa.classList.toggle("erro", !!erro);
        caixa.querySelector(".giro").style.display = "none";
        caixa.querySelector(".exec-titulo").textContent = erro
          ? "A busca falhou" : "Busca concluída";
        pe.textContent = texto;
      }
      torrada(texto, erro);
    }

    function acompanhar() {
      timer = setInterval(function () {
        fetch("/api/estado", { headers: { "X-Radar-Token": window.RADAR_TOKEN } })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (log && d.linhas) {
              log.textContent = d.linhas.join("\n");
              log.scrollTop = log.scrollHeight;
            }
            if (!d.rodando) {
              if (d.codigo === 0) {
                terminar("Pronto. Recarregando o painel com o resultado…", false);
                setTimeout(function () { location.reload(); }, 1600);
              } else {
                terminar("Terminou com código " + d.codigo +
                  ". O motivo está no log, em logs\\.", true);
              }
            }
          })
          .catch(function () {
            terminar("Perdi contato com o servidor local. Ele ainda está rodando?", true);
          });
      }, 1200);
    }

    botao.addEventListener("click", function () {
      if (botao.disabled) return;
      botao.disabled = true;
      botao.classList.add("rodando");
      rotulo.textContent = "Rodando…";
      abrirCaixa();
      log.textContent = "iniciando…";
      fetch("/api/rodar", {
        method: "POST",
        headers: { "X-Radar-Token": window.RADAR_TOKEN }
      })
        .then(function (r) { return r.json().then(function (d) { d._http = r.status; return d; }); })
        .then(function (d) {
          if (d.ok || d._http === 409) { acompanhar(); return; }
          terminar(d.erro || d.mensagem || "O servidor recusou o pedido.", true);
        })
        .catch(function (e) {
          terminar("Não consegui falar com o servidor local: " + e, true);
        });
    });
  }

  /* ------------------------------------------------------------- impressao */

  function iniciarImpressao() {
    var botao = document.getElementById("imprimir");
    if (botao) botao.addEventListener("click", function () { window.print(); });
  }

  /* --------------------------------------------------------------- atalhos */

  function iniciarAtalhos() {
    document.addEventListener("keydown", function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
      var alvo = ev.target;
      var digitando = alvo && (alvo.tagName === "INPUT" || alvo.tagName === "TEXTAREA" ||
        alvo.isContentEditable);
      if (ev.key === "/" && !digitando) {
        var campo = document.getElementById("busca");
        if (campo) {
          ev.preventDefault();
          var abaVagas = document.querySelector('.aba[data-painel="vagas"]');
          if (abaVagas) abaVagas.click();
          campo.focus();
          campo.select();
        }
      } else if (ev.key === "Escape" && digitando && alvo.id === "busca") {
        alvo.value = "";
        alvo.dispatchEvent(new Event("input"));
        alvo.blur();
      }
    });
  }

  /* ------------------------------------------------------------------ boot */

  function iniciar() {
    iniciarTema();
    iniciarAbas();
    iniciarFiltros();
    iniciarDicas();
    iniciarContagem();
    iniciarCopia();
    iniciarRodar();
    iniciarImpressao();
    iniciarAtalhos();
    // So agora: se qualquer coisa acima quebrar, a pagina continua no modo
    // sem-js, com todas as secoes empilhadas e legiveis, em vez de em branco.
    raiz.classList.remove("sem-js");
    raiz.classList.add("js-pronto");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
