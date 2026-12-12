/* app.js — SSE streaming, history, theme, settings. Zero CDN deps. */
(function(){'use strict';
/* Storage model: theme + settings are user preferences (localStorage, survive reloads and
   are shared by tabs); chat history is per-tab (sessionStorage: survives a reload of the
   tab, never leaks into another tab - NFR-18). */
function store(k){return k==='history'?sessionStorage:localStorage;}
function lj(k,fb){try{var r=store(k).getItem('sa_'+k);return r?JSON.parse(r):fb;}catch(e){return fb;}}
function sj(k,v){try{store(k).setItem('sa_'+k,JSON.stringify(v));}catch(e){}}
var $=function(id){return document.getElementById(id);};
var el={chat:$('chat'),input:$('query-input'),sub:$('submit-btn'),sb:$('sidebar'),sbo:$('sidebar-overlay'),menu:$('menu-btn'),theme:$('theme-btn'),setBtn:$('settings-btn'),setD:$('settings-drawer'),setC:$('settings-close-btn'),setS:$('settings-save-btn'),setR:$('settings-reset-btn'),hist:$('history-list'),clear:$('clear-history-btn'),pill:$('status-pill')};
var streaming=false,aborter=null,history=[];
function sc(){el.chat.scrollTop=el.chat.scrollHeight;}
function se(s){var d=document.createElement('div');d.textContent=s;return d.innerHTML;}

function initTheme(){var saved=lj('theme',null);if(!saved){saved=window.matchMedia&&window.matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light';}applyTheme(saved);}
function applyTheme(t){document.documentElement.setAttribute('data-theme',t);sj('theme',t);}
function toggleTheme(){applyTheme((document.documentElement.getAttribute('data-theme')||'light')==='light'?'dark':'light');}
function openSB(){el.sb.classList.add('open');el.sbo.classList.add('open');}
function closeSB(){el.sb.classList.remove('open');el.sbo.classList.remove('open');}
function openSet(){el.setD.classList.add('open');loadSetUI();}
function closeSet(){el.setD.classList.remove('open');}
function loadSetUI(){var s=lj('settings',{model:'gemma4:e4b',temp:0,maxT:2048,topK:5});$('setting-model').value=s.model;$('setting-temperature').value=s.temp;$('setting-max-tokens').value=s.maxT;$('setting-top-k').value=s.topK;}
function saveSet(){sj('settings',{model:($('setting-model').value.trim()||'gemma4:e4b'),temp:(parseFloat($('setting-temperature').value)||0),maxT:(parseInt($('setting-max-tokens').value,10)||2048),topK:(parseInt($('setting-top-k').value,10)||5)});closeSet();}
function resetSet(){$('setting-model').value='gemma4:e4b';$('setting-temperature').value='0';$('setting-max-tokens').value='2048';$('setting-top-k').value='5';}
function showPill(t){el.pill.innerHTML='<span class="spinner"></span> '+se(t);el.pill.classList.remove('hidden');}
function hidePill(){el.pill.classList.add('hidden');}

function addUserMsg(t){var d=document.createElement('div');d.className='chat-message';var b=document.createElement('div');b.className='chat-bubble user';b.textContent=t;d.appendChild(b);el.chat.appendChild(d);sc();}
function addAsstMsg(){var w=document.createElement('div');w.className='chat-message';var b=document.createElement('div');b.className='chat-bubble assistant streaming';b.textContent='';w.appendChild(b);el.chat.appendChild(w);sc();return b;}
function appendToken(b,t){b.textContent+=t;sc();}
function finalize(b){b.classList.remove('streaming');}
function showNote(t){var d=document.createElement('div');d.className='chat-message note-message';d.textContent=t;el.chat.appendChild(d);sc();}
function showCits(c){if(!c||!c.length)return;var s=document.createElement('div');s.className='citations-section';c.forEach(function(x){var a=document.createElement('a');a.className='citation-card';a.href=x.url;a.target='_blank';a.rel='noopener noreferrer';a.innerHTML='<span class="citation-title">'+se(x.title||'Source')+'</span><span class="citation-snippet">'+se(x.snippet||x.url)+'</span><span class="citation-url">'+se(x.url)+'</span>';s.appendChild(a);});el.chat.appendChild(s);sc();}
function showErr(t){var d=document.createElement('div');d.className='chat-message error-message';d.textContent=t;el.chat.appendChild(d);sc();}

/* History */
function loadHist(){history=lj('history',[]);renderHist();}
function saveHist(){sj('history',history.slice(-50));}
function addHist(q,a,c){history.push({query:q,answer:a,citations:c,timestamp:new Date().toISOString()});saveHist();renderHist();}
function renderHist(){el.hist.innerHTML='';var items=history.slice();items.reverse();items.forEach(function(item){var btn=document.createElement('button');btn.className='history-item';btn.innerHTML='<span class="history-text">'+se(item.query)+'</span><span class="history-time">'+new Date(item.timestamp).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})+'</span>';btn.addEventListener('click',function(){restoreItem(item);});el.hist.appendChild(btn);});}
function restoreItem(item){if(!item)return;el.chat.innerHTML='';addUserMsg(item.query);var b=addAsstMsg();b.textContent=item.answer;finalize(b);if(item.citations&&item.citations.length)showCits(item.citations);el.input.value=item.query;el.input.dispatchEvent(new Event('input'));closeSB();}
function clearHist(){history=[];saveHist();renderHist();}
function autoResize(){el.input.style.height='auto';el.input.style.height=Math.min(el.input.scrollHeight,160)+'px';}
/* SSE streaming */
async function submitQuery(query){
  if(!query||streaming)return;
  streaming=true;el.sub.disabled=true;el.input.disabled=true;
  var w=el.chat.querySelector('.welcome-message');if(w)w.remove();
  addUserMsg(query);showPill('Detecting intent...');
  var b=addAsstMsg();var full='';
  try{
    aborter=new AbortController();
    var s=lj('settings',{model:'gemma4:e4b',temp:0,maxT:2048,topK:5});
    var turns=[];history.slice(-3).forEach(function(h){turns.push({role:'user',content:h.query});turns.push({role:'assistant',content:String(h.answer||'').slice(0,600)});});
    /* POST body (not a URL) so queries never end up in access logs or browser history. */
    var resp=await fetch('/stream',{method:'POST',headers:{'Content-Type':'application/json'},signal:aborter.signal,body:JSON.stringify({query:query,model:s.model,temp:s.temp||0,maxT:s.maxT||2048,topK:s.topK||5,history:turns})});
    if(!resp.ok)throw new Error('HTTP '+resp.status);
    var reader=resp.body.getReader(),dec=new TextDecoder(),buf='';
    while(true){
      var{done,value}=await reader.read();if(done)break;
      buf+=dec.decode(value,{stream:true});
      var lines=buf.split('\n');buf=lines.pop()||'';
      for(var li=0;li<lines.length;li++){
        var line=lines[li];if(!line.startsWith('data: '))continue;
        var p=line.slice(6).trim();if(p==='[DONE]')continue;
        try{
          var d=JSON.parse(p);
          if(d.token){full+=d.token;appendToken(b,d.token);}
          if(d.stage)showPill(d.stage);
          if(d.done){finalize(b);if(d.citations&&d.citations.length)showCits(d.citations);if(d.search_error)showNote('Web search was unavailable ('+d.search_error+'). This answer comes from the model\'s own knowledge and may be out of date.');hidePill();}
          if(d.error){finalize(b);showErr(d.error);hidePill();}
        }catch(e){}
      }
    }
    var ce=b.parentElement.nextElementSibling,cdq=[];
    if(ce&&ce.classList.contains('citations-section')){ce.querySelectorAll('.citation-card').forEach(function(cd){cdq.push({title:(cd.querySelector('.citation-title')||{}).textContent||'',url:(cd.querySelector('.citation-url')||{}).textContent||'',snippet:(cd.querySelector('.citation-snippet')||{}).textContent||''});});}
    addHist(query,full,cdq);
  }catch(err){
    if(err.name!=='AbortError'){console.error('Stream:',err);finalize(b);showErr('Connection error: '+err.message);}
  }finally{
    streaming=false;aborter=null;el.sub.disabled=false;el.input.disabled=false;el.input.focus();hidePill();
  }
}
function cancelStream(){if(aborter){aborter.abort();aborter=null;}}
/* Handlers */
function handleSubmit(){var q=el.input.value.trim();if(!q||streaming){if(streaming)cancelStream();return;}el.input.value='';el.input.dispatchEvent(new Event('input'));submitQuery(q);}
function handleKey(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();handleSubmit();}setTimeout(autoResize,0);}

/* Init */
function init(){
  initTheme();loadHist();
  el.sub.addEventListener('click',handleSubmit);
  el.input.addEventListener('keydown',handleKey);
  el.input.addEventListener('input',autoResize);
  el.menu.addEventListener('click',function(){if(el.sb.classList.contains('open'))closeSB();else openSB();});
  el.sbo.addEventListener('click',closeSB);
  el.theme.addEventListener('click',toggleTheme);
  el.setBtn.addEventListener('click',openSet);
  el.setC.addEventListener('click',closeSet);
  el.setS.addEventListener('click',saveSet);
  el.setR.addEventListener('click',resetSet);
  el.clear.addEventListener('click',function(){if(confirm('Clear history?'))clearHist();});
  document.addEventListener('keydown',function(e){if(e.key==='Escape'){if(el.setD.classList.contains('open'))closeSet();else if(el.sb.classList.contains('open'))closeSB();}});
  el.input.focus();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();