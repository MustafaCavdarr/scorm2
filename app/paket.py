"""SCORM paketi üretimi (panelden indirme için).
BU DOSYA ÜRETİLMİŞTİR: şablon ve manifest kodu paket üreticideki (scorm_uretici.py) ile aynıdır.
Değiştirmek için scorm_uretici.py'yi düzenleyip `python tools/senkronla.py <yol>` çalıştırın.
"""
import hashlib
import html
import io
import json
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape


def slug(metin):
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return re.sub(r"[^a-z0-9]+", "-", metin.translate(tr).lower()).strip("-") or "kurs"


def js_json(obj):
    """HTML <script> içine güvenle gömülebilir JSON."""
    s = json.dumps(obj, ensure_ascii=False)
    return s.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


SCO_TEMPLATE = r"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__KURS__</title>
<style>
__FONTFACE__
:root{
  --ana:#FF1B5A; --turuncu:#FF8D00; --mavi:#00BDFF; --mor:#A624F0; --yesil:#62DC5A;
  --murekkep:#231F20; --gri:#6B6567; --cizgi:#E8E4E5; --zemin:#FFFFFF; --acik:#FFF0F4;
  --gecis:linear-gradient(90deg,#FF1B5A 0%,#FF8D00 100%);
}
*{box-sizing:border-box;margin:0}
[hidden]{display:none!important}
body{font-family:'Averta','Montserrat','Segoe UI',Helvetica,Arial,sans-serif;color:var(--murekkep);
  background:var(--zemin);display:flex;flex-direction:column;min-height:100vh;line-height:1.5}
.ust{flex:none;display:flex;align-items:center;justify-content:space-between;padding:10px 32px;
  background:#fff;border-bottom:1px solid var(--cizgi)}
.ust img{height:54px;width:auto;display:block}
.wm{font-weight:800;font-size:28px;letter-spacing:-.5px;line-height:1;
  background:var(--gecis);-webkit-background-clip:text;background-clip:text;color:transparent}
.kurs{font-size:14px;color:var(--gri);font-weight:600;text-align:right}
.bant{flex:none;position:relative;overflow:hidden;background:var(--gecis);color:#fff;padding:30px 32px 32px}
.bant::before,.bant::after{content:"";position:absolute;border:34px solid rgba(255,255,255,.16);border-radius:50%}
.bant::before{width:330px;height:330px;right:-40px;top:-120px}
.bant::after{width:330px;height:330px;right:250px;top:-60px}
.bant-ic{position:relative;max-width:1240px;margin:0 auto}
.etiket{font-size:14px;font-weight:400;opacity:.92}
.isim{font-size:26px;font-weight:800;line-height:1.2;margin-bottom:12px}
.ayrac{width:200px;height:2px;background:rgba(255,255,255,.85);margin:0 0 14px}
.baslik{font-size:30px;font-weight:800;line-height:1.2;max-width:720px}
.govde{flex:1;width:100%;max-width:1240px;margin:0 auto;padding:28px 32px 20px;
  display:grid;grid-template-columns:300px minmax(0,1fr);gap:32px;align-items:start}
.govde.tek{grid-template-columns:minmax(0,1fr);max-width:1040px}
.govde.tek .icindekiler{display:none}
.icindekiler{border:2px solid var(--cizgi);border-radius:18px;padding:16px 10px 10px;
  position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto}
.icindekiler h2{font-size:18px;font-weight:800;padding:0 12px 10px}
.icindekiler ol{list-style:none;padding:0}
.oge{display:flex;gap:12px;align-items:flex-start;width:100%;text-align:left;background:none;color:inherit;
  border:0;border-radius:12px;padding:10px 12px;font:inherit;font-weight:600;font-size:14px;line-height:1.35;cursor:pointer}
.oge:hover{background:#faf7f8}
.oge[aria-current="true"]{background:var(--acik);font-weight:800}
.nokta{flex:none;width:20px;height:20px;border-radius:50%;border:2px solid var(--cizgi);margin-top:1px;
  display:flex;align-items:center;justify-content:center;font-size:12px;color:#fff;line-height:1}
.oge[aria-current="true"] .nokta{border-color:var(--ana)}
.oge.bitti .nokta{background:var(--yesil);border-color:var(--yesil)}
.oge.bitti .nokta::after{content:"\2713";font-weight:800}
.oge:focus-visible,.dugme:focus-visible{outline:3px solid var(--mavi);outline-offset:2px}
.sahne{position:relative;width:100%;aspect-ratio:16/9;background:#000;border-radius:18px;overflow:hidden}
.sahne iframe,.sahne video{position:absolute;inset:0;width:100%;height:100%;border:0;background:#000}
.engel{position:absolute;top:0;right:0;width:76px;height:64px;background:#000;z-index:3}
.gecis{position:absolute;inset:0;z-index:4;background:rgba(35,31,32,.88);color:#fff;display:flex;
  align-items:center;justify-content:center;text-align:center;padding:24px}
.gecis .g-etiket{font-size:14px;opacity:.85}
.gecis .g-baslik{font-size:24px;font-weight:800;line-height:1.25;margin:4px auto 8px;max-width:30ch}
.gecis .g-sure{font-size:14px;opacity:.85;margin-bottom:6px}
.gecis .dugme{margin:6px 5px 0}
.gecis .dugme.ikincil{background:transparent;border:2px solid #fff;padding:8px 18px}
.devam{margin-top:12px;padding:10px 14px;border-radius:12px;background:var(--acik);font-size:14px}
.alt{display:grid;grid-template-columns:1fr 320px;gap:36px;margin-top:26px;align-items:start}
.aciklama h2{font-size:20px;font-weight:700;margin-bottom:8px}
.aciklama p{color:#3a3537;max-width:62ch}
.panel{border:2px solid var(--cizgi);border-radius:18px;padding:20px;display:flex;gap:16px;align-items:center}
.halka{flex:none;width:64px;height:64px;transform:rotate(-90deg)}
.halka circle{fill:none;stroke-width:7}
.halka .iz{stroke:var(--cizgi)}
.halka .ilerle{stroke:var(--ana);stroke-linecap:round;transition:stroke-dashoffset .6s linear}
.panel.bitti .halka .ilerle{stroke:var(--yesil)}
.durum{font-size:15px;font-weight:700;line-height:1.3}
.durum small{display:block;font-weight:400;color:var(--gri);font-size:13px;margin-top:2px}
.dugme{margin-top:10px;font:inherit;font-weight:700;font-size:15px;color:#fff;background:var(--ana);
  border:0;border-radius:999px;padding:10px 20px;cursor:pointer}
.dugme:disabled{background:var(--cizgi);color:var(--gri);cursor:not-allowed}
.lisans{flex:1;display:flex;align-items:center;justify-content:center;padding:48px 24px}
.lisans-kutu{max-width:560px;width:100%;text-align:center;border:2px solid var(--cizgi);border-radius:18px;padding:36px 28px}
.lisans-kutu h2{font-size:26px;font-weight:800;line-height:1.25;margin-bottom:10px}
.lisans-kutu p{color:#3a3537}
.lisans-kutu .dugme{margin-top:18px}
.kod-form{margin-top:18px;display:flex;gap:10px;justify-content:center;flex-wrap:wrap}
.kod-form input{font:inherit;color:var(--murekkep);border:2px solid var(--cizgi);border-radius:12px;padding:10px 14px;min-width:260px}
.kod-form input:focus{outline:3px solid var(--mavi);outline-offset:1px;border-color:var(--mavi)}
.kod-form .dugme{margin-top:0}
.lisans-halka{width:56px;height:56px;border-radius:50%;border:7px solid var(--ana);margin:0 auto 18px}
.lisans-kutu.hata .lisans-halka{border-color:var(--ana)}.lisans-kutu.bekle .lisans-halka{border-color:var(--cizgi);border-top-color:var(--ana)}
.alt-bilgi{display:flex;justify-content:flex-end;padding:0 32px 16px;font-size:11px;color:var(--gri)}
@media (max-width:900px){
  .ust,.bant,.govde{padding-left:18px;padding-right:18px}
  .govde{grid-template-columns:minmax(0,1fr);gap:20px}
  .icindekiler{position:static;max-height:260px}
  .alt{grid-template-columns:1fr;gap:20px}
  .isim,.baslik{font-size:24px}
}
@media (prefers-reduced-motion:reduce){.halka .ilerle{transition:none}}
</style>
</head>
<body>
<header class="ust">
  __LOGO__
  <span class="kurs">__KURS__</span>
</header>
<section class="bant">
  <div class="bant-ic">
    <div id="egitmen-blok" hidden>
      <p class="etiket">Eğitmen</p>
      <p class="isim" id="egitmen"></p>
      <div class="ayrac"></div>
    </div>
    <h1 class="baslik" id="baslik"></h1>
  </div>
</section>
<section class="lisans" id="lisans" hidden>
  <div class="lisans-kutu bekle" id="lisans-kutu">
    <div class="lisans-halka" aria-hidden="true"></div>
    <h2 id="lisans-baslik" role="alert"></h2>
    <p id="lisans-mesaj"></p>
    <button class="dugme" id="lisans-tekrar" type="button" hidden>Tekrar dene</button>
    <form class="kod-form" id="kod-form" hidden>
      <input id="kod-giris" type="text" autocomplete="off" spellcheck="false" placeholder="Lisans kodu (YDA-…)" aria-label="Lisans kodu">
      <button class="dugme" type="submit">Devam</button>
    </form>
  </div>
</section>
<div class="govde" id="govde">
  <nav class="icindekiler" aria-label="İçindekiler">
    <h2>İçindekiler</h2>
    <ol id="liste"></ol>
  </nav>
  <main>
    <div class="sahne" id="sahne"></div>
    <div class="devam" id="devam" hidden></div>
    <div class="alt">
      <div class="aciklama" id="aciklama"></div>
      <div class="panel" id="panel">
        <svg class="halka" viewBox="0 0 64 64" aria-hidden="true">
          <circle class="iz" cx="32" cy="32" r="26"></circle>
          <circle class="ilerle" id="ilerle" cx="32" cy="32" r="26" stroke-dasharray="163.36" stroke-dashoffset="163.36"></circle>
        </svg>
        <div>
          <div class="durum" id="durum"></div>
          <button class="dugme" id="tamamla" type="button" disabled>Videoyu tamamla</button>
          <button class="dugme" id="sonraki" type="button" hidden>Sonraki video</button>
        </div>
      </div>
    </div>
  </main>
</div>
<div class="alt-bilgi"><span>Bir YORDAM kuruluşudur.</span></div>

<script>
(function(){
var C = __CONFIG__;
var V = C.videolar||[], N = V.length, basladi = false;
var $ = function(id){return document.getElementById(id);};

/* ---------- SCORM 1.2 / 2004 ---------- */
var V12 = C.surum!=="2004";
var K = V12 ? {durum:"cmi.core.lesson_status", konum:"cmi.core.lesson_location", sure:"cmi.core.session_time", cikis:"cmi.core.exit"}
            : {durum:"cmi.completion_status", konum:"cmi.location", sure:"cmi.session_time", cikis:"cmi.exit"};
function findAPI(win,ad){
  var n=0;
  while(win && !win[ad] && win.parent && win.parent!==win && n<500){n++;win=win.parent;}
  return (win && win[ad]) ? win[ad] : null;
}
var api=null, apiAd=V12?"API":"API_1484_11";
try{api=findAPI(window,apiAd);}catch(e){}
if(!api && window.opener){try{api=findAPI(window.opener,apiAd);}catch(e){}}
var inited=false, finished=false;
function get(k){try{return api?String(V12?api.LMSGetValue(k):api.GetValue(k)):"";}catch(e){return "";}}
function set(k,v){try{if(api){if(V12)api.LMSSetValue(k,String(v));else api.SetValue(k,String(v));}}catch(e){}}
function commit(){try{if(api){if(V12)api.LMSCommit("");else api.Commit("");}}catch(e){}}
if(api){try{inited=String(V12?api.LMSInitialize(""):api.Initialize(""))==="true";}catch(e){}}

/* Her video için durum: e=geçen sn, p=konum, m=en ileri izlenen sn, d=tamamlandı */
var st=[], cur=0, i, status="";
function durumYukle(){
st=[]; cur=0;
for(i=0;i<N;i++){st.push({e:0,p:0,m:0,d:0});}
status = inited ? get(K.durum) : "";
if(inited){
  var hasState=false;
  try{
    var sd=JSON.parse(get("cmi.suspend_data")||"{}");
    if(sd.v&&sd.v.length){
      hasState=true;
      for(i=0;i<N&&i<sd.v.length;i++){st[i]={e:+sd.v[i][0]||0,p:+sd.v[i][1]||0,m:+sd.v[i][2]||0,d:sd.v[i][3]?1:0};}
      cur=Math.min(N-1,Math.max(0,+sd.c||0));
    }
  }catch(e){}
  if(!hasState&&(status==="completed"||status==="passed")){for(i=0;i<N;i++)st[i].d=1;}
  if(!status||status==="not attempted"||status==="unknown"){set(K.durum,"incomplete");commit();}
}
}
function hepsiBitti(){for(var k=0;k<N;k++){if(!st[k].d)return false;}return true;}

function pad(n,l){n=String(n);while(n.length<l)n="0"+n;return n;}
function fmt(s){s=Math.max(0,Math.round(s));
  if(!V12)return "PT"+Math.floor(s/3600)+"H"+Math.floor(s%3600/60)+"M"+(s%60)+"S";
  return pad(Math.floor(s/3600),4)+":"+pad(Math.floor(s%3600/60),2)+":"+pad(s%60,2)+".00";}
var t0=Date.now();

function saveState(){
  if(!inited||finished||!basladi)return;
  set("cmi.suspend_data",JSON.stringify({c:cur,v:st.map(function(x){return [Math.round(x.e),Math.round(x.p),Math.round(x.m),x.d];})}));
  set(K.konum,String(cur));
  set(K.cikis,hepsiBitti()?(V12?"":"normal"):"suspend");
  if(!V12){var say=0;for(var q=0;q<N;q++){if(st[q].d)say++;}set("cmi.progress_measure",(say/N).toFixed(2));}
  commit();
}
function finish(){
  if(finished)return;
  saveState();
  if(inited){
    set(K.sure,fmt((Date.now()-t0)/1000));
    set(K.cikis,(basladi&&!hepsiBitti())?"suspend":(V12?"":"normal"));
    commit();
    try{if(V12)api.LMSFinish("");else api.Terminate("");}catch(e){}
  }
  finished=true;
}
window.addEventListener("beforeunload",finish);
window.addEventListener("unload",finish);
window.addEventListener("pagehide",finish);

/* ---------- Arayüz ---------- */
var sonKayit=0, CIRC=163.36, timer=null, sayacTimer=null, otoGec=C.otoGec||"kapali";
function halka(oran){oran=Math.max(0,Math.min(1,oran));$("ilerle").style.strokeDashoffset=String(CIRC*(1-oran));}

function listeCiz(){
  var ol=$("liste"); ol.innerHTML="";
  V.forEach(function(v,k){
    var li=document.createElement("li"), b=document.createElement("button"), nk=document.createElement("span"), tx=document.createElement("span");
    b.type="button"; b.className="oge"+(st[k].d?" bitti":"");
    if(k===cur)b.setAttribute("aria-current","true");
    nk.className="nokta"; nk.setAttribute("aria-hidden","true");
    tx.textContent=v.baslik;
    if(st[k].d){var sr=document.createElement("span");sr.style.cssText="position:absolute;left:-9999px";sr.textContent=" (tamamlandı)";tx.appendChild(sr);}
    b.appendChild(nk); b.appendChild(tx);
    b.addEventListener("click",function(){ ac(k); });
    li.appendChild(b); ol.appendChild(li);
  });
}

function panelGuncelle(){
  var v=V[cur], s=st[cur], p=$("panel"), d=$("durum"), tb=$("tamamla"), sb=$("sonraki");
  function yaz(baslik,alt){d.textContent=baslik;var sm=document.createElement("small");sm.textContent=alt;d.appendChild(sm);}
  sb.hidden=true;
  if(s.d){
    p.className="panel bitti"; halka(1); tb.hidden=true;
    if(hepsiBitti()){yaz("Eğitim tamamlandı","Katılımınız kaydedildi.");}
    else{yaz("Bu video tamamlandı",cur<N-1?"Sıradaki videoya geçebilirsiniz.":"Kalan videoları içindekilerden açabilirsiniz.");}
    if(cur<N-1){sb.hidden=false;}
    return;
  }
  p.className="panel";
  if(v.tip==="video"){
    tb.hidden=true;
    yaz("Video sürüyor","Videonun en az %"+Math.round(C.oran*100)+"'i izlenince otomatik tamamlanır.");
  }else{
    tb.hidden=false;
    var gerek=v.minSn, kalan=Math.max(0,Math.ceil(gerek-s.e));
    halka(gerek>0?s.e/gerek:1);
    if(kalan>0){
      yaz("Video sürüyor","Tamamlama düğmesi "+Math.floor(kalan/60)+" dk "+pad(kalan%60,2)+" sn sonra açılır.");
      tb.disabled=true;
    }else{
      yaz("Video sürüyor","Videoyu bitirdiyseniz tamamlayabilirsiniz.");
      tb.disabled=false;
    }
  }
}

function tamamla(k){
  if(st[k].d)return;
  st[k].d=1;
  if(hepsiBitti()){set(K.durum,"completed");}
  saveState();
  listeCiz();
  if(k===cur)panelGuncelle();
}

function sayacTemizle(){if(sayacTimer){clearInterval(sayacTimer);sayacTimer=null;}}
function geriSayim(k){
  if(otoGec==="kapali"||k!==cur||k>=N-1||sayacTimer)return;
  var sahne=$("sahne"), kalan=5, nxt=V[k+1];
  var kutu=document.createElement("div"); kutu.className="gecis";
  var ic=document.createElement("div");
  function el(tag,cls,txt){var x=document.createElement(tag);if(cls)x.className=cls;if(txt)x.textContent=txt;return x;}
  var sure=el("p","g-sure","");
  var simdi=el("button","dugme","Şimdi geç"); simdi.type="button";
  var vazgec=el("button","dugme ikincil","Vazgeç"); vazgec.type="button";
  ic.appendChild(el("p","g-etiket","Sıradaki video"));
  ic.appendChild(el("p","g-baslik",nxt.baslik));
  ic.appendChild(sure); ic.appendChild(simdi); ic.appendChild(vazgec);
  kutu.appendChild(ic); sahne.appendChild(kutu);
  function yaz(){sure.textContent=kalan+" saniye içinde başlıyor";}
  yaz();
  simdi.addEventListener("click",function(){sayacTemizle();ac(k+1,true);});
  vazgec.addEventListener("click",function(){sayacTemizle();if(kutu.parentNode)kutu.parentNode.removeChild(kutu);});
  sayacTimer=setInterval(function(){
    kalan--;
    if(kalan<=0){sayacTemizle();ac(k+1,true);}else{yaz();}
  },1000);
  simdi.focus();
}

function oynatici(k,oto){
  var v=V[k], sahne=$("sahne");
  sahne.innerHTML="";
  if(v.tip==="video"){
    var el=document.createElement("video");
    el.controls=true; el.setAttribute("controlsList","nodownload"); el.setAttribute("playsinline","");
    el.preload="metadata"; if(oto){el.autoplay=true;} el.src=v.url;
    sahne.appendChild(el);
    el.addEventListener("loadedmetadata",function(){
      var s=st[k];
      if(oto){var pr=el.play();if(pr&&pr.catch)pr.catch(function(){});}
      if(s.p>0&&s.p<el.duration-3){try{el.currentTime=s.p;}catch(e){}}
      if(!s.d&&k===cur)halka(s.m/el.duration);
    });
    el.addEventListener("timeupdate",function(){
      if(k!==cur||!el.duration)return;
      var s=st[k]; s.p=el.currentTime;
      if(el.currentTime>s.m&&el.currentTime-s.m<5)s.m=el.currentTime; // atlamalar sayılmaz
      var oran=s.m/el.duration;
      if(Date.now()-sonKayit>5000){sonKayit=Date.now();saveState();}
      if(!s.d){halka(oran);if(oran>=C.oran)tamamla(k);}
    });
    el.addEventListener("pause",saveState);
    el.addEventListener("ended",function(){if(!st[k].d&&st[k].m/el.duration>=C.oran)tamamla(k);saveState();if(st[k].d)geriSayim(k);});
  }else{
    var f=document.createElement("iframe");
    f.src=v.url; f.title=v.baslik; f.allowFullscreen=true;
    f.setAttribute("allow","autoplay; fullscreen; picture-in-picture");
    sahne.appendChild(f);
    if(v.drive){var e=document.createElement("div");e.className="engel";sahne.appendChild(e);} // Drive'ın "yeni pencerede aç" düğmesini kapatır
  }
}

function ac(k,oto){
  if(timer){clearInterval(timer);timer=null;}
  sayacTemizle();
  saveState();
  cur=k;
  var v=V[k];
  $("baslik").textContent=v.baslik;
  var eb=$("egitmen-blok");
  if(v.egitmen){$("egitmen").textContent=v.egitmen;eb.hidden=false;}else{eb.hidden=true;}
  var ak=$("aciklama"); ak.innerHTML="";
  if(v.aciklama){var h=document.createElement("h2");h.textContent="Bu videoda";var pp=document.createElement("p");pp.textContent=v.aciklama;ak.appendChild(h);ak.appendChild(pp);}
  oynatici(k,oto);
  var dv=$("devam"); dv.hidden=true;
  if(V[k].tip!=="video"&&!st[k].d&&st[k].e>=20){
    dv.textContent="Önceki izlemenizde videonun yaklaşık "+Math.floor(st[k].e/60)+" dk "+pad(Math.round(st[k].e%60),2)+" sn'sinde kaldınız. Drive oynatıcısı konuma kendiliğinden gidemiyor; ilerleme çubuğundan bu noktaya atlayabilirsiniz.";
    dv.hidden=false;
  }
  listeCiz();
  panelGuncelle();
  if(V[k].tip!=="video"){
    timer=setInterval(function(){
      if(st[cur].d)return;
      if(document.visibilityState==="visible"){st[cur].e++;st[cur].p=st[cur].e;}
      panelGuncelle();
      if(otoGec==="hepsi"&&V[cur].tamSn>0&&st[cur].e>=V[cur].tamSn+3){
        if(!st[cur].d)tamamla(cur);
        geriSayim(cur);
        return;
      }
      if(Math.round(st[cur].e)%15===0)saveState();
    },1000);
  }
  saveState();
}

$("tamamla").addEventListener("click",function(){tamamla(cur);});
$("sonraki").addEventListener("click",function(){if(cur<N-1)ac(cur+1);});

function baslat(videolar,ayar){
  if(basladi)return;
  V=videolar||[]; N=V.length;
  if(ayar){if(ayar.oran)C.oran=ayar.oran; if(ayar.otoGec)otoGec=ayar.otoGec;}
  basladi=true;
  durumYukle();
  $("lisans").hidden=true; $("govde").hidden=false;
  if(N<2)$("govde").className="govde tek";
  if(N<1){lisansGoster("Eğitim içeriği bulunamadı","Bu eğitim için video tanımlı değil.",false);return;}
  ac(cur);
}

/* ---------- Lisans kontrolü ---------- */
function lisansGoster(baslik,mesaj,tekrar,bekle){
  $("govde").hidden=true; $("lisans").hidden=false;
  $("lisans-kutu").className="lisans-kutu "+(bekle?"bekle":"hata");
  $("lisans-baslik").textContent=baslik; $("lisans-mesaj").textContent=mesaj;
  $("lisans-tekrar").hidden=!tekrar; $("kod-form").hidden=true;
}
function hex8(n){return ("00000000"+(n>>>0).toString(16)).slice(-8);}
function yedekHash(str){ // crypto.subtle yoksa (http gibi) kullanılan basit özet
  var out="";
  for(var seed=1;seed<=4;seed++){
    var h1=0xdeadbeef^seed,h2=0x41c6ce57^seed;
    for(var q=0;q<str.length;q++){var ch=str.charCodeAt(q);h1=Math.imul(h1^ch,2654435761);h2=Math.imul(h2^ch,1597334677);}
    h1=Math.imul(h1^(h1>>>16),2246822507)^Math.imul(h2^(h2>>>13),3266489909);
    h2=Math.imul(h2^(h2>>>16),2246822507)^Math.imul(h1^(h1>>>13),3266489909);
    out+=hex8(h1)+hex8(h2);
  }
  return out;
}
function ozet(str){
  try{
    if(window.crypto&&crypto.subtle&&window.TextEncoder){
      return crypto.subtle.digest("SHA-256",new TextEncoder().encode(str)).then(function(b){
        return Array.prototype.map.call(new Uint8Array(b),function(x){return ("0"+x.toString(16)).slice(-2);}).join("");
      });
    }
  }catch(e){}
  return Promise.resolve(yedekHash(str));
}
function rastgele(){
  var a="";
  try{var u=new Uint8Array(16);crypto.getRandomValues(u);for(var q=0;q<16;q++)a+=("0"+u[q].toString(16)).slice(-2);return a;}catch(e){}
  for(var z=0;z<32;z++)a+=Math.floor(Math.random()*16).toString(16);
  return a;
}
function ogrenciKimligi(){ // Ad hiç gönderilmez; kimlik sunucuya yalnızca özet olarak gider.
  var id=inited?(get(V12?"cmi.core.student_id":"cmi.learner_id")||"").trim():"";
  if(id)return {id:id,kaynak:"lms"};
  var ad="yodea_cihaz_"+(C.anahtar||"genel"), d="";
  try{d=localStorage.getItem(ad)||"";}catch(e){}
  if(!d){d=rastgele();try{localStorage.setItem(ad,d);}catch(e){}}
  return {id:d,kaynak:"cihaz"};
}
var onbellekAd="yodea_lisans_"+(C.anahtar||"genel")+"_"+C.kursKodu;
function onbellekYaz(c){try{localStorage.setItem(onbellekAd,JSON.stringify({t:Date.now(),bitis:c.bitis,videolar:c.videolar,oran:c.oran,otoGec:c.otoGec}));}catch(e){}}
function onbellekSil(){try{localStorage.removeItem(onbellekAd);}catch(e){}}
/* Genel paket: firma, paketin çalıştığı LMS alan adından sunucuda bulunur; bulunamazsa lisans kodu istenir. */
var kodAd="yodea_kod_"+C.kursKodu, anahtarKullan=C.anahtar||"";
if(!anahtarKullan){try{anahtarKullan=localStorage.getItem(kodAd)||"";}catch(e){}}
function kodFormu(baslik,mesaj){lisansGoster(baslik,mesaj,false);$("kod-form").hidden=false;$("kod-giris").focus();}
function onbellekOku(){ // Sunucuya ulaşılamazsa son başarılı kontrol, tolerans süresi boyunca geçerli
  try{
    var o=JSON.parse(localStorage.getItem(onbellekAd)||"null");
    if(!o)return null;
    if(Date.now()-o.t>(C.tolerans||72)*3600*1000)return null;
    if(o.bitis<new Date().toISOString().slice(0,10))return null;
    return o;
  }catch(e){return null;}
}
function lisansKontrol(){
  lisansGoster("Lisans kontrol ediliyor…","Lütfen bekleyin.",false,true);
  var kim=ogrenciKimligi();
  ozet((C.anahtar||"yodea")+":"+kim.id).then(function(h){
    var ctrl=window.AbortController?new AbortController():null;
    var tm=setTimeout(function(){if(ctrl)ctrl.abort();},10000);
    return fetch(C.api.replace(/\/$/,"")+"/api/v1/dogrula",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({anahtar:anahtarKullan,kurs:C.kursKodu,ogrenci:h,kaynak:kim.kaynak}),
      signal:ctrl?ctrl.signal:undefined
    }).then(function(r){clearTimeout(tm);return r.json();});
  }).then(function(c){return {c:c};},function(){return {hata:true};}).then(function(s){
    if(s.c&&s.c.durum==="ok"){onbellekYaz(s.c);baslat(s.c.videolar,s.c);}
    else if(s.c&&s.c.durum==="tanimsiz_alan"){
      onbellekSil();
      if(s.c.kodIste)kodFormu(s.c.baslik,s.c.mesaj);
      else lisansGoster(s.c.baslik||"Eğitim henüz etkinleştirilmedi",s.c.mesaj||"",true);
    }
    else if(s.c&&s.c.durum==="gecersiz"&&!C.anahtar&&anahtarKullan){ // elle girilen kod geçersiz
      try{localStorage.removeItem(kodAd);}catch(e){}
      anahtarKullan="";
      kodFormu("Lisans kodu geçersiz","Girdiğiniz kod tanınmadı. Kodu kontrol edip tekrar deneyin.");
    }
    else if(s.c){onbellekSil();lisansGoster(s.c.baslik||"Lisans doğrulanamadı",s.c.mesaj||"",false);}
    else{
      var o=onbellekOku();
      if(o)baslat(o.videolar,o);
      else lisansGoster("Lisans doğrulanamadı","Lisans sunucusuna ulaşılamadı. Bağlantınızı kontrol edip tekrar deneyin.",true);
    }
  });
}
$("lisans-tekrar").addEventListener("click",lisansKontrol);
$("kod-form").addEventListener("submit",function(e){
  e.preventDefault();
  var k=($("kod-giris").value||"").trim();
  if(!k)return;
  anahtarKullan=k;
  try{localStorage.setItem(kodAd,k);}catch(err){}
  lisansKontrol();
});
if(C.lisans){
  $("govde").hidden=true; $("baslik").textContent=C.kurs;
  lisansKontrol();
}else{
  baslat(C.videolar);
}
})();
</script>
</body>
</html>
"""


def build_index_html(course_title, cfg, logo_name, fontface):
    logo = (f'<img src="assets/{logo_name}" alt="Yodea">' if logo_name
            else '<span class="wm" role="img" aria-label="Yodea">yodea</span>')
    page = SCO_TEMPLATE
    for key, val in {
        "__FONTFACE__": fontface,
        "__LOGO__": logo,
        "__KURS__": html.escape(course_title),
        "__CONFIG__": js_json(cfg),
    }.items():
        page = page.replace(key, val)
    return page


def build_manifest(pkg_id, course_title, scos, shared_files, surum="1.2"):
    v12 = surum != "2004"
    items, resources = [], []
    tip_attr = "adlcp:scormtype" if v12 else "adlcp:scormType"
    for n, sco in enumerate(scos, start=1):
        items.append(
            f'      <item identifier="ITEM-{n}" identifierref="RES-{n}" isvisible="true">\n'
            f'        <title>{xml_escape(sco["baslik"])}</title>\n'
            f'      </item>')
        files = "\n".join(f'      <file href="{xml_escape(f)}"/>' for f in [sco["dosya"]] + shared_files)
        resources.append(
            f'    <resource identifier="RES-{n}" type="webcontent" {tip_attr}="sco" href="{sco["dosya"]}">\n'
            f'{files}\n'
            f'    </resource>')
    if v12:
        ns = ('  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"\n'
              '  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"\n')
        sv = "1.2"
    else:
        ns = ('  xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"\n'
              '  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"\n'
              '  xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"\n'
              '  xmlns:adlnav="http://www.adlnet.org/xsd/adlnav_v1p3"\n'
              '  xmlns:imsss="http://www.imsglobal.org/xsd/imsss"\n')
        sv = "2004 4th Edition"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{pkg_id}" version="1.0"
{ns}  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>{sv}</schemaversion>
  </metadata>
  <organizations default="ORG-1">
    <organization identifier="ORG-1">
      <title>{xml_escape(course_title)}</title>
{chr(10).join(items)}
    </organization>
  </organizations>
  <resources>
{chr(10).join(resources)}
  </resources>
</manifest>
"""


def paket_uret(kurs_adi, kurs_kodu, firma_anahtar, api_adresi, surum, logo_yolu, oran=0.9, oto_gec="mp4", tolerans=72):
    """Lisanslı SCORM paketini (ZIP baytları) üretir. Videolar pakete yazılmaz."""
    logo = Path(logo_yolu)
    logo_adi = "logo" + logo.suffix.lower() if logo.exists() else None
    cfg = {"kurs": kurs_adi, "oran": oran, "surum": surum, "otoGec": oto_gec, "videolar": [], "lisans": True,
           "api": api_adresi, "anahtar": firma_anahtar, "kursKodu": kurs_kodu, "tolerans": tolerans}
    index = build_index_html(kurs_adi, cfg, logo_adi, "")
    paket_id = "YDA-" + slug(kurs_adi)[:40] + "-" + hashlib.md5((firma_anahtar + kurs_kodu).encode()).hexdigest()[:6]
    manifest = build_manifest(paket_id, kurs_adi, [{"baslik": kurs_adi, "dosya": "index.html"}],
                              [f"assets/{logo_adi}"] if logo_adi else [], surum)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("imsmanifest.xml", manifest)
        z.writestr("index.html", index)
        if logo_adi:
            z.write(logo, f"assets/{logo_adi}")
    return tampon.getvalue()
