const $=id=>document.getElementById(id),icons={tape:'<rect x="2" y="5" width="20" height="14" rx="3"/><circle cx="8" cy="11" r="2"/><circle cx="16" cy="11" r="2"/><path d="M6 19l2-3h8l2 3"/>',left:'<path d="m15 6-6 6 6 6"/>',right:'<path d="m9 6 6 6-6 6"/>',x:'<path d="M6 6l12 12M18 6 6 18"/>',info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.5"/>',list:'<path d="M9 6h12M9 12h12M9 18h12M3 6h1m-1 6h1m-1 6h1"/>',send:'<path d="M12 20V4m-7 7 7-7 7 7"/>',chat:'<path d="M20 14a3 3 0 0 1-3 3H9l-5 4V6a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3z"/>',check:'<path d="m5 12 4 4L19 6"/>',back:'<path d="M19 12H5m6-6-6 6 6 6"/>',agent:'<path d="m8 7-5 5 5 5m8-10 5 5-5 5m-2-9-4 12"/>'};
const ic=k=>'<svg viewBox="0 0 24 24" aria-hidden="true">'+icons[k]+'</svg>';
'use strict';
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const states={open:'В очереди',claimed:'В работе',submitted:'Проверка',verified:'Готово',pending:'Нужен я'};
const actions={create:'Создана',edit:'Изменена',claim:'Взята в работу',submit:'Сдана',verify:'Проверка',decide:'Решение'};
const fmt=t=>new Date(t).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const state=c=>c.pending?'pending':c.state;
const badge=c=>'<span class="badge '+(c.pending?'gold':c.state==='verified'?'green':'small')+'">'+esc(states[state(c)])+'</span>';
const options=(values,current)=>values.map(([k,v])=>'<option value="'+esc(k)+'" '+(k===current?'selected':'')+'>'+esc(v)+'</option>').join('');
const short=c=>esc(c.project)+' · '+esc(c.id.slice(0,8));
let catalog={},creating=false,cards=[],scope='',tab='',actor='',q='',current=null,seq=0,pos=0,choice=0,busy=false,answer='',reply=false;
const hash=()=>new URLSearchParams(location.hash.slice(1));
async function request(op,args={}){
 const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Frello':'panel'},body:JSON.stringify({op,...args}),signal:AbortSignal.timeout(35000)});
 if(!r.ok)throw Error(r.status===409?'Кассета изменилась или ответ не принят. Обнови её перед повтором.':'Нет доступа к Frello. Проверь подключение и нажми ↻.');
 return r.json();
}
function error(e){$('msg').textContent=e.message||'Не удалось получить данные';}
function projects(){
 const names=new Set([...Object.keys(catalog),...cards.map(c=>c.project)]);if(scope)names.add(scope);
 $('scope').innerHTML=options([['','Все проекты'],...[...names].sort().map(p=>[p,catalog[p]||p])],scope);
}
function createForm(){
 creating=true;seq++;current=null;$('msg').textContent='';
 $('body').innerHTML='<h2>Новая кассета</h2><form id="create"><label>Проект<select required name="project">'+options([['','Выберите проект'],...Object.entries(catalog)],scope)+'</select></label><label>Связанный тред<select name="thread"></select></label><label>Название<input name="title" required maxlength="160" placeholder="Что сделать?"></label><label>Результат для человека<textarea name="human" maxlength="1000" placeholder="Что должно измениться?"></textarea></label><label>Критерии приёмки<textarea name="acceptance" maxlength="1000" placeholder="Как проверить результат?"></textarea></label><label>Инструкции агенту<textarea name="agent" maxlength="1000"></textarea></label></form>';
 $('foot').innerHTML='<button data-act="back">Отмена</button><button class="primary" type="submit" form="create">Создать</button>';
 const f=$('create'),{project,thread}=f.elements;
 async function load(){
  const key=project.value;thread.innerHTML=options([['','Без привязки']],'');
  if(!key)return;
  try {const ts=await request('threads',{project:key});
  if(project.value===key)thread.innerHTML=options([['','Без привязки'],...ts.map(t=>[t.id,t.title])],hash().get('thread')||'')}
  catch(e){error(e)}
 }
 project.onchange=load;load();f.elements.title.focus();
 f.onsubmit=async ev=>{
  ev.preventDefault();if(busy)return;
  const data=Object.fromEntries(new FormData(f));data.title=data.title.trim();
  if(!data.title){f.elements.title.focus();return}
  busy=true;$('scope').disabled=true;
  try{const c=await request('create',data);scope=c.project;tab=actor=q='';cards.unshift(c);projects();show(c);$('msg').textContent='Кассета создана и добавлена в очередь.'}
  catch(e){error(e)}finally{busy=false;$('scope').disabled=false}
 };
}
function list(){
 creating=false;
 const selected=cards.filter(c=>!scope||c.project===scope);
 const names=[...new Set(selected.map(c=>c.actor).filter(Boolean))].sort();
 if(!names.includes(actor)&&actor!=='-')actor='';
 const a=selected.filter(c=>!actor||(actor==='-'?!c.actor:c.actor===actor));
 const tabs=[['','Все'],['pending','Нужен я'],...Object.entries(states).filter(([k])=>k!=='pending')];
 $('body').innerHTML='<div class="tabs">'+tabs.map(([k,v])=>'<button data-tab="'+k+'" class="'+(k===tab?'active':'')+'">'+v+' '+a.filter(c=>!k||state(c)===k).length+'</button>').join('')+'</div><div class="flex" id="filters"><input id="query" aria-label="Поиск" placeholder="Поиск…" value="'+esc(q)+'"><select id="actor" aria-label="Исполнитель">'+options([['','Все исполнители'],['-','Не назначен'],...names.map(n=>[n,n])],actor)+'</select></div><div id="items"></div>';
 $('foot').innerHTML='';
 function rows(){
 const items=a.filter(c=>(!tab||state(c)===tab)&&[c.id,c.title,c.project,c.human,c.question,c.actor].join(' ').toLowerCase().includes(q.toLowerCase()));
 $('items').innerHTML=items.map(c=>'<button class="item" data-id="'+esc(c.id)+'"><div class="flex between"><span class="code">'+short(c)+'</span>'+badge(c)+'</div><b>'+esc(c.title)+'</b><p>'+esc(c.human||c.question||c.acceptance)+'</p><div class="mini">'+esc(c.actor||'Не назначен')+' · '+fmt(c.updated_at)+'</div></button>').join('')||'<div class="empty">Кассет по этому фильтру нет.<br><button class="link" id="all">Показать все проекты</button></div>';
 }
 $('query').oninput=e=>{q=e.target.value;rows()};$('actor').onchange=e=>{actor=e.target.value;list()};rows();
}
function fold(icon,name,content){
 return content?'<details><summary><span class="flex">'+ic(icon)+esc(name)+'</span>'+ic('right')+'</summary><div class="extra">'+content+'</div></details>':'';
}
function snapshot(c,i){
 let d={id:c.id,project:c.project,state:'open'};
 for(const event of c.history.slice(0,i+1)){
 const a=event.arguments;
 Object.assign(d,a);
 if(a.question){d.pending=true;d.decision=null;d.recommendation=a.recommendation||''}
 if(event.action==='cassette_decide'){d.pending=false;d.decision={answer:a.reply||a.choice,question:d.question}}
 if(event.action==='cassette_claim'){d.actor=event.actor;d.state='claimed'}
 if(event.action==='cassette_submit')d.state='submitted';
 if(event.action==='cassette_verify'){d.state=a.pass?'verified':'open';d.verifier=event.actor;if(!a.pass)d.actor=null}
 }
 return d;
}
function draw(){
 const h=current.history,e=h[pos],old=pos!==h.length-1,c=old?snapshot(current,pos):current;
 const deciding=c.pending&&!old;
 const question=c.pending?'<section class="decision"><h3 class="gold">Решить</h3><div class="label">'+esc(c.question)+'</div>'+c.options.map((o,i)=>'<button class="choice" data-choice="'+i+'" aria-pressed="'+(i===choice&&!reply)+'" '+(old?'disabled':'')+'><span class="radio"></span>'+esc(o)+'</button>').join('')+(c.recommendation?'<p class="small">Рекомендация · '+esc(c.recommendation)+'</p>':'')+(reply?'<textarea id="answer" maxlength="4096" placeholder="Свой ответ" aria-label="Свой ответ">'+esc(answer)+'</textarea>':'')+'</section>':'';
 const details=[c.info,c.actor&&'Исполнитель · '+c.actor,c.verifier&&'Проверил · '+c.verifier,c.verdict,c.evidence].filter(Boolean).map(esc).join('\n\n');
 const plan=(c.plan||[]).map((s,i)=>esc((i+1)+'. '+s)).join('\n');
 const targets=old?[]:(current.linked||[]);
 const ready=targets.filter(t=>t.ready);
 const selectedRoute=old||reply?'':(current.resumeChoice??(targets.length===1&&ready.length===1&&!ready[0].settled?ready[0].id:''));
 const route=deciding&&!reply?'<label class="route">После решения<select id="resume">'+options([['','Только записать решение'],...ready.map(t=>[t.id,(t.settled?'Возобновить завершённый тред · ':'Продолжить · ')+t.title])],selectedRoute)+'</select></label>'+(targets.length&&!ready.length?'<p class="mini">Тред занят или закрыт. Автозапуск недоступен.</p>':''):'';
 const jump=targets.map(t=>'<a class="thread" href="'+esc(t.link)+'" target="_blank" rel="noopener noreferrer">↗ '+esc(t.title)+'</a>').join('');
 const links=jump?'':(c.threads||[]).map(t=>/^t3-thread:\/\/v2\/[\w%:/.-]+$/.test(t)?'<a href="'+esc(t)+'">Открыть тред</a>':esc(t)).join('\n');
 $('body').innerHTML='<div class="flex between crumb"><button data-act="back">'+ic('back')+'<span class="code">'+short(c)+'</span></button>'+badge(c)+'</div><h2>'+esc(c.title)+'</h2><div class="flex between"><strong>Главное</strong><div class="flex small"><button data-act="prev" aria-label="Назад" '+(pos?'':'disabled')+'>'+ic('left')+'</button>Шаг '+(pos+1)+' из '+h.length+'<button data-act="next" aria-label="Вперёд" '+(old?'':'disabled')+'>'+ic('right')+'</button></div></div><p>'+esc(c.human||c.acceptance||c.title)+'</p><div class="mini">'+fmt(e.at)+' · '+esc(actions[e.action.slice(9)])+' · '+esc(e.actor)+'</div>'+jump+question+route+
 (c.decision?'<section class="decision"><h3>Решение</h3>'+esc(c.decision.question)+'<p class="green">'+esc(c.decision.answer)+'</p></section>':'')+
 fold('info','К сведению',details)+fold('list','Очередь и план',plan)+fold('agent','Для агента',[esc(c.agent),c.acceptance?'Приёмка · '+esc(c.acceptance):'',links].filter(Boolean).join('\n\n'))+
 (deciding?'<div class="mini">«Действуй» продолжит работу в выбранном треде. Свой ответ только записывается.</div>':'');
 if($('resume'))$('resume').onchange=e=>current.resumeChoice=e.target.value;
 if($('answer'))$('answer').oninput=e=>answer=e.target.value;
 $('foot').innerHTML=old?'<button data-act="last">К текущему шагу</button>':deciding?'<button data-act="reply">'+ic('chat')+(reply?'К вариантам':'Ответить')+'</button><button class="primary" data-act="save">'+ic('check')+(reply?'Записать':'Действуй')+'</button>':'<button data-act="back">К списку</button><button data-act="copy">Копировать ID</button>';
}
function show(c){creating=false;current=c;pos=c.history.length-1;choice=0;reply=false;answer='';draw()}
async function refresh(route=false){
 if(busy)return;
 const token=++seq;$('msg').textContent='Обновляю…';
 try{
 const data=await request('list');if(token!==seq)return;
 catalog=data.projects||{};cards=data.items.sort((a,b)=>Number(!!b.pending)-Number(!!a.pending)||b.updated_at.localeCompare(a.updated_at));
 if(route){scope=hash().get('project')??(location.hash==='#all'?'':data.project);tab=actor=q='';current=null}
 projects();
 const tid=hash().get('thread');
 const match=tid&&cards.find(c=>(!scope||scope===c.project)&&c.threads?.some(t=>t===tid||t.endsWith('/'+encodeURIComponent(tid))||t.endsWith('/'+tid)));
 const id=route?(hash().get('id')||match?.id):current?.id;
 if(id){const c=await request('get',{id});if(token!==seq)return;show(c)}else list();
 $('msg').textContent='';
 }catch(e){if(token===seq)error(e)}
}
function back(){seq++;current=null;$('msg').textContent='';list();window.scrollTo(0,0)}
$('home').onclick=()=>{if(!busy)back()};$('refresh').onclick=()=>refresh();
$('scope').onchange=e=>{scope=e.target.value;tab=q=actor='';back()};
window.onhashchange=()=>refresh(true);
document.addEventListener('click',async ev=>{
 const b=ev.target.closest('button');if(!b||busy)return;
 const d=b.dataset;
 try{
 if(b.id==='new'){createForm();return}
 if(d.id){const token=++seq;const c=await request('get',{id:d.id});if(token===seq){show(c);window.scrollTo(0,0)}return}
 if(b.id==='all'){scope=tab=q=actor='';projects();back();return}
 if(d.tab!==undefined){tab=d.tab;list();return}
 if(d.choice!==undefined){choice=+d.choice;reply=false;draw();return}
 switch(d.act){
 case 'back':back();break;
 case 'prev':case 'next':case 'last':pos=d.act==='last'?current.history.length-1:pos+(d.act==='prev'?-1:1);draw();break;
 case 'reply':reply=!reply;draw();$('answer')?.focus();break;
 case 'copy':await navigator.clipboard.writeText(current.id);$('msg').textContent='ID скопирован';break;
 case 'save':{
 if(reply&&!answer.trim()){ $('answer').focus();return }
 if(reply&&new TextEncoder().encode(answer.trim()).length>4096)throw Error('Сократи ответ до 4096 байт.');
 busy=true;seq++;$('scope').disabled=true;b.disabled=true;
 try{
 const c=await request('decide',{id:current.id,revision:current.revision,resume:reply?'':$('resume').value,...(reply?{reply:answer.trim()}:{choice:current.options[choice]})});
 c.linked=current.linked;cards=cards.map(x=>x.id===c.id?c:x);show(c);$('msg').textContent=({sent:'Решение записано. Продолжение отправлено в T3.',busy:'Решение записано. Тред занят, продолжение не отправлено.',unknown:'Решение записано. Проверь тред перед повтором, отправка не подтверждена.'})[c.dispatch]||'Решение записано. Кассета в очереди.';
 }finally{busy=false;$('scope').disabled=false;b.disabled=false}
 }}
 }catch(e){error(e)}
});
$('home').insertAdjacentHTML('afterbegin',ic('tape'));
refresh(true);
setInterval(()=>{if(!document.hidden&&!creating&&!current&&!busy&&!$('query')?.matches(':focus')&&!$('actor')?.matches(':focus')&&!$('scope').matches(':focus'))refresh()},60000);
