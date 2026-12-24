const CACHE='krikbuzz-shell-v4';
const SHELL=['/','/assets/css/style.css','/assets/js/app.js','/assets/icons/icon.svg','/assets/icons/icon-192.png','/assets/icons/icon-512.png','/manifest.webmanifest'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('krikbuzz-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
  if(event.request.method!=='GET'||new URL(event.request.url).origin!==self.location.origin)return;
  // Never cache authenticated requests or pretend a stale API response is live.
  if(event.request.url.includes('/api/'))return;
  if(event.request.mode==='navigate'||SHELL.includes(new URL(event.request.url).pathname)){
    event.respondWith(fetch(event.request).then(response=>{
      if(response.ok){const copy=response.clone();caches.open(CACHE).then(cache=>cache.put(event.request,copy));}
      return response;
    }).catch(()=>caches.match(event.request).then(cached=>cached||caches.match('/'))));
  }
});

self.addEventListener('push',event=>{
  let data={};try{data=event.data.json();}catch{}
  event.waitUntil(self.registration.showNotification(data.title||'Krikbuzz Live',{
    body:data.body||'A new delivery was recorded.',icon:'/assets/icons/icon.svg',
    tag:'krikbuzz-'+(data.seq||'wicket'),data:{url:'/'}
  }));
});
self.addEventListener('notificationclick',event=>{
  event.notification.close();
  event.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(async clients=>{
    for(const client of clients)if(new URL(client.url).origin===self.location.origin)return client.focus();
    return self.clients.openWindow('/');
  }));
});
