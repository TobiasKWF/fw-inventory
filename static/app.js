const $=id=>document.getElementById(id);let scanner=null,running=false,timer;
const LOCATIONS=["HLF-T","HLF-B","TLF16/25","DLK","GWA","Lager"];
async function api(url,opts={}){const r=await fetch(url,{headers:{"Content-Type":"application/json"},...opts});const d=await r.json().catch(()=>({}));if(r.status===401){location.href="/login";throw Error("Bitte anmelden.");}if(!r.ok)throw Error(d.error||"Fehler");return d;}
function notify(s,bad=false){const e=$("toast");e.textContent=s;e.className="toast show"+(bad?" error-toast":"");clearTimeout(timer);timer=setTimeout(()=>e.className="toast",4000);}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function closePanels(){$("scanner-panel").classList.add("hidden");$("manual-panel").classList.add("hidden");$("detail-panel").classList.add("hidden");}
async function refresh(){}
async function stopScanner(){if(scanner&&running){try{await scanner.stop();}catch(e){}running=false;}if(scanner){try{await scanner.clear();}catch(e){}scanner=null;}$("reader").innerHTML="";}
async function openScanner(){closePanels();$("scanner-panel").classList.remove("hidden");if(!window.Html5Qrcode){notify("Scanner-Bibliothek nicht geladen.",true);return;}try{scanner=new Html5Qrcode("reader");await scanner.start({facingMode:"environment"},{fps:10,qrbox:{width:250,height:150}},async code=>{await stopScanner();await handleBarcode(code);});running=true;}catch(e){notify("Kamera nicht verfügbar. HTTPS verwenden oder Kennung manuell suchen.",true);}}
async function handleBarcode(code){const barcode=String(code).trim();if(!barcode)return;try{const x=await api("/api/barcode/"+encodeURIComponent(barcode));closePanels();await showItem(x.id);}catch(e){if(e.message.includes("noch nicht im Inventar erfasst"))notify("Kennung "+barcode+" ist noch nicht angelegt. Bitte den Gerätewart um Aufnahme ins Inventar bitten.",true);else notify(e.message,true);}}
async function showItem(id){try{const x=await api("/api/items/"+id);closePanels();const status=x.status;const statusLabel={verfuegbar:"Verfügbar",eingebucht:"Eingebucht",werkstatt:"Werkstatt"}[status]||status;const badge=status==="eingebucht"?"status-in":status==="werkstatt"?"status-workshop":"status-available";let action="";
if(status==="eingebucht")action='<button class="danger full" id="movement-button">Ausbuchen → Werkstatt</button>';
else if(status==="verfuegbar")action='<div class="booking-box"><label>Einbuchen nach<select id="booking-location"><option value="">Standort auswählen …</option>'+LOCATIONS.map(v=>'<option>'+esc(v)+'</option>').join("")+'</select></label><button class="primary full" id="movement-button">Einbuchen</button></div>';
else action='<p class="workshop-info">Dieses Gerät befindet sich in der Werkstatt. Eine Freigabe auf „Verfügbar“ kann ausschließlich ein Gerätewart vornehmen.</p>';
const html='<div class="panel-heading"><div><span class="eyebrow">INVENTARKENNUNG</span><h2>'+esc(x.barcode)+'</h2></div><button class="icon-button" id="detail-close">×</button></div><div class="current-status"><span>Aktueller Status'+(x.location?'<br><small class="muted">Standort: '+esc(x.location)+'</small>':'')+'</span><span class="status '+badge+'">'+statusLabel+'</span></div>'+action+'<label class="note-label">Notiz zur Bewegung (optional)<input id="movement-note" placeholder="z. B. Ausgabe an Trupp 1"></label>';
$("detail-panel").innerHTML=html;$("detail-panel").classList.remove("hidden");$("detail-close").onclick=()=>$("detail-panel").classList.add("hidden");
if(status==="eingebucht")$("movement-button").onclick=()=>saveMovement(id,"werkstatt","");
if(status==="verfuegbar")$("movement-button").onclick=()=>{const loc=$("booking-location").value;if(!loc){notify("Bitte einen Standort auswählen.",true);return;}saveMovement(id,"eingebucht",loc);};
$("detail-panel").scrollIntoView({behavior:"smooth",block:"nearest"});
}catch(e){notify(e.message,true);}}
async function saveMovement(id,action,location){try{await api("/api/items/"+id+"/movement",{method:"POST",body:JSON.stringify({action,location,note:$("movement-note")?.value||""})});notify(action==="eingebucht"?"Gerät auf "+location+" eingebucht.":"Gerät ausgebucht und auf Werkstatt gesetzt.");await refresh();await showItem(id);}catch(e){notify(e.message,true);}}
$("scan-open").onclick=openScanner;$("scan-close").onclick=async()=>{await stopScanner();$("scanner-panel").classList.add("hidden");};
$("manual-open").onclick=()=>{closePanels();$("manual-panel").classList.remove("hidden");$("barcode").focus();};$("manual-close").onclick=()=>$("manual-panel").classList.add("hidden");
$("lookup-form").onsubmit=async e=>{e.preventDefault();await handleBarcode($("barcode").value);};
window.addEventListener("beforeunload",()=>{if(running)scanner.stop();});refresh();
if("serviceWorker"in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("/static/sw.js").catch(()=>{}));