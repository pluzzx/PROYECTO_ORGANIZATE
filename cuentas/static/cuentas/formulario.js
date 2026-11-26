document.querySelectorAll("[data-ver]").forEach(function (boton) {
  boton.addEventListener("click", function () {
    var campo = document.getElementById(boton.dataset.ver);
    var mostrar = campo.type === "password";
    campo.type = mostrar ? "text" : "password";
    boton.textContent = mostrar ? "Ocultar" : "Mostrar";
  });
});
 