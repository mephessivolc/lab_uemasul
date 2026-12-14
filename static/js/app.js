/*
 * Comportamentos da interface, sem JavaScript embutido no HTML (exigência da
 * Política de Segurança de Conteúdo). Os elementos indicam o que fazer por
 * atributos data-*:
 *   data-print            botão que abre a impressão da página
 *   data-confirm="texto"  formulário que pede confirmação antes de enviar
 *   data-autosubmit       campo que envia o formulário ao ser alterado
 *   data-fill-target="id" lista que copia a opção escolhida para outro campo
 *   data-allow-resubmit   formulário que pode ser enviado mais de uma vez
 * Formulários POST são enviados uma única vez (evita clique duplo).
 */
(function () {
  "use strict";

  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-print]")) {
      event.preventDefault();
      window.print();
    }
  });

  document.addEventListener("submit", function (event) {
    var form = event.target;
    var message = form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      event.preventDefault();
      return;
    }
    var isPost = (form.getAttribute("method") || "").toLowerCase() === "post";
    if (!isPost || form.hasAttribute("data-allow-resubmit")) {
      return;
    }
    if (form.dataset.submitted === "1") {
      event.preventDefault();
      return;
    }
    form.dataset.submitted = "1";
    // Desativa os botões depois que o navegador já montou os dados do envio.
    window.setTimeout(function () {
      form.querySelectorAll("button[type=submit], input[type=submit]").forEach(function (button) {
        button.disabled = true;
      });
    }, 0);
  });

  // Ao voltar para a página pelo histórico, libera os formulários de novo.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("form[data-submitted]").forEach(function (form) {
      delete form.dataset.submitted;
      form.querySelectorAll("button[type=submit], input[type=submit]").forEach(function (button) {
        button.disabled = false;
      });
    });
  });

  document.addEventListener("change", function (event) {
    var element = event.target;
    if (element.hasAttribute("data-autosubmit") && element.form) {
      element.form.submit();
      return;
    }
    var targetId = element.getAttribute("data-fill-target");
    if (targetId && element.value) {
      var field = document.getElementById(targetId);
      if (field) {
        field.value = element.value;
      }
    }
  });
})();
