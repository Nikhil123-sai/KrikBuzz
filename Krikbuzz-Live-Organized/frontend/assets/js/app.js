const $=id=>document.getElementById(id);
const make=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el;};
const load=(key,fallback)=>{try{return JSON.parse(localStorage.getItem(key))??fallback;}catch{return fallback;}};
const save=(key,value)=>{try{localStorage.setItem(key,JSON.stringify(value));}catch{}};
const cache=load('krikbuzz-match',null);
let catchupUntil=0, maxOvers=cache?.maxOvers||6, epoch=cache?.epoch||null, features={}, pushEnabled=false, connecting=false;
let state=cache?.state||null, nextPrediction=cache?.nextPrediction||null, lastSeq=cache?.lastSeq||0;
let balls=cache?.balls||[], summaries=cache?.summaries||[], messages=[], board=[], myPredictions=[];
let session=load('krikbuzz-session',null), selectedBucket=null, socket, retry=1000, retryTimer, started=false, connected=false, authMode='login';
const currentWindow=()=>nextPrediction?nextPrediction.innings+':'+nextPrediction.over:'';
const formatTime=timestamp=>new Date(timestamp*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
async function api(path,body){
  const headers={};if(body!==undefined)headers['Content-Type']='application/json';if(session?.token)headers.Authorization='Bearer '+session.token;
  const response=await fetch('/api'+path,{method:body===undefined?'GET':'POST',headers,signal:AbortSignal.timeout(8000),body:body===undefined?undefined:JSON.stringify(body)});
  const data=await response.json();if(!response.ok){if(response.status===401&&session&&path!=='/auth/login'){session=null;save('krikbuzz-session',null);renderAccount();}
    throw new Error(typeof data.detail==='string'?data.detail:(data.detail?.[0]?.msg||'Request failed. Please retry.'));}
  return data;
}
function setStatus(id,text,error=false){const el=$(id);el.textContent=text;el.classList.toggle('error',error);el.classList.toggle('success',!error&&!!text);}
function connection(text,mode){
  $('score-status').textContent=mode==='online'?'LIVE':mode==='offline'?'OFFLINE':'SYNCING';
  document.body.classList.toggle('disconnected',mode!=='online');
  $('connection').className='connection '+mode;$('connection').replaceChildren(make('i'),document.createTextNode(' '+text));}
function chip(ball){return make('span','chip '+(ball.wicket?'wicket':ball.result==='4'||ball.result==='6'?'boundary':!ball.legal?'extra':''),ball.result);}
function updateWindow(window){
  const prev=currentWindow();if(window)nextPrediction=window;
  if(prev!==currentWindow()){selectedBucket=null;setStatus('prediction-message','Correct: +10 pts · Adjacent: +3 pts');}
}
function renderScore(){
  if(!state)return;
  $('format').textContent=maxOvers+'-OVER DEMO';
  const left=Math.max(0,maxOvers*6-state.legal_balls);
  $('match-context').textContent=state.result || (state.ended?'Innings complete · Target '+(state.runs+1):
    state.target?'Delhi need '+(state.target-state.runs)+' runs from '+left+' legal balls':
    state.striker+' on strike · '+state.non_striker+' at the other end');
  $('score').replaceChildren(document.createTextNode(state.runs),make('span','', '/'+state.wickets));
  $('batting-team').textContent=state.team+' batting';$('overs').textContent=state.overs+' overs';
  $('rate').textContent=Number(state.run_rate).toFixed(2);$('innings-tag').textContent='Innings '+state.innings;
  $('target-label').textContent=state.target?'Target':'Wickets';$('target').textContent=state.target??state.wickets;
  $('updated').textContent=lastSeq?'Delivery #'+lastSeq+(state.ended?' · Innings complete':''):'Waiting for first delivery';
  $('recent-balls').replaceChildren(...balls.filter(b=>b.innings===state.innings).slice(-6).map(chip));
  $('scorecard-label').textContent=state.team+' · '+state.overs+' overs';
  const rows=Object.entries(state.batters).map(([name,b])=>{
    const row=make('tr');const strike=name===state.striker&&!state.ended?' *':'';
    for(const value of [name+strike+(b.out?' (out)':''),b.runs,b.balls,b.balls?(b.runs/b.balls*100).toFixed(1):'—'])row.append(make('td','',value));return row;
  });$('batters').replaceChildren(...rows);
}
function renderFeed(){
  const nodes=[];
  for(const ball of [...balls].reverse().slice(0,45)){
    if(ball.over_complete||ball.state.ended){
      nodes.push(make('div','over-divider',(ball.state.ended?'Innings complete':'End of over '+ball.over)+' · '+ball.state.runs+'/'+ball.state.wickets+' · '+ball.over_runs+' runs in over'));
    }
    const row=make('article','delivery'), over=make('div','over',ball.legal?ball.state.overs:'Extra'), body=make('div');
    body.append(make('p','commentary',ball.commentary),make('p','detail','Innings '+ball.innings+' · '+ball.state.team+' '+ball.state.runs+'/'+ball.state.wickets+' · #'+ball.seq+(ball.commentary_source==='llm'?' · AI':'')));
    row.append(over,chip(ball),body);nodes.push(row);
  }
  $('feed').replaceChildren(...(nodes.length?nodes:[make('p','empty','Waiting for the simulator to bowl…')]));
}
function renderSummaries(){
  $('summaries').replaceChildren(...(summaries.length?summaries.map(summary=>{
    const item=make('div','summary-item'),list=make('ul');
    summary.highlights.forEach(line=>list.append(make('li','',line)));
    item.append(make('strong','', 'Innings '+summary.innings+(summary.source==='llm'?' · AI highlights':'')),list);return item;
  }):[make('p','empty','Highlights appear at the end of an innings.')]));
}
function renderPrediction(){
  $('prediction-window').textContent=nextPrediction?'Innings '+nextPrediction.innings+' · Over '+nextPrediction.over+' · Open until first delivery':'Waiting for the next over';
  const existing=myPredictions.find(p=>nextPrediction&&p.innings===nextPrediction.innings&&p.over===nextPrediction.over);
  document.querySelectorAll('[data-bucket]').forEach(btn=>{btn.classList.toggle('chosen',btn.dataset.bucket===(existing?.bucket||selectedBucket));btn.setAttribute('aria-pressed',String(btn.classList.contains('chosen')));btn.disabled=!!existing||!nextPrediction||!connected;});
  $('predict-btn').textContent=!session?'Sign in to predict':existing?'Prediction locked':'Submit prediction';
  $('predict-btn').disabled=!!existing||!!session&&(!selectedBucket||!connected||!nextPrediction);
  const items=myPredictions.slice(0,3).map(p=>make('div','', 'I'+p.innings+' · O'+p.over+' · '+p.bucket+' runs · '+(p.voided?'void':p.points===null?'pending':'+'+p.points+' pts')));
  $('my-predictions').replaceChildren(...items);
}
function renderBoard(){
  $('leaderboard').replaceChildren(...(board.length?board.slice(0,8).map((fan,i)=>{
    const row=make('div','rank');row.append(make('span','rank-index','#'+(i+1)),make('span','avatar',fan.name[0].toUpperCase()),make('span','',fan.name),make('strong','',fan.points+' pts'));return row;
  }):[make('p','empty','No predictions yet. Be the first!')]));
}
function mergeMessages(incoming){
  const map=new Map(messages.map(m=>[m.id,m]));incoming.forEach(m=>map.set(m.id,m));messages=[...map.values()].sort((a,b)=>a.id-b.id).slice(-100);
  const nodes=messages.map(m=>{const row=make('div','chat-entry'),body=make('div');
    body.append(make('strong','',m.name),make('time','',formatTime(m.created)),make('p','',m.text));row.append(make('span','avatar',m.name[0].toUpperCase()),body);return row;});
  const chat=$('chat'),atBottom=chat.scrollHeight-chat.scrollTop-chat.clientHeight<60;
  chat.replaceChildren(...(nodes.length?nodes:[make('p','empty','Start the conversation.')]));
  if(atBottom||incoming.length===100)chat.scrollTop=chat.scrollHeight;
}
function renderAccount(){
  $('account-btn').textContent=session?'Sign out':'Sign in';
  $('account-btn').title=session?'Signed in as '+session.user.name:'Sign in';
  if(!session)myPredictions=[];
  renderPrediction();
}
function persist(){save('krikbuzz-match',{maxOvers,epoch,state,nextPrediction,lastSeq,balls:balls.slice(-60),summaries});}
async function refreshPredictions(){
  if(!session)return;
  try{const result=await api('/matches/demo/predictions');myPredictions=result.predictions;renderPrediction();}catch{}
}
async function refreshSide(){
  try{const [leaders,chat]=await Promise.all([api('/matches/demo/leaderboard'),api('/matches/demo/chat')]);board=leaders.leaderboard;renderBoard();mergeMessages(chat.messages);}catch{}
  refreshPredictions();
}
function onEvent(event){
  if(event.type==='ball'){
    if(event.seq<=lastSeq)return;
    if(event.seq!==lastSeq+1){socket.close();return;} // Reconnect and replay from last committed sequence.
    lastSeq=event.seq;state=event.state;balls.push(event);balls=balls.slice(-80);
    if(event.next_prediction)updateWindow(event.next_prediction);
    if(lastSeq<catchupUntil)return;
    if(lastSeq===catchupUntil){connected=true;connection('Live','online');refreshPredictions();}
    renderScore();renderFeed();renderPrediction();persist();
    if(event.seq>catchupUntil&&event.wicket&&!pushEnabled&&NotificationSupported()&&Notification.permission==='granted'&&document.hidden){
      navigator.serviceWorker?.ready.then(reg=>reg.showNotification('Wicket! '+event.state.team,{body:event.commentary,tag:'krikbuzz-'+event.seq,icon:'/assets/icons/icon.svg'})).catch(()=>{});
    }
    if(event.over_complete||event.state.ended)refreshPredictions();
  }else if(event.type==='commentary'){
    const ball=balls.find(b=>b.seq===event.seq);if(ball){ball.commentary=event.commentary;ball.commentary_source=event.source;if(event.source==='llm')$('ai-state').textContent='AI provider connected';renderFeed();persist();}
  }else if(event.type==='leaderboard'){board=event.leaderboard;renderBoard();refreshPredictions();}
  else if(event.type==='chat')mergeMessages([event.message]);
  else if(event.type==='summaries'){summaries=event.summaries;renderSummaries();persist();}
}
async function refreshFeatures(){
  try{
    features=await api('/features');
    $('connection').title=features.simulation_mode==='connected-fans'?'Cloud demo runs while fans are connected; reconnects replay stored deliveries.':'Continuous simulator';
    $('ai-state').textContent=features.ai_configured?(features.ai_status==='ready'?'AI provider connected':features.ai_status==='unavailable'?'AI unavailable · verified fallback':'AI configured · checking provider'):'Verified match-data mode · no AI key configured';
  }catch{$('ai-state').textContent='Offline · cached scorecard';}
}
async function connect(){
  if(connecting||socket&&[WebSocket.OPEN,WebSocket.CONNECTING].includes(socket.readyState))return;
  if(!navigator.onLine){connection('Offline · cached','offline');return;}
  connecting=true;clearTimeout(retryTimer);connection('Connecting','');
  // Check database identity before resuming; a rebuilt service might start at seq 1.
  try{
    const match=await api('/matches/demo');
    catchupUntil=match.last_seq;maxOvers=match.max_overs||6;
    const reset=epoch!==match.epoch||lastSeq>match.last_seq;
    if(reset){
      epoch=match.epoch;lastSeq=Math.max(0,match.last_seq-60);balls=[];
      state=match.state;updateWindow(match.next_prediction);
    }else if(lastSeq===match.last_seq){
      state=match.state;updateWindow(match.next_prediction);
    }
    summaries=match.summaries;renderScore();renderSummaries();renderFeed();persist();
  }catch{connection('Offline · cached','offline');}
  const protocol=location.protocol==='https:'?'wss:':'ws:';
  socket=new WebSocket(protocol+'//'+location.host+'/ws?matchId=demo&since='+lastSeq);
  connecting=false;
  socket.addEventListener('open',()=>{connected=lastSeq>=catchupUntil;connection(connected?'Live':'Catching up',connected?'online':'');retry=1000;renderPrediction();refreshSide();refreshFeatures();});
  socket.addEventListener('message',e=>{try{onEvent(JSON.parse(e.data));}catch(err){console.warn('Could not apply event',err);socket.close();}});
  socket.addEventListener('close',()=>{connected=false;connection('Reconnecting','offline');renderPrediction();retryTimer=setTimeout(connect,retry);retry=Math.min(retry*2,10000);});
  socket.addEventListener('error',()=>socket.close());
}
async function start(){
  if(started)return;started=true;
  renderScore();renderFeed();renderSummaries();renderAccount();
  connect();
}
function openAuth(){
  $('auth-error').textContent='';$('auth-dialog').showModal();$('auth-email').focus();
}
$('account-btn').addEventListener('click',()=>{if(session){session=null;save('krikbuzz-session',null);renderAccount();}else openAuth();});
$('close-auth').onclick=()=>$('auth-dialog').close();
$('auth-toggle').onclick=()=>{
  authMode=authMode==='login'?'signup':'login';const sign=authMode==='signup';
  $('auth-title').textContent=sign?'Join the match':'Welcome back';$('auth-submit').textContent=sign?'Create account':'Sign in';
  $('auth-toggle').textContent=sign?'Already a fan? Sign in':'New here? Create an account';
  $('name-label').hidden=!sign;$('auth-name').required=sign;$('auth-password').minLength=sign?8:1;$('auth-password').autocomplete=sign?'new-password':'current-password';
};
$('auth-form').addEventListener('submit',async e=>{
  e.preventDefault();$('auth-submit').disabled=true;
  try{const body={email:$('auth-email').value,password:$('auth-password').value};if(authMode==='signup')body.name=$('auth-name').value;
    session=await api('/auth/'+authMode,body);save('krikbuzz-session',session);$('auth-dialog').close();$('auth-password').value='';renderAccount();refreshPredictions();
  }catch(err){setStatus('auth-error',err.message,true);}finally{$('auth-submit').disabled=false;}
});
document.querySelectorAll('[data-tab]').forEach(btn=>btn.onclick=()=>{
  document.querySelectorAll('[data-tab]').forEach(other=>{const active=other===btn;other.classList.toggle('selected',active);other.setAttribute('aria-selected',String(active));other.tabIndex=active?0:-1;$(other.dataset.tab+'-panel').hidden=!active;});
});
document.querySelector('[role="tablist"]').addEventListener('keydown',e=>{
  const tabs=[...document.querySelectorAll('[data-tab]')],i=tabs.indexOf(document.activeElement);
  if(i<0)return;
  let next;if(e.key==='ArrowRight')next=(i+1)%tabs.length;else if(e.key==='ArrowLeft')next=(i+tabs.length-1)%tabs.length;else if(e.key==='Home')next=0;else if(e.key==='End')next=tabs.length-1;else return;
  e.preventDefault();tabs[next].click();tabs[next].focus();
});
document.querySelectorAll('[data-bucket]').forEach(btn=>btn.onclick=()=>{selectedBucket=btn.dataset.bucket;renderPrediction();});
$('predict-btn').onclick=async()=>{
  if(!session){openAuth();return;}if(!selectedBucket||!nextPrediction)return;
  const payload={...nextPrediction,bucket:selectedBucket};$('predict-btn').disabled=true;
  try{const result=await api('/matches/demo/predictions',payload);myPredictions.unshift(result);setStatus('prediction-message','Prediction saved! Good luck.');}
  catch(err){setStatus('prediction-message',err.message,true);}finally{renderPrediction();refreshPredictions();}
};
$('chat-form').addEventListener('submit',async e=>{
  e.preventDefault();if(!session){openAuth();return;}
  const button=e.currentTarget.querySelector('button');button.disabled=true;
  try{const message=await api('/matches/demo/chat',{text:$('chat-input').value});mergeMessages([message]);$('chat-input').value='';setStatus('chat-message','');}
  catch(err){setStatus('chat-message',err.message,true);}finally{button.disabled=false;}
});
async function ask(question){
  const answer=$('answer'),button=$('ask-form').querySelector('button[type=submit]');answer.hidden=false;answer.textContent='Checking match data…';button.disabled=true;
  try{answer.textContent=(await api('/matches/demo/ask',{question})).answer;}catch(err){answer.textContent=err.message;}finally{button.disabled=false;}
}
$('ask-form').addEventListener('submit',e=>{e.preventDefault();ask($('ask-input').value);});
document.querySelectorAll('[data-question]').forEach(btn=>btn.onclick=()=>{$('ask-input').value=btn.dataset.question;ask(btn.dataset.question);});
const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;
if(!SpeechRecognition){$('voice-btn').disabled=true;$('voice-btn').title='Voice recognition is not available in this browser';}
$('voice-btn').onclick=()=>{
  if(!SpeechRecognition)return;
  const voice=new SpeechRecognition();voice.lang='en-IN';voice.interimResults=false;
  $('voice-btn').disabled=true;
  voice.onresult=e=>{$('ask-input').value=e.results[0][0].transcript.slice(0,300);ask($('ask-input').value);};
  voice.onerror=()=>{$('answer').hidden=false;$('answer').textContent='Voice recognition unavailable. Please type your question.';};
  voice.onend=()=>{$('voice-btn').disabled=false;};
  try{voice.start();}catch{$('voice-btn').disabled=false;}
};
function NotificationSupported(){return 'Notification'in window&&'serviceWorker'in navigator;}
function fromBase64(value){const raw=atob(value.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-value.length%4)%4));return Uint8Array.from(raw,c=>c.charCodeAt(0));}
$('notify-btn').onclick=async()=>{
  if(!NotificationSupported()){$('notify-btn').textContent='Alerts unavailable';return;}
  try{
    const permission=await Notification.requestPermission();
    if(permission!=='granted'){$('notify-btn').textContent='Alerts not enabled';return;}
    await refreshFeatures();
    if(features.push_public_key&&'PushManager'in window){
      if(!session){openAuth();$('notify-btn').textContent='Sign in to enable background alerts';return;}
      const registration=await navigator.serviceWorker.ready;
      const sub=await registration.pushManager.getSubscription();
      if(sub&&pushEnabled){
        await api('/push/unsubscribe',sub.toJSON());await sub.unsubscribe();
        pushEnabled=false;$('notify-btn').textContent='Enable wicket alerts';return;
      }
      const subscription=sub||await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:fromBase64(features.push_public_key)});
      await api('/push/subscribe',subscription.toJSON());
      pushEnabled=true;$('notify-btn').textContent='Disable background alerts';
    }else $('notify-btn').textContent='Wicket alerts enabled (open tab)';
  }catch{$('notify-btn').textContent='Alerts unavailable';}
};
window.addEventListener('online',connect);
window.addEventListener('offline',()=>{connected=false;socket?.close();connection('Offline · cached','offline');renderPrediction();});
if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').then(async reg=>{
  if(reg.pushManager&&await reg.pushManager.getSubscription()){pushEnabled=true;$('notify-btn').textContent='Disable background alerts';}
}).catch(()=>{});
start();
