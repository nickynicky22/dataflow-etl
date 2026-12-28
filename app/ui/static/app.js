/* DataFlow ETL — motion utile, sans dépendance.
   Chaque effet est progressif : sans JavaScript, la page reste complète. */
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  var mouvementReduit =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function formater(valeur, decimales) {
    try {
      return new Intl.NumberFormat("fr-FR", {
        minimumFractionDigits: decimales,
        maximumFractionDigits: decimales,
      }).format(valeur);
    } catch (erreur) {
      return valeur.toFixed(decimales);
    }
  }

  /* 1. Chiffres clés qui comptent à l'apparition */
  function animerCompteurs() {
    var compteurs = document.querySelectorAll("[data-compteur]");
    if (!compteurs.length) return;
    if (mouvementReduit) return;

    compteurs.forEach(function (element) {
      var cible = parseFloat(element.getAttribute("data-compteur"));
      if (isNaN(cible) || cible <= 0) return;
      var decimales = parseInt(element.getAttribute("data-decimales") || "0", 10);
      var suffixe = element.getAttribute("data-suffixe") || "";
      var duree = parseInt(element.getAttribute("data-duree") || "900", 10);
      var debut = null;

      function etape(instant) {
        if (debut === null) debut = instant;
        var avance = Math.min((instant - debut) / duree, 1);
        var adouci = 1 - Math.pow(1 - avance, 3);
        element.textContent = formater(cible * adouci, decimales) + suffixe;
        if (avance < 1) {
          window.requestAnimationFrame(etape);
        } else {
          element.textContent = formater(cible, decimales) + suffixe;
        }
      }

      element.textContent = formater(0, decimales) + suffixe;
      window.requestAnimationFrame(etape);
    });
  }

  /* 2. Barres de progression qui avancent vraiment */
  function animerJauges() {
    var jauges = document.querySelectorAll("[data-jauge]");
    if (!jauges.length) return;
    jauges.forEach(function (element) {
      var cible = parseFloat(element.getAttribute("data-jauge"));
      if (isNaN(cible)) return;
      cible = Math.max(0, Math.min(100, cible));
      if (mouvementReduit) {
        element.style.setProperty("--valeur", cible + "%");
        return;
      }
      element.style.setProperty("--valeur", "0%");
      window.requestAnimationFrame(function () {
        window.requestAnimationFrame(function () {
          element.style.setProperty("--valeur", cible + "%");
        });
      });
    });
  }

  /* 3. Révélation douce : graphique qui se dessine, sections qui montent */
  function revelerElements() {
    var elements = document.querySelectorAll("[data-reveal], .graphique-cadre");
    if (!elements.length) return;
    if (mouvementReduit || !("IntersectionObserver" in window)) {
      elements.forEach(function (element) {
        element.classList.add("est-visible");
      });
      return;
    }
    var observateur = new IntersectionObserver(
      function (entrees) {
        entrees.forEach(function (entree) {
          if (entree.isIntersecting) {
            entree.target.classList.add("est-visible");
            observateur.unobserve(entree.target);
          }
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.08 }
    );
    elements.forEach(function (element) {
      observateur.observe(element);
    });
  }

  /* 4. Onglets accessibles avec transition douce */
  function initialiserOnglets() {
    var groupes = document.querySelectorAll("[data-onglets]");
    groupes.forEach(function (groupe) {
      var onglets = Array.prototype.slice.call(groupe.querySelectorAll('[role="tab"]'));
      if (!onglets.length) return;

      function panneauDe(onglet) {
        return document.getElementById(onglet.getAttribute("aria-controls"));
      }

      function selectionner(onglet, donnerFocus) {
        onglets.forEach(function (autre) {
          var actif = autre === onglet;
          autre.setAttribute("aria-selected", actif ? "true" : "false");
          autre.setAttribute("tabindex", actif ? "0" : "-1");
          var panneau = panneauDe(autre);
          if (panneau) {
            panneau.hidden = !actif;
            if (actif) {
              panneau.classList.remove("panneau-onglet");
              void panneau.offsetWidth;
              panneau.classList.add("panneau-onglet");
            }
          }
        });
        if (donnerFocus) onglet.focus();
      }

      onglets.forEach(function (onglet, index) {
        onglet.addEventListener("click", function () {
          selectionner(onglet, false);
        });
        onglet.addEventListener("keydown", function (evenement) {
          var cible = null;
          if (evenement.key === "ArrowRight" || evenement.key === "ArrowDown") {
            cible = onglets[(index + 1) % onglets.length];
          } else if (evenement.key === "ArrowLeft" || evenement.key === "ArrowUp") {
            cible = onglets[(index - 1 + onglets.length) % onglets.length];
          } else if (evenement.key === "Home") {
            cible = onglets[0];
          } else if (evenement.key === "End") {
            cible = onglets[onglets.length - 1];
          }
          if (cible) {
            evenement.preventDefault();
            selectionner(cible, true);
          }
        });
      });

      var initial = onglets.find(function (onglet) {
        return onglet.getAttribute("aria-selected") === "true";
      });
      selectionner(initial || onglets[0], false);
    });
  }

  /* 5. Frise d'exécution avec scroll scrub */
  function initialiserFrise() {
    var frise = document.querySelector("[data-frise]");
    if (!frise) return;
    var etapes = Array.prototype.slice.call(frise.querySelectorAll(".frise__etape"));
    if (etapes.length < 2) return;
    var progression = frise.querySelector(".frise__progression");
    var sections = Array.prototype.slice.call(document.querySelectorAll("[data-section-etape]"));
    if (!sections.length) return;

    var dernierIndex = -1;
    var enAttente = false;

    function maj() {
      enAttente = false;
      var ancre = window.innerHeight * 0.38;
      var indexSection = 0;
      var fraction = 0;
      for (var i = 0; i < sections.length; i++) {
        var rect = sections[i].getBoundingClientRect();
        if (rect.top <= ancre) {
          indexSection = i;
          fraction = rect.height > 0 ? (ancre - rect.top) / rect.height : 1;
          fraction = Math.max(0, Math.min(1, fraction));
        }
      }

      // Position de chaque étape en nombre fractionnaire.
      var position = 0;
      var trouve = false;
      for (var j = 0; j < etapes.length; j++) {
        var cible = parseInt(etapes[j].getAttribute("data-section") || "0", 10);
        if (cible < indexSection) {
          position = j + 1;
        } else if (cible === indexSection) {
          var suivantes = 0;
          for (var k = j; k < etapes.length; k++) {
            if (parseInt(etapes[k].getAttribute("data-section") || "0", 10) === indexSection) {
              suivantes++;
            }
          }
          position = j + fraction * Math.max(suivantes, 1);
          trouve = true;
          break;
        }
      }
      if (!trouve && indexSection === 0) position = fraction;
      position = Math.max(0, Math.min(etapes.length - 1 + 1, position));

      var actif = Math.min(Math.floor(position), etapes.length - 1);
      var pourcentage = Math.min(100, (position / (etapes.length - 1)) * 100);

      if (progression) progression.style.setProperty("--progression", pourcentage + "%");
      if (actif !== dernierIndex) {
        dernierIndex = actif;
        etapes.forEach(function (etape, idx) {
          etape.classList.toggle("est-faite", idx < actif);
          etape.classList.toggle("est-active", idx === actif);
          if (idx === actif) {
            etape.setAttribute("aria-current", "step");
          } else {
            etape.removeAttribute("aria-current");
          }
        });
      }
    }

    function surDefilement() {
      if (enAttente) return;
      enAttente = true;
      window.requestAnimationFrame(maj);
    }

    window.addEventListener("scroll", surDefilement, { passive: true });
    window.addEventListener("resize", surDefilement);
    maj();
  }

  function demarrer() {
    initialiserOnglets();
    animerCompteurs();
    animerJauges();
    revelerElements();
    initialiserFrise();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", demarrer);
  } else {
    demarrer();
  }
})();
