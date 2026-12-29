/* middagskos: scenen, de tre valgene og provenansen.
   Alt innhold kommer fra API-et, og hvert alternativ bærer årsakene sine.
   Provenansen åpnes på hover på peker-enheter og på trykk ellers. */
(function () {
  "use strict";

  var API = (window.SPILL_API || "").replace(/\/$/, "");
  var TIDSGRENSE_MS = 12000;
  var TELLING_SPORRING_MS = 60000;
  var TELLING_MAKS = 15;
  var KLIENT_NOKKEL = "middagskos.klient";
  var STEMME_NOKKEL = "middagskos.stemmer";
  var VRI_SPORRING_MS = 60000;
  var VRI_MAKS = 20;
  // ?dato=2027-03-22 gjør det mulig å gå til en annen kveld, og å komme tilbake til den senere.
  var DATO = (function () {
    try { return new URLSearchParams(window.location.search).get("dato") || ""; } catch (e) { return ""; }
  })();
  var dag = null;

  function tekst(el, verdi) { el.textContent = verdi == null ? "" : String(verdi); }

  function dagSporring() { return DATO ? "?dato=" + encodeURIComponent(DATO) : ""; }

  function marsdag(iso) {
    var d = new Date(iso + "T12:00:00");
    return isNaN(d.getTime()) ? "" : d.getDate() + ". mars";
  }

  // Uten en tidsgrense blir «Dekker bordet …» stående for alltid når API-et henger, og en stemmeknapp
  // blir disabled for alltid når kallet henger. Alt går gjennom denne.
  function hent(url, valg) {
    valg = valg || {};
    var kontroll = typeof AbortController === "function" ? new AbortController() : null;
    if (kontroll) valg.signal = kontroll.signal;
    var stopp = kontroll ? setTimeout(function () { kontroll.abort(); }, valg.tidsgrense || TIDSGRENSE_MS) : null;
    function rydd() { if (stopp) clearTimeout(stopp); }
    return fetch(url, valg).then(function (svar) { rydd(); return svar; },
      function (feil) { rydd(); throw feil; });
  }

  // Nettleseren sier «Failed to fetch» på nettfeil og på CORS-avvisning. Ingen leser engelsk her.
  function forklar(feil) {
    if (!feil) return "Noe gikk galt.";
    if (feil.name === "AbortError") return "Kjøkkenet brukte for lang tid på å svare.";
    if (feil.name === "TypeError") return "Fikk ikke kontakt med kjøkkenet. Sjekk nettet og prøv igjen.";
    return feil.message || "Noe gikk galt.";
  }

  // Skjermleser skal få høre at stemmen er registrert, ikke bare se fargen skifte.
  function meld(nyTekst) {
    var status = document.getElementById("status");
    if (status) status.textContent = nyTekst || "";
  }

  function tall(x) { return String(x).replace(".", ","); }

  function klientId() {
    var id = localStorage.getItem(KLIENT_NOKKEL);
    if (!id) {
      var bytes = new Uint8Array(16);
      crypto.getRandomValues(bytes);
      id = Array.prototype.map.call(bytes, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
      localStorage.setItem(KLIENT_NOKKEL, id);
    }
    return id;
  }

  function nonce() {
    var bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    return Array.prototype.map.call(bytes, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
  }

  function mineStemmer(dato) {
    try { return JSON.parse(localStorage.getItem(STEMME_NOKKEL) || "{}")[dato] || {}; }
    catch (e) { return {}; }
  }

  function lagreStemme(dato, beslutning, alternativ) {
    var alle;
    try { alle = JSON.parse(localStorage.getItem(STEMME_NOKKEL) || "{}"); } catch (e) { alle = {}; }
    alle[dato] = alle[dato] || {};
    alle[dato][beslutning] = alternativ;
    localStorage.setItem(STEMME_NOKKEL, JSON.stringify(alle));
  }

  function klokke(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    var dag_ = ("0" + d.getDate()).slice(-2) + "." + ("0" + (d.getMonth() + 1)).slice(-2);
    var tid = ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
    return dag_ + " kl. " + tid;
  }

  function linje(merke, klasse, hoved, under) {
    var li = document.createElement("li");
    var m = document.createElement("span");
    m.className = "merke " + klasse;
    m.textContent = merke;
    var innhold = document.createElement("span");
    var h = document.createElement("span");
    h.textContent = hoved;
    innhold.appendChild(h);
    if (under) {
      var u = document.createElement("span");
      u.className = "kreditering";
      u.textContent = " " + under;
      innhold.appendChild(u);
    }
    li.appendChild(m);
    li.appendChild(innhold);
    return li;
  }

  function provenansInnhold(record, medKreditering) {
    var boks = document.createElement("div");
    boks.className = "provenans";
    var liste = document.createElement("ol");
    record.causes.forEach(function (aarsak) {
      if (aarsak.kind === "data") {
        var hoved = aarsak.value + (aarsak.unit ? " " + aarsak.unit : "");
        var under = "· " + aarsak.service + " · sett " + klokke(aarsak.observed_at) +
          (aarsak.rule ? " · " + aarsak.rule : "") + (aarsak.effect ? ". " + aarsak.effect : "");
        liste.appendChild(linje("Data", "data", hoved, under));
      } else if (aarsak.kind === "model") {
        var svar = "«" + aarsak.question + "» " + tall(Number(aarsak.probability).toFixed(2)) +
          (aarsak.scale ? " av " + aarsak.scale : "") + " · " + aarsak.band;
        liste.appendChild(linje("Modell", "modell", svar, ""));
      } else if (aarsak.kind === "crowd") {
        var folk = aarsak.votes + (aarsak.votes === 1 ? " stemme" : " stemmer") + " · " +
          Math.round(aarsak.share * 100) + " prosent" + (aarsak.depth ? " · dybde " + aarsak.depth : "");
        liste.appendChild(linje("Folk", "folk", folk, ""));
      } else if (aarsak.kind === "house") {
        liste.appendChild(linje("Husvekt", "hus", "vekt " + tall(aarsak.weight), "· versjon " + aarsak.version));
      } else if (aarsak.kind === "rule") {
        liste.appendChild(linje("Regel", "hus", aarsak.rule + ": " + aarsak.text, ""));
      }
    });
    boks.appendChild(liste);
    if (record.note) {
      var merknad = document.createElement("p");
      merknad.className = "merknad";
      merknad.textContent = record.note;
      boks.appendChild(merknad);
    }
    if (medKreditering && record.credits && record.credits.length) {
      var kred = document.createElement("p");
      kred.className = "kreditering";
      kred.textContent = record.credits.join(" · ");
      boks.appendChild(kred);
    }
    return boks;
  }

  function provenansPanel(record) {
    var panel = provenansInnhold(record, true);
    panel.hidden = true;
    panel.id = "prov-" + record.decision_id + "-" + record.option_id;
    return panel;
  }

  function alternativKort(alternativ, beslutning) {
    var li = document.createElement("li");
    li.className = "alternativ";
    li.dataset.id = alternativ.id;

    var rad = document.createElement("div");
    rad.className = "rad";

    var knapp = document.createElement("button");
    knapp.type = "button";
    knapp.className = "stem";
    knapp.setAttribute("aria-pressed", "false");
    knapp.setAttribute("aria-label", "Stem på " + alternativ.tekst);
    knapp.textContent = "Stem";
    // Er vinduet ikke åpent, sier knappen hvorfor i stedet for å se død ut.
    var stemmeStatus = (beslutning.stemmer && beslutning.stemmer.status) || "aapen";
    if (stemmeStatus === "aapen") {
      knapp.addEventListener("click", function () { stem(beslutning.id, alternativ.id, li, knapp); });
    } else {
      knapp.disabled = true;
      knapp.textContent = stemmeStatus === "talt" ? "Talt" : (stemmeStatus === "stengt" ? "Stengt" : "Åpner");
      knapp.title = stemmeTekst(beslutning);
    }

    var tekstblokk = document.createElement("div");
    var t = document.createElement("div");
    t.className = "tekst";
    t.textContent = alternativ.tekst;
    var k = document.createElement("div");
    k.className = "konsekvens";
    k.textContent = alternativ.konsekvens;
    tekstblokk.appendChild(t);
    tekstblokk.appendChild(k);

    rad.appendChild(knapp);
    rad.appendChild(tekstblokk);
    li.appendChild(rad);

    var panel = provenansPanel(alternativ.provenans);
    var hvorfor = document.createElement("button");
    hvorfor.type = "button";
    hvorfor.className = "hvorfor";
    hvorfor.textContent = "Hvorfor?";
    hvorfor.setAttribute("aria-expanded", "false");
    hvorfor.setAttribute("aria-controls", panel.id);
    hvorfor.addEventListener("click", function (hendelse) {
      hendelse.stopPropagation();
      var aapen = hvorfor.getAttribute("aria-expanded") === "true";
      if (peker()) {
        // Paa peker aapner hover kortet, og klikket fester det.
        if (aapen && hvorfor.dataset.laast === "1") {
          settAapen(hvorfor, panel, false);
          hvorfor.dataset.laast = "0";
        } else {
          settAapen(hvorfor, panel, true);
          hvorfor.dataset.laast = "1";
        }
      } else {
        settAapen(hvorfor, panel, !aapen);
        hvorfor.dataset.laast = aapen ? "0" : "1";
      }
    });
    li.addEventListener("mouseenter", function () {
      if (peker()) settAapen(hvorfor, panel, true);
    });
    li.addEventListener("mouseleave", function () {
      if (peker() && hvorfor.dataset.laast !== "1") settAapen(hvorfor, panel, false);
    });

    tekstblokk.appendChild(hvorfor);
    li.appendChild(panel);
    return li;
  }

  function peker() { return window.matchMedia("(hover: hover)").matches; }

  function settAapen(knapp, panel, aapen) {
    panel.hidden = !aapen;
    knapp.setAttribute("aria-expanded", aapen ? "true" : "false");
    knapp.textContent = aapen ? "Skjul" : "Hvorfor?";
  }

  function stemmetallet(beslutning) {
    if (!beslutning.stemmer || beslutning.stemmer.status !== "talt" || !beslutning.stemmer.fordeling) return null;
    if (!beslutning.stemmer.antall) {
      var tom = document.createElement("div");
      tom.className = "stemmetallet";
      tom.textContent = "Stemmene er talt: ingen stemmer er avgitt.";
      return tom;
    }
    var boks = document.createElement("div");
    boks.className = "stemmetallet";
    var tittel = document.createElement("p");
    tittel.textContent = beslutning.stemmer.antall + " stemmer. Fordelingen er åpen:";
    boks.appendChild(tittel);
    var soyle = document.createElement("div");
    soyle.className = "soyle";
    beslutning.alternativer.forEach(function (a) {
      var andel = beslutning.stemmer.fordeling[a.id] || 0;
      // Navnet og tallet staar paa linja, og andelen er en stang under. Da holder kortet
      // maalet ogsaa naar de tre valgene staar side om side.
      var rad = document.createElement("div");
      rad.className = "soyle-rad";
      var navn = document.createElement("span");
      navn.className = "soyle-navn";
      navn.textContent = a.tekst;
      var tall = document.createElement("span");
      tall.className = "soyle-tall";
      tall.textContent = Math.round(andel * 100) + " prosent";
      var stang = document.createElement("span");
      stang.className = "soyle-stang";
      stang.style.width = Math.max(6, Math.round(andel * 100)) + "%";
      rad.appendChild(navn);
      rad.appendChild(tall);
      rad.appendChild(stang);
      soyle.appendChild(rad);
    });
    boks.appendChild(soyle);
    return boks;
  }

  function beslutningsKort(beslutning) {
    var seksjon = document.createElement("section");
    seksjon.className = "beslutning";
    seksjon.id = "beslutning-" + beslutning.id;

    var h = document.createElement("h2");
    h.textContent = beslutning.tittel;
    var p = document.createElement("p");
    p.className = "sporsmal";
    p.textContent = beslutning.sporsmal;
    seksjon.appendChild(h);
    seksjon.appendChild(p);

    var liste = document.createElement("ul");
    liste.className = "alternativer";
    var mine = mineStemmer(dag.partisjon);
    beslutning.alternativer.forEach(function (alternativ) {
      var kort = alternativKort(alternativ, beslutning);
      if (mine[beslutning.id] === alternativ.id) {
        kort.classList.add("valgt");
        var knapp = kort.querySelector("button.stem");
        knapp.setAttribute("aria-pressed", "true");
        knapp.textContent = "Stemt";
        knapp.disabled = true;
        kort.querySelectorAll("button.stem").forEach(function (b) { b.disabled = true; });
      }
      liste.appendChild(kort);
    });
    seksjon.appendChild(liste);

    if (beslutning.avvist && beslutning.avvist.length) {
      var detalj = document.createElement("details");
      detalj.className = "avvist";
      var summar = document.createElement("summary");
      summar.textContent = "Valgt bort før du fikk se dem (" + beslutning.avvist.length + ")";
      detalj.appendChild(summar);
      var ul = document.createElement("ul");
      beslutning.avvist.forEach(function (a) {
        var li = document.createElement("li");
        var tekst = document.createElement("p");
        tekst.className = "avvistgrunn";
        tekst.textContent = a.tekst + ": " + a.grunn;
        li.appendChild(tekst);
        if (a.provenans) li.appendChild(provenansInnhold(a.provenans, true));
        ul.appendChild(li);
      });
      detalj.appendChild(ul);
      seksjon.appendChild(detalj);
    }

    var telling = stemmetallet(beslutning);
    if (telling) seksjon.appendChild(telling);
    else {
      var skjult = document.createElement("p");
      skjult.className = "stemmetallet";
      skjult.textContent = stemmeTekst(beslutning);
      seksjon.appendChild(skjult);
    }
    return seksjon;
  }

  // Én setning per tilstand, så en lukket knapp aldri står uten grunn.
  function stemmeTekst(beslutning) {
    var s = beslutning.stemmer || {};
    var til = s.talt_kl || "18:30";
    if (s.status === "talt") return "Stemmene er talt klokka " + til + ".";
    if (s.status === "stengt") return "Stemmingen er stengt for denne kvelden. Kvelden skrives likevel.";
    if (s.status === "skjult") return "Stemmevinduet åpner når kvelden før er talt, klokka " + til + ".";
    return "Stemmene er skjult til klokka " + til + ". Stemmevinduet står åpent til da.";
  }

  function stem(beslutningId, alternativId, kort, knapp) {
    if (!dag) return;
    knapp.disabled = true;
    meld("Sender stemmen …");
    hent(API + "/stemme", {
      tidsgrense: 15000,
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dato: dag.partisjon,
        beslutning: beslutningId,
        alternativ: alternativId,
        klient: klientId(),
        nonce: nonce()
      })
    }).then(function (svar) {
      if (!svar.ok) {
        return svar.json().then(function (data) { throw new Error(data.feil || "Stemmen ble ikke tatt imot."); });
      }
      return svar.json();
    }).then(function () {
      lagreStemme(dag.partisjon, beslutningId, alternativId);
      kort.classList.add("valgt");
      knapp.setAttribute("aria-pressed", "true");
      knapp.textContent = "Stemt";
      var alle = kort.parentElement.querySelectorAll(".alternativ");
      Array.prototype.forEach.call(alle, function (annet) {
        if (annet !== kort) {
          var b = annet.querySelector("button.stem");
          if (b) b.disabled = true;
        }
      });
      meld("Stemmen din er registrert.");
      kanskjeAlleTre();
    }).catch(function (feil) {
      knapp.disabled = false;
      meld("");
      visFeil(forklar(feil), function () { stem(beslutningId, alternativId, kort, knapp); });
    });
  }

  function kanskjeAlleTre() {
    if (!dag) return;
    var alle = Array.isArray(dag.beslutninger) ? dag.beslutninger : [];
    if (!alle.length) return;
    var mine = mineStemmer(dag.partisjon);
    var antall = alle.filter(function (b) { return mine[b.id]; }).length;
    if (antall >= alle.length) {
      var sete = document.getElementById("sete");
      if (sete) {
        sete.hidden = false;
        meld("Du har stemt i alle tre. Middagen skrives klokka 19:00.");
      }
    }
  }

  function visFeil(melding, proevIgjen) {
    var gammel = document.querySelector(".feil");
    if (gammel) gammel.remove();
    var p = document.createElement("p");
    p.className = "feil";
    p.setAttribute("role", "alert");
    p.textContent = melding;
    if (proevIgjen) {
      var knapp = document.createElement("button");
      knapp.type = "button";
      knapp.className = "proev";
      knapp.textContent = "Prøv igjen";
      knapp.addEventListener("click", function () { p.remove(); proevIgjen(); });
      p.appendChild(knapp);
    }
    var hoved = document.getElementById("beslutninger");
    hoved.parentElement.insertBefore(p, hoved);
  }

  // Etter at klokka har passert tellingen skal resultatet dukke opp uten at noen laster siden på nytt.
  // Vi spør det lille /telling-endepunktet, ikke hele dagen, og gir oss etter et kvarter.
  var tellingForsoek = 0;
  var vriForsoek = 0;

  function foelgTellingen(data) {
    var liste = Array.isArray(data.beslutninger) ? data.beslutninger : [];
    var venter = liste.some(function (b) { return b.stemmer && b.stemmer.status !== "talt"; });
    if (!venter) return;
    var talt = null;
    liste.forEach(function (b) { if (!talt && b.stemmer && b.stemmer.talt_kl) talt = b.stemmer.talt_kl; });
    if (!talt) return;
    var naa = new Date();
    var deler = String(talt).split(":");
    var teller = new Date(naa.getFullYear(), naa.getMonth(), naa.getDate(),
                          Number(deler[0]) || 0, Number(deler[1]) || 0);
    if (naa.getTime() < teller.getTime()) return;
    if (tellingForsoek >= TELLING_MAKS) return;
    tellingForsoek += 1;
    setTimeout(sjekkTellingen, TELLING_SPORRING_MS);
  }

  function sjekkTellingen() {
    hent(API + "/telling", { tidsgrense: 8000 })
      .then(function (svar) { return svar.ok ? svar.json() : null; })
      .then(function (t) {
        if (t && t.status === "talt") { lastDagen(); return; }
        if (dag) foelgTellingen(dag);
      })
      .catch(function () { if (dag) foelgTellingen(dag); });
  }

  function visKveldsbilde(data) {
    var ramme = document.getElementById("kveldsbilde-ramme");
    var bilde = document.getElementById("kveldsbilde");
    var nummer = data.dag && data.dag.nr ? Number(data.dag.nr) : 0;
    var hero = document.getElementById("hero-ramme");
    if (!ramme || !bilde || !(nummer >= 1 && nummer <= 9)) {
      // Uten et bilde for kvelden staar det faste bildet over forklaringen.
      if (ramme) { ramme.hidden = true; }
      if (hero) { hero.hidden = false; }
      return;
    }
    if (hero) { hero.hidden = true; }
    var sted = (data.scene && data.scene.sted) || "Molde";
    bilde.onerror = function () {
      // Mangler bildet for kvelden, staar det faste bildet i stedet for et brukket ikon.
      ramme.hidden = true;
      if (hero) { hero.hidden = false; }
    };
    bilde.src = "bilder/kveld-" + nummer + ".webp";
    bilde.alt = "Kvelden " + nummer + " i påskeuka, fra huset i " + sted + ".";
    ramme.hidden = false;
  }

  function visVri(data) {
    var seksjon = document.getElementById("vri");
    var vri = data.vri;
    var status = data.vri_status || {};
    var valg = document.getElementById("vri-valg");
    if (!seksjon) return;
    if (!vri || !vri.id) {
      // Før vrien slår inn står det bare når den kommer. Vrien er kveldens vendepunkt, og et
      // vendepunkt som ligger åpent fra morgenen er ikke et vendepunkt.
      if (status.status === "venter") {
        tekst(document.getElementById("vri-tittel"), "Vrien slår inn klokka " + (status.klokke || "18:00") + ".");
        tekst(document.getElementById("vri-status"), "Den kan endre ett av valgene, og den vises her når den har slått inn.");
        tekst(document.getElementById("vri-fortelling"), "");
        tekst(document.getElementById("vri-provenans"), "");
        tekst(document.getElementById("vri-sporsmal"), "");
        document.getElementById("vri-bevis").innerHTML = "";
        document.getElementById("vri-alternativer").innerHTML = "";
        if (valg) valg.hidden = true;
        seksjon.classList.add("venter");
        seksjon.hidden = false;
        return;
      }
      seksjon.hidden = true;
      return;
    }
    if (valg) valg.hidden = false;
    seksjon.classList.remove("venter");
    tekst(document.getElementById("vri-tittel"), vri.tittel || "Kveldens vri");
    tekst(document.getElementById("vri-status"), "Slo inn klokka " + (vri.klokke || "18:00") + ".");
    tekst(document.getElementById("vri-fortelling"), vri.fortelling || "");
    tekst(document.getElementById("vri-provenans"), vri.provenans || "");

    var bevis = document.getElementById("vri-bevis");
    bevis.innerHTML = "";
    (vri.bevis || []).forEach(function (aarsak) {
      if (aarsak && aarsak.kind === "data") {
        var hoved = aarsak.value + (aarsak.unit ? " " + aarsak.unit : "");
        var under = "· " + aarsak.service + " · sett " + klokke(aarsak.observed_at) +
          (aarsak.effect ? ". " + aarsak.effect : "");
        bevis.appendChild(linje("Data", "data", hoved, under));
      }
    });

    var sporsmal = document.getElementById("vri-sporsmal");
    var alternativer = document.getElementById("vri-alternativer");
    alternativer.innerHTML = "";
    tekst(sporsmal, vri.sporsmal || "");
    sporsmal.hidden = !vri.sporsmal;
    (vri.alternativer || []).forEach(function (alternativ) {
      var li = document.createElement("li");
      li.textContent = alternativ.tekst || alternativ.id;
      if (alternativ.konsekvens) {
        var k = document.createElement("span");
        k.className = "kilde";
        k.textContent = " · " + alternativ.konsekvens;
        li.appendChild(k);
      }
      alternativer.appendChild(li);
    });

    seksjon.hidden = false;
  }

  // Neste kveld: hva som kan skje, og hva det avhenger av. Linjene kommer ferdig skrevet fra API-et,
  // som bare sier det den neste kveldens egne data og vrier tillater.
  function visNeste(data) {
    var seksjon = document.getElementById("neste");
    var neste = data.neste;
    if (!seksjon) return;
    if (!neste || !neste.dato) {
      seksjon.hidden = true;
      return;
    }
    var navn = (neste.navn || "").toLowerCase();
    tekst(document.getElementById("neste-merke"), "I morgen");
    tekst(document.getElementById("neste-tittel"), neste.tittel || neste.navn || "");

    var liste = document.getElementById("neste-linjer");
    liste.innerHTML = "";
    var linjer = (neste.teaser && neste.teaser.linjer) || [];
    linjer.forEach(function (linje) {
      var li = document.createElement("li");
      // Eget prefiks på klassen: «vri» er allerede navnet på kveldens vri-flate.
      li.className = "neste-linje slag-" + (linje.slag || "kan");
      li.textContent = linje.tekst;
      liste.appendChild(li);
    });
    liste.hidden = !linjer.length;

    tekst(document.getElementById("neste-aapent"), neste.apen
      ? "Stemmevinduet for " + navn + " er åpent nå, og telles klokka " + (neste.talt_kl || "18:30") + "."
      : "Stemmevinduet for " + navn + " åpner når kvelden i kveld er talt, klokka " +
        (neste.aapner_kl || "18:30") + ".");

    var rad = document.getElementById("neste-lenke-rad");
    if (neste.apen) {
      document.getElementById("neste-lenke").href = "?dato=" + encodeURIComponent(neste.dato);
      tekst(document.getElementById("neste-lenke-dag"), navn + " " + marsdag(neste.dato));
      if (rad) rad.hidden = false;
    } else if (rad) {
      rad.hidden = true;
    }
    seksjon.hidden = false;
  }

  // Klokka 18:00 skal vrien dukke opp uten at noen laster siden på nytt. Vi spør det samme
  // /dag-endepunktet, venter til klokka har passert, og gir oss etter et visst antall forsøk.
  function foelgVrien(data) {
    var status = (data && data.vri_status) || {};
    if (status.status !== "venter") return;
    if (vriForsoek >= VRI_MAKS) return;
    var deler = String(status.klokke || "18:00").split(":");
    var naa = new Date();
    var naar = new Date(naa.getFullYear(), naa.getMonth(), naa.getDate(),
                        Number(deler[0]) || 0, Number(deler[1]) || 0);
    var vent = naar.getTime() - naa.getTime();
    if (vent > 0) {
      setTimeout(sjekkVrien, Math.min(vent + 2000, 900000));
      return;
    }
    setTimeout(sjekkVrien, VRI_SPORRING_MS);
  }

  function sjekkVrien() {
    vriForsoek += 1;
    hent(API + "/dag" + dagSporring(), { tidsgrense: 8000 })
      .then(function (svar) { return svar.ok ? svar.json() : null; })
      .then(function (data) {
        if (!data) return;
        if (data.vri && data.vri.id) { lastDagen(); return; }
        if (dag) foelgVrien(data);
      })
      .catch(function () { if (dag) foelgVrien(dag); });
  }

  function tegn(data) {
    dag = data;
    tellingForsoek = 0;
    vriForsoek = 0;
    var scene = data.scene || {};
    var liste = Array.isArray(data.beslutninger) ? data.beslutninger : [];
    var navn = data.dag && data.dag.navn ? data.dag.navn : "Middag";
    tekst(document.getElementById("dato"), navn + " " + new Date(data.dato + "T12:00:00").getDate() +
      ". mars 2027");
    if (scene.aapning) tekst(document.getElementById("aapning"), scene.aapning);
    if (scene.replikk) tekst(document.getElementById("replikk"), scene.replikk);
    if (scene.fortelling) tekst(document.getElementById("fortelling"), scene.fortelling);

    var forhold = document.getElementById("forhold");
    forhold.innerHTML = "";
    (data.forhold || []).forEach(function (f) {
      var li = document.createElement("li");
      li.textContent = f.navn + ": " + f.verdi;
      if (f.sett) {
        var k = document.createElement("span");
        k.className = "kilde";
        k.textContent = " · " + f.tjeneste + " " + klokke(f.sett);
        li.appendChild(k);
      }
      forhold.appendChild(li);
    });

    visKveldsbilde(data);
    visVri(data);
    visNeste(data);

    var beholder = document.getElementById("beslutninger");
    beholder.innerHTML = "";
    if (!liste.length) {
      var tom = document.createElement("p");
      tom.className = "laster";
      tom.textContent = "Denne kvelden er ikke skrevet ennå.";
      beholder.appendChild(tom);
    }
    liste.forEach(function (b) { beholder.appendChild(beslutningsKort(b)); });

    var motor = document.getElementById("motor");
    var motorData = data.motor || {};
    var merknad = motorData.merknad ? " " + motorData.merknad : "";
    tekst(motor, "Hvert valg er vurdert av beslutningsmodellen. Kortet viser spørsmålet den fikk, svaret " +
      "og dataverdien bak, og ingenting er skrevet etterpå." + merknad);

    var krediteringer = [];
    liste.forEach(function (b) {
      b.alternativer.forEach(function (a) {
        (a.provenans.credits || []).forEach(function (k) {
          if (krediteringer.indexOf(k) === -1) krediteringer.push(k);
        });
      });
    });
    tekst(document.getElementById("kreditering"), krediteringer.join(" · "));

    foelgVrien(data);

    if (data.prove) {
      var prove = document.createElement("p");
      prove.className = "laster";
      prove.textContent = "Prøvedag: serien starter palmesøndag 21. mars 2027. Det du ser nå er dag 1, med dagens ekte data.";
      beholder.parentElement.insertBefore(prove, beholder);
    }
    kanskjeAlleTre();
    foelgTellingen(data);
  }

  function lastDagen() {
    var beholder = document.getElementById("beslutninger");
    beholder.innerHTML = '<p class="laster" id="laster">Dekker bordet …</p>';
    meld("");
    hent(API + "/dag" + dagSporring())
      .then(function (svar) {
        if (!svar.ok) throw new Error("Bordet kunne ikke dekkes akkurat nå.");
        return svar.json();
      })
      .then(tegn)
      .catch(function (feil) {
        beholder.innerHTML = "";
        visFeil(forklar(feil) + " Prøv igjen om litt.", lastDagen);
      });
  }

  function meldPa(hendelse) {
    hendelse.preventDefault();
    var epost = document.getElementById("pamelding-epost");
    var samtykke = document.getElementById("pamelding-samtykke");
    var status = document.getElementById("pamelding-status");
    if (!epost || !samtykke || !status) return;
    if (!epost.value || !samtykke.checked) {
      status.textContent = "Fyll inn adressen og kryss av for at du vil ha påminnelsen.";
      return;
    }
    status.textContent = "Sender …";
    fetch(API + "/paamelding", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ epost: epost.value, samtykke: true })
    }).then(function (svar) {
      return svar.json().then(function (data) { return { ok: svar.ok, data: data }; });
    }).then(function (ut) {
      if (!ut.ok || !ut.data.ok) {
        tekst(status, ut.data.grunn || "Det gikk ikke. Prøv igjen om litt.");
        return;
      }
      status.textContent = "Sjekk innboksen: vi har sendt deg en lenke du må trykke på for å bekrefte.";
      epost.value = "";
      samtykke.checked = false;
    }).catch(function () {
      status.textContent = "Det gikk ikke. Prøv igjen om litt.";
    });
  }

  var pameldingTid = document.getElementById("pamelding-tid");
  var pameldingSkjema = document.getElementById("pamelding-skjema");
  var pameldingStengt = document.getElementById("pamelding-stengt");
  if (pameldingTid || pameldingSkjema) {
    fetch(API + "/dag").then(function (svar) { return svar.json(); }).then(function (data) {
      var apen = data && data.pamelding;
      if (!apen) return;
      if (apen.klokke && pameldingTid) pameldingTid.textContent = apen.klokke;
      if (apen.aapen) {
        if (pameldingSkjema) pameldingSkjema.hidden = false;
        if (pameldingStengt) pameldingStengt.hidden = true;
      }
    }).catch(function () {});
  }

  if (pameldingSkjema) { pameldingSkjema.addEventListener("submit", meldPa); }

  lastDagen();
})();
