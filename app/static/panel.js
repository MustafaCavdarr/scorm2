/* Panel: tablo seçimi ("tümünü seç / tümünü kaldır"), sayaç ve "seçililere uygula". Bağımlılık yok. */
(function () {
  function ogeler(grup) { return grup.querySelectorAll('input.sec'); }

  function guncelle(grup) {
    var liste = ogeler(grup), secili = 0, i;
    for (i = 0; i < liste.length; i++) { if (liste[i].checked) { secili++; } }
    var hepsi = grup.querySelector('[data-hepsi]');
    if (hepsi) {
      hepsi.checked = liste.length > 0 && secili === liste.length;
      hepsi.indeterminate = secili > 0 && secili < liste.length;
    }
    var sayaclar = grup.querySelectorAll('[data-sayac]');
    for (i = 0; i < sayaclar.length; i++) { sayaclar[i].textContent = secili; }
    var gerekli = grup.querySelectorAll('[data-secili-gerekli]');
    for (i = 0; i < gerekli.length; i++) { gerekli[i].disabled = secili === 0; }
    document.dispatchEvent(new CustomEvent('secim'));
  }

  function hepsiniAyarla(grup, deger) {
    var liste = ogeler(grup);
    for (var i = 0; i < liste.length; i++) { liste[i].checked = deger; }
    guncelle(grup);
  }

  var gruplar = document.querySelectorAll('[data-secim-grup]');
  Array.prototype.forEach.call(gruplar, function (grup) {
    var hepsi = grup.querySelector('[data-hepsi]');
    if (hepsi) { hepsi.addEventListener('change', function () { hepsiniAyarla(grup, hepsi.checked); }); }
    Array.prototype.forEach.call(grup.querySelectorAll('[data-tumunu-sec]'), function (b) {
      b.addEventListener('click', function () { hepsiniAyarla(grup, true); });
    });
    Array.prototype.forEach.call(grup.querySelectorAll('[data-tumunu-kaldir]'), function (b) {
      b.addEventListener('click', function () { hepsiniAyarla(grup, false); });
    });
    grup.addEventListener('change', function (e) {
      if (e.target.classList && e.target.classList.contains('sec')) { guncelle(grup); }
    });
    // Üstteki varsayılan bitiş/adet değerlerini satırlara yazar (seçili satır varsa yalnızca onlara, yoksa hepsine)
    Array.prototype.forEach.call(grup.querySelectorAll('[data-uygula]'), function (b) {
      b.addEventListener('click', function () {
        var tumu = Array.prototype.slice.call(ogeler(grup));
        var secili = tumu.filter(function (o) { return o.checked; });
        var hedef = secili.length ? secili : tumu;
        Array.prototype.forEach.call(grup.querySelectorAll('[data-varsayilan]'), function (v) {
          if (!v.value) { return; }
          hedef.forEach(function (o) {
            var satir = o.closest('tr');
            var alan = satir && satir.querySelector('[data-alan="' + v.getAttribute('data-varsayilan') + '"]');
            if (alan) { alan.value = v.value; }
          });
        });
      });
    });
    guncelle(grup);
  });
})();
